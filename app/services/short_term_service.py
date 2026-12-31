"""短线数据采集 — 涨跌停池、开盘啦榜单与题材、龙虎榜、游资名录

数据全部取自 Tushare 官方接口。交易日内上游出数时间不固定，取到 0 行时抛
DataNotReadyError，由 Celery 任务延后重试，而不是把「没出数」当成「没有涨停」落库。
"""
import asyncio
import json
import logging
import time
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.short_term import (
    StockKplLimit,
    StockLimitPool,
    StockTopInst,
    StockTopList,
    ThemeKpl,
    ThemeKplCons,
    TraderDirectory,
)
from app.services.tushare_service import TushareService, upsert_model

logger = logging.getLogger(__name__)


class DataNotReadyError(RuntimeError):
    """交易日当天上游尚未出数。与接口报错区分开：稍后重试即可，无需人工介入。"""


class ShortTermService:
    """涨跌停池 / 龙虎榜 / 题材 / 游资名录采集"""

    def __init__(self):
        self._svc = TushareService()

    @property
    def pro(self):
        return self._svc.pro

    # ------------------------------------------------------------------ #
    # 涨跌停池 / 开盘啦榜单 / 涨跌停价格
    # ------------------------------------------------------------------ #

    async def sync_limit_pool(self, db: AsyncSession, trade_date: str) -> int:
        """涨跌停池（Tushare limit_list_d）：一次拿到当日涨停 U、炸板 Z、跌停 D 三类股票。"""
        df = self.pro.limit_list_d(trade_date=trade_date)
        return await upsert_model(
            db, StockLimitPool, df, ["trade_date", "ts_code"],
            clock_cols=("first_time", "last_time"),
            rename={"limit": "limit_type"},      # limit 是 SQL 关键字，入库后改名
        )

    async def sync_kpl_limit(self, db: AsyncSession, trade_date: str) -> int:
        """开盘啦榜单（Tushare kpl_list）：附带涨停原因与炒作题材。"""
        df = self.pro.kpl_list(trade_date=trade_date)
        return await upsert_model(
            db, StockKplLimit, df, ["trade_date", "ts_code", "tag"],
            clock_cols=("lu_time", "ld_time", "open_time", "last_time"),
        )

    async def sync_limit_day(self, db: AsyncSession, trade_date: str) -> dict:
        """同步单个交易日的涨跌停池、开盘啦榜单与涨跌停价格。"""
        pool = await self.sync_limit_pool(db, trade_date)
        if pool == 0:
            raise DataNotReadyError(f"Tushare limit_list_d 在 {trade_date} 返回 0 行，上游可能尚未出数")
        kpl = await self.sync_kpl_limit(db, trade_date)
        price_limit = await self._svc.sync_price_limit(db, trade_date)
        return {"limit_pool": pool, "kpl_limit": kpl, "price_limit": price_limit}

    # ------------------------------------------------------------------ #
    # 龙虎榜
    # ------------------------------------------------------------------ #

    async def sync_top_list(self, db: AsyncSession, trade_date: str) -> int:
        df = self.pro.top_list(trade_date=trade_date)
        return await upsert_model(db, StockTopList, df, ["trade_date", "ts_code"])

    async def sync_top_inst(self, db: AsyncSession, trade_date: str) -> int:
        """营业部明细没有业务唯一键（同一营业部可因多个上榜原因重复出现），按交易日整体替换。"""
        df = self.pro.top_inst(trade_date=trade_date)
        day = datetime.strptime(trade_date, "%Y%m%d").date()
        return await upsert_model(db, StockTopInst, df, None, replace_date=day)

    async def sync_top_day(self, db: AsyncSession, trade_date: str) -> dict:
        top_list = await self.sync_top_list(db, trade_date)
        top_inst = await self.sync_top_inst(db, trade_date) if top_list else 0
        return {"top_list": top_list, "top_inst": top_inst}

    # ------------------------------------------------------------------ #
    # 开盘啦题材
    # ------------------------------------------------------------------ #

    async def sync_theme(self, db: AsyncSession, trade_date: str, top_n: int = 0) -> dict:
        """同步当日题材库快照；top_n > 0 时再拉取涨停家数前 top_n 个题材的成分股。

        成分接口必须「题材代码 + 日期」一起查才是单题材成分，所以不做全量（每天 250+ 次调用）。
        """
        df = self.pro.kpl_concept(trade_date=trade_date)
        themes = await upsert_model(db, ThemeKpl, df, ["trade_date", "ts_code"])
        cons = 0
        if top_n and df is not None and not df.empty:
            ranked = df.sort_values("z_t_num", ascending=False, na_position="last").head(top_n)
            for code in ranked["ts_code"]:
                cdf = self.pro.kpl_concept_cons(ts_code=code, trade_date=trade_date)
                cons += await upsert_model(db, ThemeKplCons, cdf, ["ts_code", "con_code", "trade_date"])
                time.sleep(0.3)
        return {"themes": themes, "cons": cons}

    # ------------------------------------------------------------------ #
    # 游资名录
    # ------------------------------------------------------------------ #

    async def sync_trader_directory(self, db: AsyncSession) -> int:
        """游资名录（Tushare hm_list）：表很小，每次整体替换。"""
        df = self.pro.hm_list()
        if df is None or df.empty:
            return 0
        df = df.copy()
        df["orgs"] = df["orgs"].map(_parse_orgs)
        return await upsert_model(db, TraderDirectory, df, None, replace_all=True)

    # ------------------------------------------------------------------ #
    # 历史回补
    # ------------------------------------------------------------------ #

    async def backfill(
        self,
        db: AsyncSession,
        start_date: str,
        end_date: str,
        *,
        include_top: bool = True,
        theme_top_n: int = 0,
        interval: float = 0.35,
    ) -> dict:
        """按交易日逐日回补涨跌停池（及龙虎榜、题材）。只走日历表里的开市日。"""
        d0 = datetime.strptime(start_date, "%Y%m%d").date()
        d1 = datetime.strptime(end_date, "%Y%m%d").date()
        days = await self._svc.trading_days(db, d0, d1)
        if not days:
            await self._svc.sync_trade_calendar(db, start_date, end_date)
            days = await self._svc.trading_days(db, d0, d1)
        if not days:
            raise RuntimeError(f"{start_date}~{end_date} 内没有找到交易日，请先同步交易日历")

        summary = {"days": len(days), "limit_pool": 0, "kpl_limit": 0, "price_limit": 0,
                   "top_list": 0, "top_inst": 0, "themes": 0, "failed_days": []}
        for day in days:
            ds = day.strftime("%Y%m%d")
            try:
                res = await self.sync_limit_day(db, ds)
                summary["limit_pool"] += res["limit_pool"]
                summary["kpl_limit"] += res["kpl_limit"]
                summary["price_limit"] += res["price_limit"]
                time.sleep(interval)
                if include_top:
                    top = await self.sync_top_day(db, ds)
                    summary["top_list"] += top["top_list"]
                    summary["top_inst"] += top["top_inst"]
                    time.sleep(interval)
                if theme_top_n:
                    summary["themes"] += (await self.sync_theme(db, ds, theme_top_n))["themes"]
                    time.sleep(interval)
            except Exception as exc:
                logger.warning("[short_term_backfill] %s 失败: %s", ds, exc)
                summary["failed_days"].append(ds)
        return summary


