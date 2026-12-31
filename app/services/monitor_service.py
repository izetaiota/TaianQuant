"""
系统监控与告警服务
- TimescaleDB / Redis / RabbitMQ 健康检查
- 数据缺口检测
- 价格异常告警
- 告警事件写入 alert_event 表
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.market import StockDaily, SyncLog
from app.models.strategy import AlertEvent, AlertRule

logger = logging.getLogger(__name__)


class MonitorService:

    # ------------------------------------------------------------------ #
    # 健康检查
    # ------------------------------------------------------------------ #

    async def check_timescaledb(self, db: AsyncSession) -> str:
        try:
            await db.execute(text("SELECT 1"))
            return "healthy"
        except Exception as e:
            logger.error("[monitor] TimescaleDB unhealthy: %s", e)
            return f"unhealthy: {e}"

    async def check_redis(self) -> str:
        try:
            from app.services.cache_service import get_redis
            r = await get_redis()
            await r.ping()
            return "healthy"
        except Exception as e:
            return f"unhealthy: {e}"

    async def check_rabbitmq(self) -> str:
        try:
            import aio_pika
            from app.core.config import settings
            conn = await aio_pika.connect_robust(settings.CELERY_BROKER_URL, timeout=3)
            await conn.close()
            return "healthy"
        except Exception as e:
            return f"unhealthy: {e}"

    async def get_latest_sync(self, db: AsyncSession) -> datetime | None:
        stmt = select(SyncLog.finished_at).where(
            SyncLog.status == "success"
        ).order_by(SyncLog.finished_at.desc()).limit(1)
        result = await db.execute(stmt)
        row = result.scalar_one_or_none()
        return row

    async def count_pending_alerts(self, db: AsyncSession) -> int:
        stmt = select(func.count()).select_from(AlertEvent).where(
            AlertEvent.is_resolved == False  # noqa: E712
        )
        return (await db.execute(stmt)).scalar() or 0

    async def full_health(self, db: AsyncSession) -> dict:
        db_status = await self.check_timescaledb(db)
        redis_status = await self.check_redis()
        latest_sync = await self.get_latest_sync(db)
        pending = await self.count_pending_alerts(db)
        overall = "ok" if db_status == "healthy" and redis_status == "healthy" else "degraded"
        return {
            "status": overall,
            "timescaledb": db_status,
            "redis": redis_status,
            "rabbitmq": "skipped",
            "latest_sync": latest_sync,
            "pending_alerts": pending,
        }

    # ------------------------------------------------------------------ #
    # 数据缺口检测
    # ------------------------------------------------------------------ #

    async def detect_data_gaps(self, db: AsyncSession, ts_code: str, days: int = 30) -> list[str]:
        cutoff = datetime.utcnow().date() - timedelta(days=days)
        stmt = (
            select(StockDaily.trade_date)
            .where(StockDaily.ts_code == ts_code)
            .where(StockDaily.trade_date >= cutoff)
            .order_by(StockDaily.trade_date)
        )
        result = await db.execute(stmt)
        dates = [row[0] for row in result.fetchall()]

        if len(dates) < 2:
            return []

        gaps = []
        for i in range(1, len(dates)):
            delta = (dates[i] - dates[i - 1]).days
            if delta > 3:
                gaps.append(f"{dates[i-1]} → {dates[i]} ({delta}天)")
        return gaps

    # ------------------------------------------------------------------ #
    # 告警事件写入
    # ------------------------------------------------------------------ #

    async def emit_alert(
        self,
        db: AsyncSession,
        level: str,
        title: str,
        detail: str | None = None,
        rule_id: int | None = None,
    ) -> AlertEvent:
        event = AlertEvent(
            rule_id=rule_id,
            level=level,
            title=title,
            detail=detail,
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)
        logger.warning("[alert][%s] %s", level, title)
        return event

    async def resolve_alert(self, db: AsyncSession, event_id: int) -> bool:
        stmt = select(AlertEvent).where(AlertEvent.id == event_id)
        event = (await db.execute(stmt)).scalar_one_or_none()
        if not event:
            return False
        event.is_resolved = True
        await db.commit()
        return True

    async def get_alerts(
        self, db: AsyncSession, unresolved_only: bool = False, limit: int = 50
    ) -> list[AlertEvent]:
        stmt = select(AlertEvent).order_by(AlertEvent.created_at.desc()).limit(limit)
        if unresolved_only:
            stmt = stmt.where(AlertEvent.is_resolved == False)  # noqa: E712
        return list((await db.execute(stmt)).scalars().all())
