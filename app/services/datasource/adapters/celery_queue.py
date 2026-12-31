"""Celery 任务队列适配器 — 数据流转的前置依赖。

之所以把队列纳入「数据源」页：所有落库数据都由 Celery 任务写入，
一旦 worker 挂掉或 `-Q` 漏了某个队列，**所有下游数据源都会静默停更**，
而单看各数据源只能看到「数据很旧」，看不到真正的原因。

本适配器显式检查两类高频故障：
1. 无 worker 存活 → 任务只堆积不执行
2. worker 存活但 `-Q` 未覆盖全部声明队列 → 该队列任务永久堆积
   （历史上 news_crawl 就因此从未被消费，导致联播/X 推文长期不更新）
"""
from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)

# 队列堆积告警阈值
_BACKLOG_WARN = 50


def _probe() -> dict:
    """同步探测 worker 与队列状态（在线程中执行，避免阻塞事件循环）"""
    from kombu import Connection

    from app.core.config import settings
    from app.tasks.celery_app import celery_app

    declared = list(celery_app.conf.task_queues or {})

    # 1) 存活 worker 及其消费的队列
    inspect = celery_app.control.inspect(timeout=2)
    ping = inspect.ping() or {}
    workers = sorted(ping.keys())

    consumed: set[str] = set()
    if workers:
        active_queues = inspect.active_queues() or {}
        for queues in active_queues.values():
            for q in queues or []:
                name = q.get("name")
                if name:
                    consumed.add(name)

    # 2) 各队列堆积深度（passive 声明，不会误建队列）
    backlog: dict[str, int] = {}
    with Connection(settings.CELERY_BROKER_URL, connect_timeout=3) as conn:
        for q in declared:
            ch = conn.channel()
            try:
                backlog[q] = ch.queue_declare(queue=q, passive=True).message_count
            except Exception:
                # 队列尚未创建（从未投递过任务）
                backlog[q] = 0

    return {
        "workers": workers,
        "declared_queues": declared,
        "consumed_queues": sorted(consumed),
        "backlog": backlog,
    }


class CeleryQueueSource(DataSource):
    meta = DataSourceMeta(
        id="celery",
        name="Celery 任务队列",
        provider="RabbitMQ",
        category=Category.INFRA,
        description="所有数据同步/分析任务的执行通道；worker 缺失或漏队列会导致下游数据源集体停更",
        needs_key=False,
        default_ttl=0,
        endpoints=["history_sync", "realtime_feed", "news_crawl", "model_inference"],
        consumers=["全部数据源的写入链路"],
    )

    async def _check(self, db: AsyncSession) -> HealthResult:
        try:
            info = await asyncio.wait_for(asyncio.to_thread(_probe), timeout=10)
        except asyncio.TimeoutError:
            return HealthResult(
                status=HealthStatus.FAILED,
                message="探测超时，RabbitMQ 可能不可达",
            )

        workers: list[str] = info["workers"]
        declared: list[str] = info["declared_queues"]
        consumed: list[str] = info["consumed_queues"]
        backlog: dict[str, int] = info["backlog"]
        total_backlog = sum(backlog.values())

        # 只有声明了的队列才算「应被消费」
        uncovered = [q for q in declared if q not in consumed]

        extra = {
            "worker_count": len(workers),
            "workers": ", ".join(workers) or "（无）",
            "backlog_total": total_backlog,
            "backlog_detail": ", ".join(f"{k}={v}" for k, v in backlog.items()),
            "uncovered_queues": ", ".join(uncovered) or "（无）",
        }

        # 故障一：没有任何 worker
        if not workers:
            return HealthResult(
                status=HealthStatus.FAILED,
                message=(
                    f"无存活 Worker，{total_backlog} 个任务堆积无人执行；"
                    f"请启动 scripts/start_celery_worker.bat"
                ),
                extra=extra,
            )

        # 故障二：worker 在跑，但有队列没人消费（最隐蔽）
        if uncovered:
            return HealthResult(
                status=HealthStatus.FAILED,
                message=(
                    f"队列 {', '.join(uncovered)} 无消费者，任务将永久堆积；"
                    f"请在 worker 启动参数 -Q 中补上"
                ),
                extra=extra,
            )

        # 堆积过多：worker 处理不过来或任务卡住
        if total_backlog > _BACKLOG_WARN:
            return HealthResult(
                status=HealthStatus.DEGRADED,
                message=f"{len(workers)} 个 Worker 在线，但堆积 {total_backlog} 个任务，消费能力可能不足",
                extra=extra,
            )

        return HealthResult(
            status=HealthStatus.OK,
            message=f"{len(workers)} 个 Worker 在线，{len(declared)} 个队列均有消费者，堆积 {total_backlog}",
            extra=extra,
        )
