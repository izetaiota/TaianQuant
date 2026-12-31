"""机构持仓数据同步服务：Tushare（前十大流通股东）+ AKShare（北向资金）"""
import logging
import math
from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.models.institution import (
    HsgtMoneyFlow, HsgtTop10, InstitutionHolding, NorthboundHold,
)

logger = logging.getLogger(__name__)

# ── Tushare holder_type 关键词匹配（返回中文描述） ─────────────────────────
# 常见值：开放式投资基金/基金专户理财/金融机构—证券公司/社会保障基金/保险公司/QFII/自然人/一般企业等
_FUND_KW     = ("基金",)                            # 开放式投资基金、基金专户理财
_SOCIAL_KW   = ("社会保障", "社保")               # 社保基金
_QFII_KW     = ("QFII", "境外", "外资", "香港中央结算")  # QFII、港股通
_BROKER_KW   = ("证券公司", "银行", "信托", "保险")   # 金融机构
_INST_KW     = _FUND_KW + _SOCIAL_KW + _QFII_KW + _BROKER_KW  # 全部机构关键词
_NATIONAL_NAME_KW = (
    "中央汇金",
    "中国证券金融",
    "中证金融",
    "证金",
    "梧桐树投资",
    "国新投资",
    "诚通控股",
)


def is_national_team_holder(holder_name: str | None) -> bool:
    """识别国家队持有人主体（汇金、证金、国新、梧桐树等）。"""
    name = str(holder_name or "")
    return any(kw in name for kw in _NATIONAL_NAME_KW)


def _is_inst(ht: str) -> bool:
    return any(kw in str(ht) for kw in _INST_KW)

def _is_fund(ht: str) -> bool:
    return any(kw in str(ht) for kw in _FUND_KW)

def _is_social(ht: str) -> bool:
    return any(kw in str(ht) for kw in _SOCIAL_KW)

def _is_qfii(ht: str) -> bool:
    return any(kw in str(ht) for kw in _QFII_KW)

def _is_broker(ht: str) -> bool:
    return any(kw in str(ht) for kw in _BROKER_KW)


def _sf(v) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


# ── 1. 机构持股汇总（Tushare top10_floatholders） ─────────────────────────

