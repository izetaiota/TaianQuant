"""短线相关 Celery 任务 — 交易日历 / 涨跌停池 / 龙虎榜 / 题材 / 游资名录

与 sync_tasks 里「入参为空就取今天」不同，这里的任务统一先过交易日历：
非交易日直接跳过；交易日但上游还没出数时抛 DataNotReadyError 延后重试，
避免把「没出数」当成「当天没有涨停」静默落库。
"""
import asyncio
import json
import traceback
from datetime import date, datetime

from app.tasks.celery_app import celery_app


def _run_with_log(task_name: str, self, work) -> dict:
    """统一的会话与日志包装。work(db) 返回结果字典；异常时写 failed 日志并触发重试。"""
    async def _inner():
        from app.core.database import task_session
        from app.services.tushare_service import TushareService

        started_at = datetime.utcnow()
        async with task_session() as db:
            try:
                result = await work(db) or {}
                await TushareService().write_sync_log(
                    db, task_name, "success",
                    records=int(result.get("records", 0) or 0),
                    message=json.dumps(result, ensure_ascii=False, default=str)[:2000],
                    started_at=started_at,
                )
                return result
            except Exception as exc:
                await db.rollback()   # 失败的事务要先回滚，否则写不了日志
                await TushareService().write_sync_log(
                    db, task_name, "failed",
                    message=str(exc)[:2000],
                    error_detail=traceback.format_exc(),
                    retry_count=self.request.retries,
                    started_at=started_at,
                )
                raise self.retry(exc=exc)

    return asyncio.run(_inner())


async def _resolve_open_day(db, trade_date: str | None) -> tuple[date | None, str | None]:
    """返回 (目标交易日, 跳过原因)。无法确定或非交易日时第一个值为 None。"""
    from app.services.tushare_service import TushareService

    svc = TushareService()
    day = await svc.resolve_trade_date(db, trade_date)
    if day is None:
        return None, "无法确定目标交易日：交易日历为空，请先执行「同步交易日历」"
    if not await svc.is_trading_day(db, day):
        return None, f"{day} 非交易日"
    return day, None


