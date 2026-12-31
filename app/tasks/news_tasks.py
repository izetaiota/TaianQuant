"""新闻联播相关 Celery 任务"""
import asyncio
import logging
import traceback
from datetime import datetime

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run(coro):
    return asyncio.run(coro)


@celery_app.task(
    name="app.tasks.news_tasks.task_sync_cctv_news",
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    queue="news_crawl",
)
def task_sync_cctv_news(self, date_str: str | None = None, provider_id: str | None = None):
    """拉取 + 落库 + 分析指定日期的新闻联播（默认今天）。每晚约 19:45 定时触发。"""
    from app.core.database import task_session
    from app.services.cctv_news_service import sync_and_analyze

    _date = date_str or datetime.now().strftime("%Y%m%d")

    async def _inner():
        async with task_session() as db:
            try:
                result = await sync_and_analyze(db, _date, provider_id)
                logger.info("[task_sync_cctv_news] %s", result)
                return {"status": "success", **result}
            except Exception as exc:
                logger.error("[task_sync_cctv_news] 失败: %s\n%s", exc, traceback.format_exc())
                raise self.retry(exc=exc)

    return _run(_inner())


@celery_app.task(
    name="app.tasks.news_tasks.task_backfill_cctv_news",
    bind=True,
    max_retries=1,
    default_retry_delay=300,
    queue="news_crawl",
)
def task_backfill_cctv_news(self, start_date: str, end_date: str, analyze: bool = True):
    """区间回补历史新闻联播；analyze=True 时回补后统一分析待处理条目。"""
    from app.core.database import task_session
    from app.services.cctv_news_service import sync_cctv_news_range, analyze_pending_items

    async def _inner():
        async with task_session() as db:
            try:
                synced = await sync_cctv_news_range(db, start_date, end_date)
                analyzed = 0
                if analyze:
                    analyzed = await analyze_pending_items(db)
                return {"status": "success", "synced": synced, "analyzed": analyzed}
            except Exception as exc:
                logger.error("[task_backfill_cctv_news] 失败: %s", exc)
                raise self.retry(exc=exc)

    return _run(_inner())


@celery_app.task(
    name="app.tasks.news_tasks.task_scan_x_watch_users",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="news_crawl",
)
def task_scan_x_watch_users(self, provider_id: str | None = None):
    """遍历所有启用的 X 关注博主，增量拉取推文并逐条分析。定时轮询触发。"""
    from app.core.database import task_session
    from app.services.x_service import scan_all_watch_users

    async def _inner():
        async with task_session() as db:
            try:
                result = await scan_all_watch_users(db, provider_id)
                logger.info("[task_scan_x_watch_users] %s", result)
                return {"status": "success", **result}
            except Exception as exc:
                logger.error("[task_scan_x_watch_users] 失败: %s\n%s", exc, traceback.format_exc())
                raise self.retry(exc=exc)

    return _run(_inner())


@celery_app.task(
    name="app.tasks.news_tasks.task_sync_x_user",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    queue="news_crawl",
)
def task_sync_x_user(self, screen_name: str, provider_id: str | None = None):
    """拉取 + 落库 + 分析指定 X 博主的最新推文。"""
    from app.core.database import task_session
    from app.services.x_service import sync_and_analyze_user

    async def _inner():
        async with task_session() as db:
            try:
                result = await sync_and_analyze_user(db, screen_name, provider_id)
                logger.info("[task_sync_x_user] %s", result)
                return {"status": "success", **result}
            except Exception as exc:
                logger.error("[task_sync_x_user] 失败: %s", exc)
                raise self.retry(exc=exc)

    return _run(_inner())