async def sync_institution_holdings(db: AsyncSession, period: str) -> int:
    """
    同步指定报告期的前十大流通股东数据并聚合机构持股信息。
    period: YYYYMMDD，如 '20231231'
    Tushare top10_floatholders 不指定 ts_code 时返回全市场该期数据。
    所需积分：600（基础版可用）
    """
    import tushare as ts
    ts.set_token(settings.TUSHARE_TOKEN)
    pro = ts.pro_api()

    logger.info("开始同步机构持股，报告期: %s", period)
    try:
        df = pro.top10_floatholders(
            period=period,
            fields="ts_code,ann_date,end_date,holder_name,hold_amount,hold_ratio,holder_type"
        )
    except Exception as exc:
        logger.error("Tushare top10_floatholders 失败: %s", exc)
        return 0

    if df is None or df.empty:
        logger.warning("top10_floatholders 返回空数据，期：%s", period)
        return 0

    df = df.where(pd.notna(df), None)
    df["holder_type"] = df["holder_type"].fillna("O")

    # 按 ts_code 聚合
    period_date = datetime.strptime(period, "%Y%m%d").date()
    records = []

    for ts_code, grp in df.groupby("ts_code"):
        ht_series = grp["holder_type"].fillna("")
        hn_series = grp["holder_name"].fillna("")
        nat_mask = hn_series.apply(is_national_team_holder)
        inst_mask = ht_series.apply(_is_inst) | nat_mask

        inst_rows     = grp[inst_mask]
        fund_rows     = grp[ht_series.apply(_is_fund)]
        social_rows   = grp[ht_series.apply(_is_social)]
        qfii_rows     = grp[ht_series.apply(_is_qfii)]
        broker_rows   = grp[ht_series.apply(_is_broker)]
        national_rows = grp[nat_mask]

        # 持股比例加总（hold_ratio 单位：%）
        inst_ratio     = _sf(inst_rows["hold_ratio"].sum()) if not inst_rows.empty else None
        fund_ratio     = _sf(fund_rows["hold_ratio"].sum()) if not fund_rows.empty else None
        national_ratio = _sf(national_rows["hold_ratio"].sum()) if not national_rows.empty else None

        # 公告日取最早
        ann_dates = grp["ann_date"].dropna().tolist()
        try:
            ann_date = min(datetime.strptime(str(d)[:8], "%Y%m%d").date() for d in ann_dates) if ann_dates else None
        except Exception:
            ann_date = None

        # 持股明细（机构 + 国家队）
        holders_detail = []
        for _, row in inst_rows.iterrows():
            hname = row["holder_name"]
            holders_detail.append({
                "name": hname,
                "type": row["holder_type"],
                "ratio": _sf(row["hold_ratio"]),
                "amount": _sf(row["hold_amount"]),
                "is_national": is_national_team_holder(hname),
            })

        records.append({
            "ts_code": ts_code,
            "period": period_date,
            "ann_date": ann_date,
            "inst_count": len(inst_rows),
            "fund_count": len(fund_rows),
            "social_count": len(social_rows),
            "qfii_count": len(qfii_rows),
            "broker_count": len(broker_rows),
            "national_count": len(national_rows),
            "inst_hold_ratio": inst_ratio,
            "fund_hold_ratio": fund_ratio,
            "national_hold_ratio": national_ratio,
            "holders": holders_detail,
            "data_source": "tushare",
            "updated_at": datetime.utcnow(),
        })

    if not records:
        return 0

    # Upsert
    BATCH = 500
    total = 0
    for i in range(0, len(records), BATCH):
        chunk = records[i: i + BATCH]
        stmt = pg_insert(InstitutionHolding).values(chunk)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_inst_holding_code_period",
            set_={
                "ann_date": stmt.excluded.ann_date,
                "inst_count": stmt.excluded.inst_count,
                "fund_count": stmt.excluded.fund_count,
                "social_count": stmt.excluded.social_count,
                "qfii_count": stmt.excluded.qfii_count,
                "broker_count": stmt.excluded.broker_count,
                "national_count": stmt.excluded.national_count,
                "inst_hold_ratio": stmt.excluded.inst_hold_ratio,
                "fund_hold_ratio": stmt.excluded.fund_hold_ratio,
                "national_hold_ratio": stmt.excluded.national_hold_ratio,
                "holders": stmt.excluded.holders,
                "data_source": stmt.excluded.data_source,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        await db.execute(stmt)
        total += len(chunk)

    await db.commit()
    logger.info("机构持股同步完成，期: %s，共 %d 条记录", period, total)
    return total


# ── 2. 北向资金持股（AKShare 东方财富） ──────────────────────────────────────

async def sync_northbound_hold(db: AsyncSession, trade_date_str: Optional[str] = None) -> int:
    """
    同步北向资金持股（沪股通 + 深股通）。
    使用 AKShare 东方财富，列名固定为：
      代码 / 名称 / 今日持股-股数 / 今日持股-市值 / 今日持股-占流通股比 /
      今日增持估计-股数 / 日期
    5日变化从 indicator='5日排行' 单独拉取后合并。
    """
    try:
        import akshare as ak
    except ImportError:
        logger.error("akshare 未安装，请执行: pip install akshare")
        return 0

    def _code_to_ts(raw: str) -> str:
        raw = raw.strip().lstrip("0" * 0)  # 保留原始代码
        if raw.startswith("6"):
            return raw + ".SH"
        elif raw.startswith(("0", "3")):
            return raw + ".SZ"
        return raw + ".BJ"

    # 记录取数异常：全部失败时必须显式报错，否则「上游挂了」会伪装成「今日 0 条」
    fetch_errors: list[str] = []

    def _fetch(market_label: str, indicator: str) -> pd.DataFrame:
        try:
            df = ak.stock_hsgt_hold_stock_em(market=market_label, indicator=indicator)
            if df is None:
                fetch_errors.append(f"{market_label} {indicator}: 上游返回空")
                return pd.DataFrame()
            return df
        except Exception as exc:
            logger.warning("AKShare %s %s 失败: %s", market_label, indicator, exc)
            fetch_errors.append(f"{market_label} {indicator}: {type(exc).__name__} {exc}"[:200])
            return pd.DataFrame()

    def _fetch_tushare(mkt_code: str, trade_date: str) -> pd.DataFrame:
        """东财不可达时的替补：Tushare hk_hold（沪股通 SH / 深股通 SZ）。

        列名归一化为东财口径，便于复用下游解析逻辑。
        """
        try:
            import tushare as ts

            if not settings.TUSHARE_TOKEN:
                fetch_errors.append(f"Tushare 替补({mkt_code}): 未配置 TUSHARE_TOKEN")
                return pd.DataFrame()
            ts.set_token(settings.TUSHARE_TOKEN)
            df = ts.pro_api().hk_hold(trade_date=trade_date, exchange=mkt_code)
            if df is None or df.empty:
                fetch_errors.append(f"Tushare 替补({mkt_code}): {trade_date} 无数据")
                return pd.DataFrame()
            # hk_hold: ts_code/name/vol/ratio → 东财口径
            out = pd.DataFrame({
                "代码": df["ts_code"].astype(str).str.split(".").str[0],
                "名称": df["name"],
                "今日持股-股数": df["vol"],
                "今日持股-占流通股比": df["ratio"],
                "今日增持估计-股数": None,
                "今日持股-市值": None,
                "日期": df["trade_date"],
            })
            logger.info("北向持股改用 Tushare 替补(%s)，取到 %d 条", mkt_code, len(out))
            return out
        except Exception as exc:
            logger.warning("Tushare 替补(%s) 失败: %s", mkt_code, exc)
            fetch_errors.append(f"Tushare 替补({mkt_code}): {type(exc).__name__} {exc}"[:200])
            return pd.DataFrame()

    td_for_fallback = trade_date_str or datetime.now().strftime("%Y%m%d")

    records = []
    used_source = "akshare"
    for market_label, mkt_code in [("沪股通", "SH"), ("深股通", "SZ")]:
        df_today = _fetch(market_label, "今日排行")
        df_5d    = _fetch(market_label, "5日排行")

        # 东财拿不到时回落 Tushare（只补主表，5日变化无对应字段）
        if df_today.empty:
            df_today = _fetch_tushare(mkt_code, td_for_fallback)
            if not df_today.empty:
                used_source = "tushare"

        if df_today.empty:
            continue

        # 5日变化 dict: code → 5日增持估计-股数
        five_day: dict = {}
        if not df_5d.empty and "5日增持估计-股数" in df_5d.columns:
            for _, r5 in df_5d.iterrows():
                five_day[str(r5.get("代码", "")).strip()] = _sf(r5.get("5日增持估计-股数"))

        df_today = df_today.where(pd.notna(df_today), None)

        for _, row in df_today.iterrows():
            raw_code = str(row.get("代码", "")).strip()
            if not raw_code or not raw_code.isdigit():
                continue

            # 从 API 的日期字段读取 trade_date，回退到 today_str
            date_raw = row.get("日期")
            try:
                if date_raw:
                    td = pd.to_datetime(str(date_raw)).date()
                else:
                    td = datetime.strptime(trade_date_str, "%Y%m%d").date() if trade_date_str else datetime.now().date()
            except Exception:
                td = datetime.now().date()

            records.append({
                "ts_code":          _code_to_ts(raw_code),
                "trade_date":       td,
                "name":             str(row.get("名称", ""))[:64],
                "market":           mkt_code,
                "hold_amount":      _sf(row.get("今日持股-股数")),
                "hold_ratio":       _sf(row.get("今日持股-占流通股比")),
                "hold_change":      _sf(row.get("今日增持估计-股数")),
                "hold_change_5d":   five_day.get(raw_code),
                "hold_market_value":_sf(row.get("今日持股-市值")),
                "data_source":      used_source,
                "updated_at":       datetime.utcnow(),
            })

    if not records:
        # 区分「上游取数失败」与「上游正常但确实无数据」——前者必须抛错，
        # 否则任务会被记为 success，数据长期停更却无人察觉。
        if fetch_errors:
            raise RuntimeError(
                "北向持股取数全部失败（东财 + Tushare 替补均无果），未写入任何数据。"
                "注：A股北向「每日持股明细」已停止披露，Tushare hk_hold 传 exchange=SH/SZ "
                "在任意日期均返回 0 行，此项不是换源能修的；"
                "请改用「沪深港通资金流向」数据源（hsgt_flow）。详细："
                + "；".join(fetch_errors[:4])
            )
        logger.info("北向资金持股：上游可达但无数据（可能非交易日）")
        return 0

    stmt = pg_insert(NorthboundHold).values(records)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_nb_hold_code_date_mkt",
        set_={
            "hold_amount": stmt.excluded.hold_amount,
            "hold_ratio": stmt.excluded.hold_ratio,
            "hold_change": stmt.excluded.hold_change,
            "hold_change_5d": stmt.excluded.hold_change_5d,
            "hold_market_value": stmt.excluded.hold_market_value,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    await db.execute(stmt)
    await db.commit()
    logger.info("北向资金持股同步完成，共 %d 条（数据源：%s）", len(records), used_source)
    return len(records)


# ── 2b. 沪深港通资金流向（Tushare，东财替补） ────────────────────────────────

def _parse_td(v) -> Optional[date]:
    """Tushare 的 YYYYMMDD 交易日字符串 → date"""
    try:
        return datetime.strptime(str(v).strip(), "%Y%m%d").date()
    except (TypeError, ValueError):
        return None


async def sync_hsgt_flow(
    db: AsyncSession,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    """同步沪深港通资金流向 + 十大成交股（Tushare）。

    留空日期时默认回看最近 15 天，足以跨长假补齐。
    返回 {flow: n, top10: m}。上游取数失败会抛错（不静默返回 0）。
    """
    import tushare as ts

    if not settings.TUSHARE_TOKEN:
        raise RuntimeError("未配置 TUSHARE_TOKEN，无法同步沪深港通资金流向")

    end = datetime.strptime(end_date, "%Y%m%d") if end_date else datetime.now()
    start = datetime.strptime(start_date, "%Y%m%d") if start_date else end - timedelta(days=15)
    s, e = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")

    ts.set_token(settings.TUSHARE_TOKEN)
    pro = ts.pro_api()

    # ① 资金流向（每日 1 行）
    df = pro.moneyflow_hsgt(start_date=s, end_date=e)
    if df is None or df.empty:
        raise RuntimeError(f"moneyflow_hsgt 在 {s}~{e} 无数据，上游可能异常")

    flow_rows = []
    for _, r in df.iterrows():
        td = _parse_td(r.get("trade_date"))
        if td is None:
            continue
        flow_rows.append({
            "trade_date": td,
            "hgt": _sf(r.get("hgt")),
            "sgt": _sf(r.get("sgt")),
            "north_money": _sf(r.get("north_money")),
            "south_money": _sf(r.get("south_money")),
            "ggt_ss": _sf(r.get("ggt_ss")),
            "ggt_sz": _sf(r.get("ggt_sz")),
            "data_source": "tushare",
            "updated_at": datetime.utcnow(),
        })

    if flow_rows:
        stmt = pg_insert(HsgtMoneyFlow).values(flow_rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_hsgt_flow_date",
            set_={
                "hgt": stmt.excluded.hgt,
                "sgt": stmt.excluded.sgt,
                "north_money": stmt.excluded.north_money,
                "south_money": stmt.excluded.south_money,
                "ggt_ss": stmt.excluded.ggt_ss,
                "ggt_sz": stmt.excluded.ggt_sz,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        await db.execute(stmt)

    # ② 十大成交股（逐交易日拉取；单日失败不影响整体）
    top_rows = []
    for td in sorted({r["trade_date"] for r in flow_rows}):
        dstr = td.strftime("%Y%m%d")
        try:
            t = pro.hsgt_top10(trade_date=dstr)
        except Exception as exc:
            logger.warning("hsgt_top10 %s 失败: %s", dstr, exc)
            continue
        if t is None or t.empty:
            continue
        for _, r in t.iterrows():
            code = str(r.get("ts_code") or "").strip()
            if not code:
                continue
            top_rows.append({
                "trade_date": td,
                "ts_code": code,
                "name": str(r.get("name") or "")[:64],
                "market_type": str(r.get("market_type") or "1")[:4],
                "rank": int(r["rank"]) if pd.notna(r.get("rank")) else None,
                "close": _sf(r.get("close")),
                "change": _sf(r.get("change")),
                "amount": _sf(r.get("amount")),
                "net_amount": _sf(r.get("net_amount")),
                "buy": _sf(r.get("buy")),
                "sell": _sf(r.get("sell")),
                "data_source": "tushare",
                "updated_at": datetime.utcnow(),
            })

    if top_rows:
        stmt2 = pg_insert(HsgtTop10).values(top_rows)
        stmt2 = stmt2.on_conflict_do_update(
            constraint="uq_hsgt_top10_date_code_mkt",
            set_={
                "name": stmt2.excluded.name,
                "rank": stmt2.excluded.rank,
                "close": stmt2.excluded.close,
                "change": stmt2.excluded.change,
                "amount": stmt2.excluded.amount,
                "net_amount": stmt2.excluded.net_amount,
                "buy": stmt2.excluded.buy,
                "sell": stmt2.excluded.sell,
                "updated_at": stmt2.excluded.updated_at,
            },
        )
        await db.execute(stmt2)

    await db.commit()
    logger.info("沪深港通同步完成：资金流向 %d 条，十大成交股 %d 条", len(flow_rows), len(top_rows))
    return {"flow": len(flow_rows), "top10": len(top_rows)}


async def get_latest_hsgt_date(db: AsyncSession) -> Optional[date]:
    """库中沪深港通资金流向的最新交易日"""
    from sqlalchemy import select as _select, func as _func
    return (await db.execute(_select(_func.max(HsgtMoneyFlow.trade_date)))).scalar()


# ── 3. 最新已有报告期 ─────────────────────────────────────────────────────

async def get_latest_period(db: AsyncSession) -> Optional[str]:
    """查询库中最新的机构持股报告期，返回 YYYYMMDD 字符串"""
    from sqlalchemy import text
    row = (await db.execute(
        text("SELECT MAX(period) FROM institution_holding")
    )).scalar()
    return row.strftime("%Y%m%d") if row else None


async def get_latest_nb_date(db: AsyncSession) -> Optional[str]:
    """查询北向持股最新交易日"""
    from sqlalchemy import text
    row = (await db.execute(
        text("SELECT MAX(trade_date) FROM northbound_hold")
    )).scalar()
    return row.strftime("%Y%m%d") if row else None