def _parse_orgs(value) -> list[str]:
    """hm_list.orgs 是 JSON 字符串形式的列表，统一转成 Python 列表。"""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return []
        return [str(v) for v in parsed] if isinstance(parsed, list) else []
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


def compute_theme_equal_weight_series(
    ret_matrix,
    *,
    base: float = 1000.0,
    min_coverage: float = 0.80,
) -> dict:
    """用成分股日收益率矩阵合成题材等权指数（参考 easy-stock 算法）。

    - ret_matrix: 行=升序交易日、列=成分股、值=日收益率小数（缺失为 NaN）
    - 基期 1000 点每日链式相乘；成分停牌缺日按 0% 延续；
    - 某交易日有效覆盖率 < 80% 时，截断其后序列，避免强行拼接失真走势。
    """
    import pandas as pd

    if ret_matrix is None or ret_matrix.empty:
        return {"series": [], "truncated": False, "constituent_count": 0}

    n_cons = ret_matrix.shape[1]
    if n_cons == 0:
        return {"series": [], "truncated": False, "constituent_count": 0}

    started = False
    truncated = False
    level = float(base)
    series: list[dict] = []

    for dt, row in ret_matrix.iterrows():
        valid = row.dropna()
        coverage = len(valid) / n_cons
        if coverage < min_coverage:
            if started:
                truncated = True
                break
            continue
        started = True
        # 停牌或缺失成分按平价 0% 计入等权均值
        eq_ret = float(row.fillna(0.0).mean())
        level = level * (1.0 + eq_ret)
        series.append(
            {
                "trade_date": str(dt),
                "index": round(level, 2),
                "daily_pct": round(eq_ret * 100.0, 2),
                "coverage_pct": round(coverage * 100.0, 1),
            }
        )

    return {"series": series, "truncated": truncated, "constituent_count": n_cons}


