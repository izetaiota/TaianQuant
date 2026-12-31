"""观点共识与次日验证的 Celery 任务

盘前共识在开盘前汇总「上一交易日收盘之后」的内容；盘后共识在新闻联播分析完之后汇总当天的内容；
验证任务在当日行情入库之后，给还没有验证记录的共识补验证。
"""
from datetime import date, datetime

from app.tasks.celery_app import celery_app
from app.tasks.short_term_tasks import _run_with_log, _skipped


async def _target_day(db, trade_date: str | None) -> tuple[date | None, str | None]:
    """共识任务默认取「今天」：交易日历里今天不开市，或日历查不到今天，都直接跳过。"""
    from app.services.tushare_service import TushareService

    svc = TushareService()
    day = datetime.strptime(trade_date, "%Y%m%d").date() if trade_date else date.today()
    is_open = await svc.is_trading_day(db, day)
    if is_open is None:
        return None, f"交易日历里没有 {day}，请先执行「同步交易日历」"
    if not is_open:
        return None, f"{day} 非交易日"
    return day, None


@celery_app.task(
    name="app.tasks.viewpoint_tasks.task_build_viewpoint_consensus",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_build_viewpoint_consensus(self, period: str = "pre_market", trade_date: str | None = None):
    """把一个时间窗口内已分析的舆情汇总成观点共识（默认今天）。"""
    from app.services.viewpoint_service import PERIODS, build_and_save, consensus_window

    async def work(db):
        day, skip = await _target_day(db, trade_date)
        if skip:
            return _skipped(skip)
        if period not in PERIODS:
            raise ValueError(f"未知的时段：{period}，可选 {PERIODS}")
        start, end = consensus_window(period, day)
        # 盘后窗口要到 20:00 才结束：提前触发时只统计到当前时刻
        end = min(end, datetime.now())
        if end <= start:
            return _skipped(f"窗口 {start:%m-%d %H:%M} ~ {end:%m-%d %H:%M} 还没有开始")
        result = await build_and_save(db, day, period, start, end)
        return {
            "status": "success", "trade_date": str(day), "period": period, "records": 1,
            "total": result["total"], "related": result["related"], "message": result["summary"],
        }

    return _run_with_log(f"viewpoint_consensus:{period}", self, work)


@celery_app.task(
    name="app.tasks.viewpoint_tasks.task_verify_viewpoints",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_verify_viewpoints(self, lookback: int = 60):
    """给还没有验证记录的观点共识补次日验证；目标交易日行情未就绪的留到下次。"""
    from app.services.viewpoint_service import verify_pending

    async def work(db):
        results = await verify_pending(db, limit=lookback)
        return {"status": "success", "records": len(results), "checks": results,
                "message": f"新增验证 {len(results)} 条"}

    return _run_with_log("verify_viewpoints", self, work)