def _skipped(reason: str) -> dict:
    return {"status": "success", "records": 0, "message": f"跳过：{reason}"}


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_trade_calendar",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="history_sync",
)
def task_sync_trade_calendar(self, trade_date: str | None = None):
    """同步交易日历（默认覆盖今年初到明年底）。trade_date 仅用于兼容触发接口，作为截止日。"""
    from app.services.tushare_service import TushareService

    async def work(db):
        count = await TushareService().sync_trade_calendar(db, end_date=trade_date)
        return {"status": "success", "records": count, "message": f"交易日历共 {count} 天"}

    return _run_with_log("sync_trade_calendar", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_limit_daily",
    bind=True,
    max_retries=4,
    default_retry_delay=900,
    queue="history_sync",
)
def task_sync_limit_daily(self, trade_date: str | None = None):
    """同步涨跌停池 + 开盘啦榜单 + 涨跌停价格（工作日收盘后）。上游未出数时 15 分钟后重试。"""
    from app.services.short_term_service import ShortTermService

    async def work(db):
        day, skip = await _resolve_open_day(db, trade_date)
        if skip:
            return _skipped(skip)
        res = await ShortTermService().sync_limit_day(db, day.strftime("%Y%m%d"))
        return {"status": "success", "trade_date": str(day), "records": sum(res.values()), **res}

    return _run_with_log("sync_limit_daily", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_top_list_daily",
    bind=True,
    max_retries=3,
    default_retry_delay=900,
    queue="history_sync",
)
def task_sync_top_list_daily(self, trade_date: str | None = None):
    """同步龙虎榜榜单与营业部明细（工作日收盘后）。无数据的日子不视为失败。"""
    from app.services.short_term_service import ShortTermService

    async def work(db):
        day, skip = await _resolve_open_day(db, trade_date)
        if skip:
            return _skipped(skip)
        res = await ShortTermService().sync_top_day(db, day.strftime("%Y%m%d"))
        return {"status": "success", "trade_date": str(day), "records": sum(res.values()), **res}

    return _run_with_log("sync_top_list", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_theme_daily",
    bind=True,
    max_retries=3,
    default_retry_delay=900,
    queue="history_sync",
)
def task_sync_theme_daily(self, trade_date: str | None = None, top_n: int = 30):
    """同步开盘啦题材库快照；top_n > 0 时同时拉取涨停家数前 top_n 个题材的成分股。"""
    from app.services.short_term_service import ShortTermService

    async def work(db):
        day, skip = await _resolve_open_day(db, trade_date)
        if skip:
            return _skipped(skip)
        res = await ShortTermService().sync_theme(db, day.strftime("%Y%m%d"), top_n=top_n)
        return {"status": "success", "trade_date": str(day), "records": sum(res.values()), **res}

    return _run_with_log("sync_theme", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_trader_directory",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_sync_trader_directory(self, trade_date: str | None = None):
    """同步游资名录（每月一次，表很小整体替换）。"""
    from app.services.short_term_service import ShortTermService

    async def work(db):
        count = await ShortTermService().sync_trader_directory(db)
        if count == 0:
            raise RuntimeError("Tushare hm_list 返回 0 行")
        return {"status": "success", "records": count}

    return _run_with_log("sync_trader_directory", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_sync_short_term_range",
    bind=True,
    max_retries=0,
    queue="history_sync",
)
def task_sync_short_term_range(
    self, start_date: str, end_date: str, include_top: bool = True, theme_top_n: int = 0,
):
    """回补一段日期的涨跌停池 / 龙虎榜 / 题材（YYYYMMDD 闭区间）。单日失败不中断，结果里列出失败日期。"""
    from app.services.short_term_service import ShortTermService

    async def work(db):
        summary = await ShortTermService().backfill(
            db, start_date, end_date, include_top=include_top, theme_top_n=theme_top_n,
        )
        failed = summary.pop("failed_days")
        return {"status": "success", "records": sum(summary.values()) - summary["days"],
                **summary, "failed_days": failed}

    return _run_with_log(f"sync_short_term_range:{start_date}-{end_date}", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_compute_market_emotion",
    bind=True,
    max_retries=3,
    default_retry_delay=600,
    queue="history_sync",
)
def task_compute_market_emotion(self, trade_date: str | None = None):
    """计算并保存一个交易日的市场情绪快照（默认最近一个已收盘交易日）。

    依赖当日的涨跌停池，以及（有则更好）全市场日线与龙虎榜，所以排在收盘后各同步任务之后。
    当日没有涨跌停数据时视为上游还没出数，稍后重试。
    """
    from app.services.market_emotion import compute_and_save

    async def work(db):
        day, skip = await _resolve_open_day(db, trade_date)
        if skip:
            return _skipped(skip)
        result = await compute_and_save(db, day)
        return {
            "status": "success", "trade_date": str(day), "records": 1,
            "score": result.score, "phase": result.phase, "confidence": result.confidence,
            "message": result.headline(),
        }

    return _run_with_log("compute_market_emotion", self, work)


@celery_app.task(
    name="app.tasks.short_term_tasks.task_backfill_market_emotion",
    bind=True,
    max_retries=0,
    queue="history_sync",
)
def task_backfill_market_emotion(self, start_date: str, end_date: str):
    """按时间顺序重算一段区间的情绪快照（YYYYMMDD 闭区间）。

    必须按时间顺序：每个交易日的分位与趋势都依赖此前各日已经算好的快照。
    没有涨跌停数据的交易日跳过，不中断。
    """
    from datetime import timedelta

    from app.services.market_emotion import compute_and_save
    from app.services.tushare_service import TushareService

    async def work(db):
        start = datetime.strptime(start_date, "%Y%m%d").date()
        end = datetime.strptime(end_date, "%Y%m%d").date()
        days = await TushareService().trading_days(db, start, end)
        done, skipped = [], []
        for day in days:
            try:
                result = await compute_and_save(db, day)
                done.append({"date": str(day), "score": result.score, "phase": result.phase})
            except RuntimeError as exc:
                await db.rollback()
                skipped.append({"date": str(day), "reason": str(exc)})
        return {
            "status": "success", "records": len(done), "start_date": start_date, "end_date": end_date,
            "trading_days": len(days), "snapshots": done, "skipped": skipped,
            "message": f"共 {len(days)} 个交易日，计算 {len(done)} 天，跳过 {len(skipped)} 天",
        }

    return _run_with_log(f"backfill_market_emotion:{start_date}-{end_date}", self, work)
