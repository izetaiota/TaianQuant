"""机构持仓与资金流向相关 Celery 任务"""
import asyncio
import json
import traceback
from datetime import datetime

from app.tasks.celery_app import celery_app


def _run_with_log(task_name: str, self, work, *, retry_on_error: bool = True) -> dict:
    """统一会话与日志包装，保证异常时先回滚并写 sync_log。"""
    async def _inner():
        from app.core.database import task_session
        from app.services.tushare_service import TushareService, classify_tushare_error

        started_at = datetime.utcnow()
        async with task_session() as db:
            try:
                result = await work(db) or {}
                await TushareService().write_sync_log(
                    db,
                    task_name,
                    "success",
                    records=int(result.get("records", 0) or 0),
                    message=json.dumps(result, ensure_ascii=False, default=str)[:2000],
                    started_at=started_at,
                )
                return result
            except Exception as exc:
                await db.rollback()
                await TushareService().write_sync_log(
                    db,
                    task_name,
                    "failed",
                    message=str(exc)[:2000],
                    error_detail=traceback.format_exc(),
                    retry_count=self.request.retries,
                    started_at=started_at,
                )
                if not retry_on_error or classify_tushare_error(exc) == "auth":
                    return {"status": "failed", "error": str(exc)}
                raise self.retry(exc=exc)

    return asyncio.run(_inner())


@celery_app.task(
    name="app.tasks.institution_tasks.task_sync_institution_holdings",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_sync_institution_holdings(self, period: str | None = None):
    """同步全市场前十大流通股东（季报）。
    period: YYYYMMDD，留空默认上一自然季末（3/31, 6/30, 9/30, 12/31）。
    """
    from app.services.institution_service import sync_institution_holdings

    if not period:
        now = datetime.now()
        y = now.year
        q = (now.month - 1) // 3
        if q == 0:
            q, y = 4, y - 1
        period_map = {1: f"{y}0331", 2: f"{y}0630", 3: f"{y}0930", 4: f"{y}1231"}
        period = period_map[q]

    async def work(db):
        count = await sync_institution_holdings(db, period)
        return {"status": "success", "period": period, "records": count}

    return _run_with_log("sync_institution_holdings", self, work)


@celery_app.task(
    name="app.tasks.institution_tasks.task_sync_hsgt_flow",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_hsgt_flow(self, start_date: str | None = None, end_date: str | None = None):
    """同步沪深港通资金流向 + 十大成交股（Tushare，回看 15 天 upsert 自动补漏）。"""
    from app.services.institution_service import sync_hsgt_flow

    async def work(db):
        result = await sync_hsgt_flow(db, start_date, end_date)
        records = int(result.get("flow_records", 0) or 0) + int(result.get("top10_records", 0) or 0)
        return {"status": "success", "records": records, **result}

    return _run_with_log("sync_hsgt_flow", self, work)


@celery_app.task(
    name="app.tasks.institution_tasks.task_sync_etf_daily_share",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_etf_daily_share(self, days: int = 35):
    """同步重点宽基/行业 ETF 每日份额与净申赎估算（Tushare fund_share + fund_daily）。"""
    from app.services.etf_observer_service import sync_etf_daily_shares

    async def work(db):
        result = await sync_etf_daily_shares(db, days=days)
        records = int(result.get("share_records", 0) or result.get("records", 0) or 0)
        return {"status": "success", "records": records, **result}

    return _run_with_log("sync_etf_daily_share", self, work)


@celery_app.task(
    name="app.tasks.institution_tasks.task_sync_etf_holders_cninfo",
    bind=True,
    max_retries=1,
    default_retry_delay=300,
    queue="news_crawl",
)
def task_sync_etf_holders_cninfo(self, limit_etfs: int = 22):
    """从巨潮资讯检索核心宽基 ETF 半年报/年报前十大持有人快照。"""
    from app.services.etf_observer_service import sync_etf_holders_from_cninfo

    async def work(db):
        result = await sync_etf_holders_from_cninfo(db, limit_etfs=limit_etfs)
        records = int(result.get("saved", 0) or result.get("records", 0) or 0)
        return {"status": "success", "records": records, **result}

    return _run_with_log("sync_etf_holders_cninfo", self, work)


@celery_app.task(
    name="app.tasks.institution_tasks.task_sync_northbound_daily",
    bind=True,
    max_retries=0,
    queue="history_sync",
)
def task_sync_northbound_daily(self, trade_date: str | None = None):
    """兼容保留的手工触发入口。

    A 股北向「每日持股明细」已停止披露，已移出定时调度；如需追踪北向资金，请使用 task_sync_hsgt_flow。
    """
    from app.services.institution_service import sync_northbound_hold

    async def work(db):
        count = await sync_northbound_hold(db, trade_date)
        return {"status": "success", "trade_date": trade_date, "records": count}

    return _run_with_log("sync_northbound_daily", self, work, retry_on_error=False)
