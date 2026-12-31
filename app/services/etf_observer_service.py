"""国家队与宽基 ETF 资金流观测服务

核心口径：
1. 宽基/行业 ETF 每日份额净申赎额 = (当日份额 - 严格上一交易日份额) * 当日收盘价 / 10000（亿元）；
   仅作全市场匿名资金流代理指标，不直接等同于国家队实时账户交易。
2. 全池汇总严谨性：核心 22 只宽基样本池必须在同一交易日全部有效才输出 full_core_inflow_yi，
   缺数时明确标注完整度与缺失数量，不跨日冒充单日值。
3. 个股十大流通股东：基于 institution_holding 按最新报告期 vs 上一期对比国家队主体增减持。
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import desc, select, text as sa_text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.institution import (
    EtfDailyShare,
    EtfHolderSnapshot,
    EtfPool,
    InstitutionHolding,
)
from app.models.market import TradeCalendar
from app.services.institution_service import is_national_team_holder

logger = logging.getLogger(__name__)

# 默认重点观测 ETF 池（前 22 只标记 is_core_22=True，覆盖上证50/沪深300/中证500/中证1000/创业板/红利核心宽基）
DEFAULT_ETF_POOL: list[dict[str, Any]] = [
    # 上证50 (2)
    {"ts_code": "510050.SH", "name": "华夏上证50ETF", "category": "sz50", "benchmark_index": "上证50", "is_core_22": True},
    {"ts_code": "510710.SH", "name": "博时上证50ETF", "category": "sz50", "benchmark_index": "上证50", "is_core_22": True},
    # 沪深300 (5)
    {"ts_code": "510300.SH", "name": "华泰柏瑞沪深300ETF", "category": "hs300", "benchmark_index": "沪深300", "is_core_22": True},
    {"ts_code": "510310.SH", "name": "易方达沪深300ETF", "category": "hs300", "benchmark_index": "沪深300", "is_core_22": True},
    {"ts_code": "510330.SH", "name": "华夏沪深300ETF", "category": "hs300", "benchmark_index": "沪深300", "is_core_22": True},
    {"ts_code": "159919.SZ", "name": "嘉实沪深300ETF", "category": "hs300", "benchmark_index": "沪深300", "is_core_22": True},
    {"ts_code": "510360.SH", "name": "广发沪深300ETF", "category": "hs300", "benchmark_index": "沪深300", "is_core_22": True},
    # 中证500 (4)
    {"ts_code": "510500.SH", "name": "南方中证500ETF", "category": "zz500", "benchmark_index": "中证500", "is_core_22": True},
    {"ts_code": "510510.SH", "name": "广发中证500ETF", "category": "zz500", "benchmark_index": "中证500", "is_core_22": True},
    {"ts_code": "159922.SZ", "name": "嘉实中证500ETF", "category": "zz500", "benchmark_index": "中证500", "is_core_22": True},
    {"ts_code": "512500.SH", "name": "华夏中证500ETF", "category": "zz500", "benchmark_index": "中证500", "is_core_22": True},
    # 中证1000 (4)
    {"ts_code": "512100.SH", "name": "南方中证1000ETF", "category": "zz1000", "benchmark_index": "中证1000", "is_core_22": True},
    {"ts_code": "159845.SZ", "name": "华夏中证1000ETF", "category": "zz1000", "benchmark_index": "中证1000", "is_core_22": True},
    {"ts_code": "560010.SH", "name": "广发中证1000ETF", "category": "zz1000", "benchmark_index": "中证1000", "is_core_22": True},
    {"ts_code": "159629.SZ", "name": "富国中证1000ETF", "category": "zz1000", "benchmark_index": "中证1000", "is_core_22": True},
    # 创业板 & 双创 (4)
    {"ts_code": "159915.SZ", "name": "易方达创业板ETF", "category": "cyb", "benchmark_index": "创业板指", "is_core_22": True},
    {"ts_code": "159949.SZ", "name": "华安创业板50ETF", "category": "cyb", "benchmark_index": "创业板50", "is_core_22": True},
    {"ts_code": "159952.SZ", "name": "广发创业板ETF", "category": "cyb", "benchmark_index": "创业板指", "is_core_22": True},
    {"ts_code": "588000.SH", "name": "华夏科创50ETF", "category": "kc50", "benchmark_index": "科创50", "is_core_22": True},
    # 补充宽基/红利 (3 -> 共22只核心)
    {"ts_code": "588080.SH", "name": "易方达科创50ETF", "category": "kc50", "benchmark_index": "科创50", "is_core_22": True},
    {"ts_code": "510880.SH", "name": "华泰柏瑞红利ETF", "category": "sz50", "benchmark_index": "上证红利", "is_core_22": True},
    {"ts_code": "159901.SZ", "name": "易方达深证100ETF", "category": "cyb", "benchmark_index": "深证100", "is_core_22": True},
    # 扩展宽基与行业代表（不计入 22 只固定口径，用于分类对照）
    {"ts_code": "563360.SH", "name": "华泰柏瑞中证A500ETF", "category": "a500", "benchmark_index": "中证A500", "is_core_22": False},
    {"ts_code": "159338.SZ", "name": "国泰中证A500ETF", "category": "a500", "benchmark_index": "中证A500", "is_core_22": False},
    {"ts_code": "512480.SH", "name": "国联安半导体ETF", "category": "industry", "benchmark_index": "中证全指半导体", "is_core_22": False},
    {"ts_code": "512800.SH", "name": "华宝中证银行ETF", "category": "industry", "benchmark_index": "中证银行", "is_core_22": False},
    {"ts_code": "512880.SH", "name": "国泰证券ETF", "category": "industry", "benchmark_index": "中证全指证券", "is_core_22": False},
    {"ts_code": "512010.SH", "name": "易方达医药ETF", "category": "industry", "benchmark_index": "沪深300医药", "is_core_22": False},
]

CATEGORY_LABELS: dict[str, str] = {
    "sz50": "上证50 / 红利",
    "hs300": "沪深300",
    "zz500": "中证500",
    "zz1000": "中证1000",
    "cyb": "创业板 / 深100",
    "kc50": "科创50",
    "a500": "中证A500",
    "industry": "行业代表",
}


def _sf(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _is_tushare_fatal(exc: Exception) -> bool:
    msg = str(exc)
    return any(k in msg for k in ("权限", "token", "Token", "抱歉", "黑名单", "未配置"))


async def ensure_default_etf_pool(db: AsyncSession) -> list[EtfPool]:
    """确保重点观测 ETF 池已初始化（幂等插入）。"""
    rows = [
        {
            **item,
            "enabled": True,
            "updated_at": datetime.utcnow(),
        }
        for item in DEFAULT_ETF_POOL
    ]
    stmt = pg_insert(EtfPool).values(rows).on_conflict_do_nothing(constraint="uq_etf_pool_code")
    await db.execute(stmt)
    await db.commit()
    res = (await db.execute(select(EtfPool).where(EtfPool.enabled.is_(True)).order_by(EtfPool.id))).scalars().all()
    return list(res)


def _fetch_etf_share_and_daily_sync(ts_code: str, start_s: str, end_s: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    import tushare as ts

    if not settings.TUSHARE_TOKEN:
        raise RuntimeError("未配置 TUSHARE_TOKEN，无法同步 ETF 份额数据")
    ts.set_token(settings.TUSHARE_TOKEN)
    pro = ts.pro_api()
    df_share = pro.fund_share(ts_code=ts_code, start_date=start_s, end_date=end_s)
    df_daily = pro.fund_daily(ts_code=ts_code, start_date=start_s, end_date=end_s, fields="ts_code,trade_date,close")
    return (
        df_share if df_share is not None else pd.DataFrame(),
        df_daily if df_daily is not None else pd.DataFrame(),
    )


async def sync_etf_daily_shares(db: AsyncSession, days: int = 35) -> dict[str, Any]:
    """同步观测池内 ETF 每日份额与收盘价，按交易日历严格计算连续日净申赎额。"""
    pool = await ensure_default_etf_pool(db)
    end_d = datetime.now().date()
    start_d = end_d - timedelta(days=max(days + 15, 45))
    start_s = start_d.strftime("%Y%m%d")
    end_s = end_d.strftime("%Y%m%d")

    # 读取本地交易日历构建严格前序交易日映射，缺失日历则退化为连续两条记录<=5自然日
    cal_rows = (
        await db.execute(
            select(TradeCalendar.cal_date)
            .where(TradeCalendar.is_open == 1, TradeCalendar.cal_date >= start_d, TradeCalendar.cal_date <= end_d)
            .order_by(TradeCalendar.cal_date)
        )
    ).scalars().all()
    prev_trade_map: dict[date, date] = {}
    for idx in range(1, len(cal_rows)):
        prev_trade_map[cal_rows[idx]] = cal_rows[idx - 1]

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    synced_codes = 0

    for etf in pool:
        try:
            df_share, df_daily = await asyncio.to_thread(_fetch_etf_share_and_daily_sync, etf.ts_code, start_s, end_s)
        except Exception as exc:
            err_txt = f"{etf.ts_code}: {exc}"
            errors.append(err_txt)
            logger.warning("[etf_sync] %s 失败: %s", etf.ts_code, exc)
            if _is_tushare_fatal(exc):
                raise RuntimeError(f"Tushare 权限或配置异常，停止 ETF 同步：{exc}") from exc
            continue

        if df_share.empty:
            continue

        close_map: dict[date, float] = {}
        if not df_daily.empty:
            for _, dr in df_daily.iterrows():
                try:
                    dt_d = datetime.strptime(str(dr["trade_date"])[:8], "%Y%m%d").date()
                    c_val = _sf(dr.get("close"))
                    if c_val is not None and c_val > 0:
                        close_map[dt_d] = c_val
                except Exception:
                    continue

        # 按交易日升序整理份额
        share_by_date: dict[date, float] = {}
        for _, sr in df_share.iterrows():
            try:
                td = datetime.strptime(str(sr["trade_date"])[:8], "%Y%m%d").date()
                sh = _sf(sr.get("fd_share"))
                if sh is not None and sh > 0:
                    share_by_date[td] = sh
            except Exception:
                continue

        if not share_by_date:
            continue
        synced_codes += 1

        sorted_dates = sorted(share_by_date.keys())
        for i, td in enumerate(sorted_dates):
            cur_share = share_by_date[td]
            expected_prev = prev_trade_map.get(td)
            pre_share: float | None = None
            if expected_prev is not None:
                pre_share = share_by_date.get(expected_prev)
            elif i > 0 and (td - sorted_dates[i - 1]).days <= 5:
                pre_share = share_by_date[sorted_dates[i - 1]]

            share_change = round(cur_share - pre_share, 4) if pre_share is not None else None
            close_px = close_map.get(td)
            net_inflow = (
                round(share_change * close_px / 10000.0, 4)
                if (share_change is not None and close_px is not None)
                else None
            )
            records.append(
                {
                    "ts_code": etf.ts_code,
                    "trade_date": td,
                    "fd_share": round(cur_share, 4),
                    "pre_share": round(pre_share, 4) if pre_share is not None else None,
                    "share_change": share_change,
                    "close": round(close_px, 4) if close_px is not None else None,
                    "net_inflow_amt": net_inflow,
                    "data_source": "tushare",
                    "updated_at": datetime.utcnow(),
                }
            )
        time.sleep(0.15)

    if records:
        BATCH = 500
        for i in range(0, len(records), BATCH):
            chunk = records[i : i + BATCH]
            stmt = pg_insert(EtfDailyShare).values(chunk)
            stmt = stmt.on_conflict_do_update(
                constraint="uq_etf_share_code_date",
                set_={
                    "fd_share": stmt.excluded.fd_share,
                    "pre_share": stmt.excluded.pre_share,
                    "share_change": stmt.excluded.share_change,
                    "close": stmt.excluded.close,
                    "net_inflow_amt": stmt.excluded.net_inflow_amt,
                    "data_source": stmt.excluded.data_source,
                    "updated_at": stmt.excluded.updated_at,
                },
            )
            await db.execute(stmt)
        await db.commit()

    return {
        "etf_count": len(pool),
        "synced_etfs": synced_codes,
        "records": len(records),
        "errors": errors[:5],
    }


def _build_holder_upserts(
    ts_code: str,
    rep: dict[str, Any],
    prev_map: dict[str, float],
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """构造单期持有人写入载荷；同报告期内同名账户合并份额与比例，避免 ON CONFLICT 二次冲突。"""
    holders = rep.get("holders") or []
    merged: dict[str, dict[str, Any]] = {}
    now = datetime.utcnow()
    for h in holders:
        hname = h["holder_name"]
        sh = _sf(h.get("hold_share"))
        ratio = _sf(h.get("hold_ratio"))
        if hname in merged:
            existing = merged[hname]
            existing["rank"] = min(existing["rank"], h["rank"])
            if sh is not None:
                existing["hold_share"] = round((existing["hold_share"] or 0.0) + sh, 4)
            if ratio is not None:
                existing["hold_ratio"] = round((existing["hold_ratio"] or 0.0) + ratio, 4)
            existing["is_national"] = existing["is_national"] or bool(h.get("is_national"))
        else:
            merged[hname] = {
                "ts_code": ts_code,
                "period": rep["period"],
                "ann_date": rep["ann_date"],
                "rank": h["rank"],
                "holder_name": hname,
                "is_national": bool(h.get("is_national")),
                "hold_share": sh,
                "hold_ratio": ratio,
                "share_change": None,
                "source_url": rep["source_url"],
                "data_source": "cninfo",
                "updated_at": now,
            }

    cur_map: dict[str, float] = {}
    upserts = sorted(merged.values(), key=lambda x: x["rank"])
    for item in upserts:
        sh = item["hold_share"]
        if sh is not None:
            cur_map[item["holder_name"]] = sh
        prev_sh = prev_map.get(item["holder_name"])
        item["share_change"] = round(sh - prev_sh, 4) if (sh is not None and prev_sh is not None) else None
    return upserts, cur_map


async def sync_etf_holders_from_cninfo(
    db: AsyncSession,
    limit_etfs: int = 12,
    progress_cb=None,
) -> dict[str, Any]:
    """从东方财富/巨潮资讯检索核心宽基 ETF 年报与中报并落库前十大持有人快照。"""
    from app.services.datasource.cninfo_etf_holders import fetch_cninfo_etf_holder_reports

    pool = await ensure_default_etf_pool(db)
    targets = [e for e in pool if e.is_core_22][:limit_etfs]
    saved_rows = 0
    report_count = 0
    parsed_etfs = 0
    errors: list[str] = []

    for idx, etf in enumerate(targets, start=1):
        if progress_cb:
            progress_cb(idx, len(targets), etf.ts_code, saved_rows)
        try:
            reports = await fetch_cninfo_etf_holder_reports(etf.ts_code, max_reports=2)
        except Exception as exc:
            err_msg = f"{etf.ts_code}: {exc}"
            errors.append(err_msg)
            logger.warning("[etf_holders] %s 公告抓取失败: %s", etf.ts_code, exc)
            if "未安装 pypdf" in str(exc):
                break
            continue
        if not reports:
            continue
        # 按报告期升序处理以便顺便计算 share_change
        reports.sort(key=lambda x: x["period"])
        prev_map: dict[str, float] = {}
        etf_saved = 0
        etf_reports = 0
        try:
            for rep in reports:
                upserts, prev_map = _build_holder_upserts(etf.ts_code, rep, prev_map)
                if not upserts:
                    continue
                etf_reports += 1
                stmt = pg_insert(EtfHolderSnapshot).values(upserts)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_etf_holder_code_period_name",
                    set_={
                        "ann_date": stmt.excluded.ann_date,
                        "rank": stmt.excluded.rank,
                        "is_national": stmt.excluded.is_national,
                        "hold_share": stmt.excluded.hold_share,
                        "hold_ratio": stmt.excluded.hold_ratio,
                        "share_change": stmt.excluded.share_change,
                        "source_url": stmt.excluded.source_url,
                        "updated_at": stmt.excluded.updated_at,
                    },
                )
                await db.execute(stmt)
                etf_saved += len(upserts)
            if etf_saved:
                await db.commit()
                parsed_etfs += 1
                report_count += etf_reports
                saved_rows += etf_saved
        except Exception as exc:
            await db.rollback()
            err_msg = f"{etf.ts_code}: {exc}"
            errors.append(err_msg)
            logger.warning("[etf_holders] %s 入库失败: %s", etf.ts_code, exc)

    return {
        "target_etfs": len(targets),
        "matched_etfs": parsed_etfs,
        "reports": report_count,
        "holder_rows": saved_rows,
        "errors": errors[:5],
    }


async def get_etf_flow_overview(
    db: AsyncSession,
    days: int = 30,
    category: str | None = None,
) -> dict[str, Any]:
    """汇总宽基/行业 ETF 每日份额净申赎序列与明细列表。"""
    pool = await ensure_default_etf_pool(db)
    pool_map = {e.ts_code: e for e in pool}
    core_codes = {e.ts_code for e in pool if e.is_core_22}
    core_total = len(core_codes)

    latest_date = (
        await db.execute(select(EtfDailyShare.trade_date).order_by(desc(EtfDailyShare.trade_date)).limit(1))
    ).scalar_one_or_none()

    if latest_date is None:
        return {
            "latest_date": None,
            "core_pool_size": core_total,
            "latest_valid_core_count": 0,
            "core_complete": False,
            "core_net_inflow_yi": None,
            "partial_inflow_yi": None,
            "category_labels": CATEGORY_LABELS,
            "daily_series": [],
            "category_summary": [],
            "etf_rows": [
                {
                    "ts_code": e.ts_code,
                    "name": e.name,
                    "category": e.category,
                    "category_label": CATEGORY_LABELS.get(e.category, e.category),
                    "benchmark_index": e.benchmark_index,
                    "is_core_22": e.is_core_22,
                    "trade_date": None,
                    "fd_share": None,
                    "share_change": None,
                    "close": None,
                    "net_inflow_amt": None,
                    "sum_5d_amt": None,
                    "sum_20d_amt": None,
                }
                for e in pool
                if (not category or category == "all" or e.category == category)
            ],
        }

    # 取最近 days 个有数据的交易日
    date_rows = (
        await db.execute(
            select(EtfDailyShare.trade_date)
            .distinct()
            .order_by(desc(EtfDailyShare.trade_date))
            .limit(days)
        )
    ).scalars().all()
    if not date_rows:
        date_rows = [latest_date]
    min_date = min(date_rows)
    recent_5_dates = set(date_rows[:5])
    recent_20_dates = set(date_rows[:20])

    share_rows = (
        await db.execute(
            select(EtfDailyShare)
            .where(EtfDailyShare.trade_date >= min_date)
            .order_by(EtfDailyShare.trade_date, EtfDailyShare.ts_code)
        )
    ).scalars().all()

    by_date_core: dict[date, list[float]] = defaultdict(list)
    by_date_cat: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_code_rows: dict[str, list[EtfDailyShare]] = defaultdict(list)

    for r in share_rows:
        etf = pool_map.get(r.ts_code)
        if not etf:
            continue
        by_code_rows[r.ts_code].append(r)
        amt = _sf(r.net_inflow_amt)
        if amt is None:
            continue
        if etf.is_core_22:
            by_date_core[r.trade_date].append(amt)
        by_date_cat[r.trade_date][etf.category] += amt

    sorted_dates = sorted(set(date_rows))
    daily_series = []
    for d in sorted_dates:
        core_vals = by_date_core.get(d, [])
        is_comp = core_total > 0 and len(core_vals) == core_total
        cats = {k: round(v, 3) for k, v in by_date_cat.get(d, {}).items()}
        daily_series.append(
            {
                "trade_date": d.strftime("%Y-%m-%d"),
                "core_valid_count": len(core_vals),
                "core_complete": is_comp,
                # 核心样本不全时不冒充全池汇总值，折线断开
                "core_net_inflow_yi": round(sum(core_vals), 3) if is_comp else None,
                "partial_inflow_yi": round(sum(core_vals), 3) if core_vals else None,
                "categories": cats,
            }
        )

    latest_core_vals = by_date_core.get(latest_date, [])
    latest_complete = core_total > 0 and len(latest_core_vals) == core_total

    # 分类累计统计（当日 + 近5日）
    cat_agg: dict[str, dict[str, float]] = defaultdict(lambda: {"today": 0.0, "sum_5d": 0.0, "count": 0})
    etf_table: list[dict[str, Any]] = []
    for e in pool:
        if category and category != "all" and e.category != category:
            continue
        rows_for_code = by_code_rows.get(e.ts_code, [])
        latest_r = rows_for_code[-1] if rows_for_code else None
        s5 = [v for r in rows_for_code if r.trade_date in recent_5_dates and (v := _sf(r.net_inflow_amt)) is not None]
        s20 = [v for r in rows_for_code if r.trade_date in recent_20_dates and (v := _sf(r.net_inflow_amt)) is not None]
        today_amt = _sf(latest_r.net_inflow_amt) if (latest_r and latest_r.trade_date == latest_date) else None

        cat_agg[e.category]["count"] += 1
        if today_amt is not None:
            cat_agg[e.category]["today"] += today_amt
        if s5:
            cat_agg[e.category]["sum_5d"] += sum(s5)

        etf_table.append(
            {
                "ts_code": e.ts_code,
                "name": e.name,
                "category": e.category,
                "category_label": CATEGORY_LABELS.get(e.category, e.category),
                "benchmark_index": e.benchmark_index,
                "is_core_22": e.is_core_22,
                "trade_date": latest_r.trade_date.strftime("%Y-%m-%d") if latest_r else None,
                "fd_share": round(_sf(latest_r.fd_share), 2) if (latest_r and _sf(latest_r.fd_share) is not None) else None,
                "share_change": round(_sf(latest_r.share_change), 2) if (latest_r and _sf(latest_r.share_change) is not None) else None,
                "close": round(_sf(latest_r.close), 3) if (latest_r and _sf(latest_r.close) is not None) else None,
                "net_inflow_amt": round(today_amt, 3) if today_amt is not None else None,
                "sum_5d_amt": round(sum(s5), 3) if s5 else None,
                "sum_20d_amt": round(sum(s20), 3) if s20 else None,
            }
        )

    etf_table.sort(key=lambda x: abs(x["net_inflow_amt"] or 0.0), reverse=True)
    cat_summary = [
        {
            "category": k,
            "label": CATEGORY_LABELS.get(k, k),
            "etf_count": int(v["count"]),
            "today_inflow_yi": round(v["today"], 3),
            "sum_5d_yi": round(v["sum_5d"], 3),
        }
        for k, v in cat_agg.items()
    ]
    cat_summary.sort(key=lambda x: x["today_inflow_yi"], reverse=True)

    return {
        "latest_date": latest_date.strftime("%Y-%m-%d"),
        "core_pool_size": core_total,
        "latest_valid_core_count": len(latest_core_vals),
        "core_complete": latest_complete,
        "core_net_inflow_yi": round(sum(latest_core_vals), 3) if latest_complete else None,
        "partial_inflow_yi": round(sum(latest_core_vals), 3) if latest_core_vals else None,
        "category_labels": CATEGORY_LABELS,
        "daily_series": daily_series,
        "category_summary": cat_summary,
        "etf_rows": etf_table,
    }


async def get_etf_holders_overview(
    db: AsyncSession,
    ts_code: str | None = None,
    period: str | None = None,
) -> dict[str, Any]:
    """查询 ETF 定期报告前十大持有人及国家队占比与跨期配置变化。"""
    pool = await ensure_default_etf_pool(db)
    pool_map = {e.ts_code: e for e in pool}

    periods_q = await db.execute(
        select(EtfHolderSnapshot.period).distinct().order_by(desc(EtfHolderSnapshot.period))
    )
    periods = [p.strftime("%Y-%m-%d") for p in periods_q.scalars().all()]
    if not periods:
        return {"periods": [], "selected_period": None, "summary": [], "holders": []}

    target_period_str = period if period in periods else periods[0]
    target_period = datetime.strptime(target_period_str, "%Y-%m-%d").date()

    stmt = select(EtfHolderSnapshot).where(EtfHolderSnapshot.period == target_period)
    if ts_code:
        stmt = stmt.where(EtfHolderSnapshot.ts_code == ts_code.upper())
    stmt = stmt.order_by(EtfHolderSnapshot.ts_code, EtfHolderSnapshot.rank)
    rows = (await db.execute(stmt)).scalars().all()

    by_etf: dict[str, dict[str, Any]] = {}
    holder_list: list[dict[str, Any]] = []
    for r in rows:
        etf = pool_map.get(r.ts_code)
        cat = etf.category if etf else "other"
        ename = etf.name if etf else r.ts_code
        ratio = _sf(r.hold_ratio) or 0.0
        sh = _sf(r.hold_share)
        chg = _sf(r.share_change)

        entry = by_etf.setdefault(
            r.ts_code,
            {
                "ts_code": r.ts_code,
                "name": ename,
                "category": cat,
                "category_label": CATEGORY_LABELS.get(cat, cat),
                "ann_date": r.ann_date.strftime("%Y-%m-%d") if r.ann_date else None,
                "national_ratio": 0.0,
                "national_share": 0.0,
                "national_share_change": 0.0,
                "national_holders": [],
                "source_url": r.source_url,
            },
        )
        if r.is_national:
            entry["national_ratio"] = round(entry["national_ratio"] + ratio, 4)
            if sh is not None:
                entry["national_share"] = round(entry["national_share"] + sh, 2)
            if chg is not None:
                entry["national_share_change"] = round(entry["national_share_change"] + chg, 2)
            entry["national_holders"].append(r.holder_name)

        holder_list.append(
            {
                "ts_code": r.ts_code,
                "etf_name": ename,
                "category_label": CATEGORY_LABELS.get(cat, cat),
                "period": target_period_str,
                "rank": r.rank,
                "holder_name": r.holder_name,
                "is_national": r.is_national,
                "hold_share": round(sh, 2) if sh is not None else None,
                "hold_ratio": round(ratio, 2),
                "share_change": round(chg, 2) if chg is not None else None,
                "source_url": r.source_url,
            }
        )

    summary = sorted(by_etf.values(), key=lambda x: x["national_ratio"], reverse=True)
    return {
        "periods": periods,
        "selected_period": target_period_str,
        "summary": summary,
        "holders": holder_list,
    }


async def get_national_team_stocks(
    db: AsyncSession,
    period: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """查询个股前十大流通股东里的国家队（汇金/证金等）持仓及与上一报告期对比。"""
    p_rows = (
        await db.execute(select(InstitutionHolding.period).distinct().order_by(desc(InstitutionHolding.period)).limit(12))
    ).scalars().all()
    periods = [p.strftime("%Y-%m-%d") for p in p_rows]
    if not periods:
        return {"periods": [], "selected_period": None, "prev_period": None, "items": []}

    sel_str = period if period in periods else periods[0]
    sel_idx = periods.index(sel_str)
    prev_str = periods[sel_idx + 1] if sel_idx + 1 < len(periods) else None
    sel_date = datetime.strptime(sel_str, "%Y-%m-%d").date()

    # 拉取选中期数据（兼顾旧数据：允许从 JSONB holders 中识别国家队主体）
    sql = sa_text(
        """
        SELECT
            ih.ts_code,
            s.name,
            s.industry,
            ih.period,
            ih.ann_date,
            ih.national_count,
            ih.national_hold_ratio,
            ih.holders,
            d.close,
            d.pct_chg,
            b.total_mv
        FROM institution_holding ih
        JOIN stock_basic s ON s.ts_code = ih.ts_code
        LEFT JOIN LATERAL (
            SELECT close, pct_chg FROM stock_daily
            WHERE ts_code = ih.ts_code ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        LEFT JOIN LATERAL (
            SELECT total_mv FROM stock_daily_basic
            WHERE ts_code = ih.ts_code ORDER BY trade_date DESC LIMIT 1
        ) b ON TRUE
        WHERE ih.period = :p
          AND (ih.national_count > 0 OR ih.holders::text ~ '(中央汇金|中国证券金融|中证金融|证金|国新投资|梧桐树)')
        ORDER BY COALESCE(ih.national_hold_ratio, 0) DESC, ih.inst_hold_ratio DESC NULLS LAST
        LIMIT :lim
        """
    )
    rows = (await db.execute(sql, {"p": sel_date, "lim": limit})).mappings().all()

    prev_ratio_map: dict[str, float] = {}
    if prev_str and rows:
        prev_date = datetime.strptime(prev_str, "%Y-%m-%d").date()
        codes = [r["ts_code"] for r in rows]
        prev_res = (
            await db.execute(
                select(InstitutionHolding)
                .where(InstitutionHolding.period == prev_date, InstitutionHolding.ts_code.in_(codes))
            )
        ).scalars().all()
        for pr in prev_res:
            nat_r = _sf(pr.national_hold_ratio)
            if nat_r is None or nat_r == 0:
                nat_r = sum(
                    float(h.get("ratio") or 0)
                    for h in (pr.holders or [])
                    if h.get("is_national") or is_national_team_holder(h.get("name"))
                )
            prev_ratio_map[pr.ts_code] = round(nat_r, 4)

    items: list[dict[str, Any]] = []
    for r in rows:
        nat_holders = [
            h
            for h in (r["holders"] or [])
            if h.get("is_national") or is_national_team_holder(h.get("name"))
        ]
        if not nat_holders:
            continue
        cur_ratio = _sf(r["national_hold_ratio"])
        if cur_ratio is None or cur_ratio == 0:
            cur_ratio = sum(float(h.get("ratio") or 0) for h in nat_holders)
        prev_r = prev_ratio_map.get(r["ts_code"], 0.0) if prev_str else None
        diff_ratio = round(cur_ratio - prev_r, 4) if prev_r is not None else None

        if prev_r is None:
            action = "已披露"
        elif prev_r == 0 and cur_ratio > 0:
            action = "新进"
        elif diff_ratio and diff_ratio > 0.01:
            action = "增持"
        elif diff_ratio and diff_ratio < -0.01:
            action = "减持"
        else:
            action = "不变"

        items.append(
            {
                "ts_code": r["ts_code"],
                "name": r["name"],
                "industry": r["industry"],
                "period": sel_str,
                "ann_date": r["ann_date"].strftime("%Y-%m-%d") if r["ann_date"] else None,
                "national_count": len(nat_holders),
                "national_hold_ratio": round(cur_ratio, 2),
                "prev_hold_ratio": round(prev_r, 2) if prev_r is not None else None,
                "ratio_change": round(diff_ratio, 2) if diff_ratio is not None else None,
                "action": action,
                "close": round(_sf(r["close"]), 2) if _sf(r["close"]) is not None else None,
                "pct_chg": round(_sf(r["pct_chg"]), 2) if _sf(r["pct_chg"]) is not None else None,
                "total_mv_yi": round(float(r["total_mv"]) / 10000.0, 1) if r["total_mv"] else None,
                "holders": nat_holders,
            }
        )

    items.sort(key=lambda x: x["national_hold_ratio"], reverse=True)
    return {
        "periods": periods,
        "selected_period": sel_str,
        "prev_period": prev_str,
        "items": items,
    }