async def get_theme_equal_weight_index(
    db: AsyncSession,
    theme_name: str,
    days: int = 60,
) -> dict:
    """查询指定题材最新成分股并合成近 N 日等权参考指数。"""
    import pandas as pd
    from sqlalchemy import desc, select
    from app.models.market import StockDaily

    latest_td = (
        await db.execute(
            select(ThemeKplCons.trade_date)
            .where(ThemeKplCons.name == theme_name)
            .order_by(desc(ThemeKplCons.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest_td is None:
        return {
            "theme": theme_name,
            "constituent_count": 0,
            "truncated": False,
            "series": [],
            "note": f"未找到题材「{theme_name}」的成分股记录，请先同步开盘啦题材库",
        }

    cons_codes = list(
        (
            await db.execute(
                select(ThemeKplCons.con_code)
                .where(ThemeKplCons.name == theme_name, ThemeKplCons.trade_date == latest_td)
            )
        )
        .scalars()
        .all()
    )
    if not cons_codes:
        return {"theme": theme_name, "constituent_count": 0, "truncated": False, "series": []}

    date_list = list(
        reversed(
            (
                await db.execute(
                    select(StockDaily.trade_date).distinct().order_by(desc(StockDaily.trade_date)).limit(days)
                )
            )
            .scalars()
            .all()
        )
    )
    if not date_list:
        return {"theme": theme_name, "constituent_count": len(cons_codes), "truncated": False, "series": []}

    daily_rows = (
        await db.execute(
            select(StockDaily.trade_date, StockDaily.ts_code, StockDaily.pct_chg)
            .where(
                StockDaily.ts_code.in_(cons_codes),
                StockDaily.trade_date >= date_list[0],
                StockDaily.trade_date <= date_list[-1],
            )
        )
    ).all()
    if not daily_rows:
        return {"theme": theme_name, "constituent_count": len(cons_codes), "truncated": False, "series": []}

    df = pd.DataFrame(daily_rows, columns=["trade_date", "ts_code", "pct_chg"])
    df["ret"] = pd.to_numeric(df["pct_chg"], errors="coerce") / 100.0
    mat = df.pivot_table(index="trade_date", columns="ts_code", values="ret", aggfunc="last").reindex(
        columns=cons_codes
    )
    res = compute_theme_equal_weight_series(mat)
    return {
        "theme": theme_name,
        "constituent_date": str(latest_td),
        **res,
        "note": "基于当前成分股回溯合成，含幸存者与成分变更前视偏差，仅作题材走势观测，不宜直接用于无前视回测。",
    }


def compute_gap_start_date(
    latest_pool: date | None,
    latest_emotion: date | None,
    end_day: date,
    lookback_days: int = 30,
) -> date:
    """确定需要补检的起始日：从「涨跌停池 / 情绪快照」两者较早断点次日开始，并限制回溯跨度。"""
    max_span_start = end_day - timedelta(days=max(lookback_days, 1) * 2)
    anchors = [d for d in (latest_pool, latest_emotion) if d is not None]
    if not anchors:
        return end_day - timedelta(days=lookback_days)
    earliest_anchor = min(anchors)
    return max(earliest_anchor + timedelta(days=1), max_span_start)


async def sync_short_term_and_emotion_latest(
    db: AsyncSession,
    lookback_days: int = 30,
    progress_cb=None,
) -> dict:
    """按交易日顺次补全短线缺口（涨跌停池/开盘啦/龙虎榜/题材及缺失日线）并重算市场情绪快照。"""
    from sqlalchemy import func, select
    from app.models.market import StockDaily
    from app.models.short_term import MarketEmotionSnapshot
    from app.services import market_emotion

    st_svc = ShortTermService()
    ts_svc = st_svc._svc

    end_day = await ts_svc.resolve_trade_date(db, None)
    if end_day is None:
        return {
            "total_days": 0,
            "synced_days": 0,
            "computed_days": 0,
            "latest_date": None,
            "errors": ["交易日历为空，请先同步交易日历"],
        }

    latest_pool = (await db.execute(select(func.max(StockLimitPool.trade_date)))).scalar()
    latest_emotion = (await db.execute(select(func.max(MarketEmotionSnapshot.trade_date)))).scalar()
    start_day = compute_gap_start_date(latest_pool, latest_emotion, end_day, lookback_days=lookback_days)

    if start_day > end_day:
        return {
            "total_days": 0,
            "synced_days": 0,
            "computed_days": 0,
            "latest_date": str(latest_emotion or end_day),
            "errors": [],
        }

    days = await ts_svc.trading_days(db, start_day, end_day)
    if not days:
        await ts_svc.sync_trade_calendar(db, start_day.strftime("%Y%m%d"), end_day.strftime("%Y%m%d"))
        days = await ts_svc.trading_days(db, start_day, end_day)

    if not days:
        return {
            "total_days": 0,
            "synced_days": 0,
            "computed_days": 0,
            "latest_date": str(latest_emotion or end_day),
            "errors": [],
        }

    synced_days = 0
    computed_days = 0
    limit_rows_total = 0
    top_rows_total = 0
    theme_rows_total = 0
    started_at = datetime.utcnow()
    errors: list[str] = []

    for idx, day in enumerate(days, start=1):
        ds = day.strftime("%Y%m%d")
        if progress_cb:
            progress_cb(idx, len(days), str(day), synced_days, computed_days)
        try:
            daily_cnt = (
                await db.execute(select(func.count()).select_from(StockDaily).where(StockDaily.trade_date == day))
            ).scalar() or 0
            if daily_cnt < market_emotion.MIN_BREADTH_ROWS:
                await ts_svc.sync_daily(db, trade_date=ds)
                await asyncio.sleep(0.25)

            pool_cnt = (
                await db.execute(
                    select(func.count()).select_from(StockLimitPool).where(StockLimitPool.trade_date == day)
                )
            ).scalar() or 0
            day_synced = False
            if pool_cnt == 0:
                lim_res = await st_svc.sync_limit_day(db, ds)
                limit_rows_total += sum(lim_res.values())
                day_synced = True
                await asyncio.sleep(0.25)
                try:
                    top_res = await st_svc.sync_top_day(db, ds)
                    top_rows_total += sum(top_res.values())
                    await asyncio.sleep(0.2)
                except Exception as top_exc:
                    logger.warning("[short_term_sync] %s 龙虎榜同步跳过: %s", ds, top_exc)
                try:
                    th_res = await st_svc.sync_theme(db, ds, top_n=0)
                    theme_rows_total += sum(th_res.values())
                    await asyncio.sleep(0.2)
                except Exception as theme_exc:
                    logger.warning("[short_term_sync] %s 题材快照跳过: %s", ds, theme_exc)
            if day_synced:
                synced_days += 1

            has_snap = (
                await db.execute(
                    select(MarketEmotionSnapshot.trade_date).where(MarketEmotionSnapshot.trade_date == day)
                )
            ).scalar_one_or_none()
            if has_snap is None or day_synced:
                await market_emotion.compute_and_save(db, day)
                computed_days += 1
        except DataNotReadyError as exc:
            await db.rollback()
            msg = f"{day}: 上游尚未出数 ({exc})"
            errors.append(msg)
            logger.info("[short_term_sync] %s", msg)
        except Exception as exc:
            await db.rollback()
            msg = f"{day}: {exc}"
            errors.append(msg)
            logger.warning("[short_term_sync] %s 处理失败: %s", ds, exc)

    final_latest = (await db.execute(select(func.max(MarketEmotionSnapshot.trade_date)))).scalar()
    # 回写对应 SyncLog 摘要，确保数据中心与页面实际最新状态一致
    log_specs = []
    if synced_days > 0:
        log_specs.extend([
            ("sync_limit_daily", "success", limit_rows_total, f"页面补全 {synced_days} 日至 {final_latest}"),
            ("sync_top_list", "success", top_rows_total, f"页面补全 {synced_days} 日至 {final_latest}"),
            ("sync_theme", "success", theme_rows_total, f"页面补全 {synced_days} 日至 {final_latest}"),
        ])
    if computed_days > 0:
        log_specs.append(
            ("compute_market_emotion", "success", computed_days, f"页面重算 {computed_days} 日，最新 {final_latest}")
        )
    for tname, st, rec, msg in log_specs:
        try:
            await ts_svc.write_sync_log(db, tname, st, records=rec, message=msg, started_at=started_at)
        except Exception:
            await db.rollback()

    return {
        "total_days": len(days),
        "synced_days": synced_days,
        "computed_days": computed_days,
        "latest_date": str(final_latest) if final_latest else None,
        "errors": errors[:5],
    }


async def get_call_auction_rush_snapshot(db: AsyncSession, *, limit: int = 30) -> dict:
    """获取开盘竞价抢筹异动榜（东财 -> 新浪 -> 本地日线量比高开兜底）。"""
    from app.services.datasource.free_ashare_feeds import fetch_call_auction_rush

    return await fetch_call_auction_rush(db, limit=limit)


async def enrich_limit_reasons_with_ths(rows: list[dict], *, trade_date: str | None = None) -> list[dict]:
    """为缺失 Tushare kpl 原因的涨停记录补充同花顺涨停原因与板型标签。"""
    from app.services.datasource.free_ashare_feeds import get_ths_limit_reason_map

    ths_map = await get_ths_limit_reason_map(trade_date=trade_date)
    if not ths_map:
        return rows
    out: list[dict] = []
    for r in rows:
        item = dict(r)
        if not item.get("lu_desc") and not item.get("theme"):
            hit = ths_map.get(str(item.get("ts_code") or ""))
            if hit:
                if hit.get("reason_type"):
                    item["lu_desc"] = hit["reason_type"]
                if hit.get("limit_up_type"):
                    item["limit_up_type"] = hit["limit_up_type"]
                item["reason_source"] = "ths_limit_up"
        out.append(item)
    return out
