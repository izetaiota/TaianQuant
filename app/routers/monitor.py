import asyncio
import os
import platform
import time
from datetime import datetime
from functools import partial

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.response import ok
from app.core.utils import fmt_dt
from app.models.strategy import AlertEvent, AlertRule
from app.schemas.strategy import AlertEventOut, AlertRuleCreate, AlertRuleOut, SystemHealthOut
from app.routers.auth import current_user
from app.services.monitor_service import MonitorService

router = APIRouter(prefix="/monitor", tags=["监控告警"], dependencies=[Depends(current_user)])
_svc = MonitorService()

_net_last: dict = {}


def _collect_sys_stats() -> dict:
    cpu_pct = psutil.cpu_percent(interval=0.5)
    cpu_count = psutil.cpu_count(logical=True) or os.cpu_count()
    try:
        cpu_freq = psutil.cpu_freq()
    except (RuntimeError, OSError, NotImplementedError):
        # Apple Silicon / 部分虚拟化环境不暴露 CPU 频率节点，降级为 None
        cpu_freq = None

    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()

    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                "mountpoint": part.mountpoint,
                "total_gb": round(usage.total / 1024 ** 3, 1),
                "used_gb": round(usage.used / 1024 ** 3, 1),
                "percent": usage.percent,
            })
        except (PermissionError, OSError):
            continue

    net_now = psutil.net_io_counters()
    now_ts = time.time()
    net_speed_recv = 0.0
    net_speed_sent = 0.0
    global _net_last
    if _net_last:
        dt = now_ts - _net_last["ts"]
        if dt > 0:
            net_speed_recv = round((net_now.bytes_recv - _net_last["recv"]) / dt / 1024, 1)
            net_speed_sent = round((net_now.bytes_sent - _net_last["sent"]) / dt / 1024, 1)
    _net_last = {"ts": now_ts, "recv": net_now.bytes_recv, "sent": net_now.bytes_sent}

    boot_ts = psutil.boot_time()
    uptime_s = int(time.time() - boot_ts)
    uptime_str = f"{uptime_s // 86400}天 {(uptime_s % 86400) // 3600}时 {(uptime_s % 3600) // 60}分"

    ram_used_bytes = max(0, vm.total - vm.available)

    return {
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "uptime": uptime_str,
        "boot_time": fmt_dt(datetime.utcfromtimestamp(boot_ts)),
        "process_count": len(psutil.pids()),
        "cpu": {
            "percent": cpu_pct,
            "count": cpu_count,
            "freq_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
        },
        "ram": {
            "total_gb": round(vm.total / 1024 ** 3, 1),
            "used_gb": round(ram_used_bytes / 1024 ** 3, 1),
            "percent": vm.percent,
        },
        "swap": {
            "total_gb": round(sw.total / 1024 ** 3, 1),
            "used_gb": round(sw.used / 1024 ** 3, 1),
            "percent": sw.percent,
        },
        "disks": disks,
        "network": {
            "recv_kb_s": net_speed_recv,
            "sent_kb_s": net_speed_sent,
            "total_recv_gb": round(net_now.bytes_recv / 1024 ** 3, 2),
            "total_sent_gb": round(net_now.bytes_sent / 1024 ** 3, 2),
        },
    }


@router.get("/sys-stats", summary="系统资源监控")
async def sys_stats():
    loop = asyncio.get_event_loop()
    data = await loop.run_in_executor(None, _collect_sys_stats)
    return ok(data)


@router.get("/services", summary="中间件服务状态")
async def services_status(db: AsyncSession = Depends(get_db)):
    result = {}

    # ── TimescaleDB ──────────────────────────────────────────────
    try:
        r = await db.execute(text("SELECT version()"))
        pg_ver = r.scalar()
        r2 = await db.execute(text(
            "SELECT count(*) FROM timescaledb_information.hypertables"
        ))
        ht_count = r2.scalar()
        r3 = await db.execute(text(
            "SELECT pg_size_pretty(pg_database_size(current_database()))"
        ))
        db_size = r3.scalar()
        result["timescaledb"] = {
            "status": "ok",
            "version": pg_ver.split(" ")[1] if pg_ver else "unknown",
            "hypertables": ht_count,
            "db_size": db_size,
            "host": f"{settings.DB_HOST}:{settings.DB_PORT}",
            "database": settings.DB_NAME,
        }
    except Exception as e:
        result["timescaledb"] = {"status": "error", "error": str(e)}

    # ── Redis ────────────────────────────────────────────────────
    try:
        import redis as redis_lib
        r_client = redis_lib.Redis(
            host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB,
            socket_connect_timeout=2
        )
        info = r_client.info()
        result["redis"] = {
            "status": "ok",
            "version": info.get("redis_version"),
            "used_memory": info.get("used_memory_human"),
            "connected_clients": info.get("connected_clients"),
            "uptime_days": info.get("uptime_in_days"),
            "host": f"{settings.REDIS_HOST}:{settings.REDIS_PORT}",
        }
        r_client.close()
    except Exception as e:
        result["redis"] = {"status": "error", "error": str(e)}

    # ── RabbitMQ ─────────────────────────────────────────────────
    try:
        import httpx
        mgt_url = f"http://{settings.RABBITMQ_HOST}:15672/api/overview"
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            resp = await client.get(
                mgt_url,
                auth=(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
            )
        if resp.status_code == 200:
            data = resp.json()
            result["rabbitmq"] = {
                "status": "ok",
                "version": data.get("rabbitmq_version"),
                "erlang_version": data.get("erlang_version"),
                "queues": data["object_totals"].get("queues", 0),
                "consumers": data["object_totals"].get("consumers", 0),
                "messages_ready": data.get("queue_totals", {}).get("messages_ready", 0),
                "host": f"{settings.RABBITMQ_HOST}:{settings.RABBITMQ_PORT}",
                "vhost": settings.RABBITMQ_VHOST,
            }
        else:
            result["rabbitmq"] = {"status": "error", "error": f"HTTP {resp.status_code}"}
    except Exception as e:
        result["rabbitmq"] = {"status": "error", "error": str(e)}

    return ok(result)


@router.get("/health", response_model=SystemHealthOut, summary="系统健康检查")
async def system_health(db: AsyncSession = Depends(get_db)):
    data = await _svc.full_health(db)
    return SystemHealthOut(**data)


@router.get("/data-gap/{ts_code}", summary="数据缺口检测")
async def data_gap_check(
    ts_code: str,
    days: int = Query(30, ge=7, le=365),
    db: AsyncSession = Depends(get_db),
):
    gaps = await _svc.detect_data_gaps(db, ts_code.upper(), days=days)
    return {"ts_code": ts_code.upper(), "days": days, "gaps": gaps, "gap_count": len(gaps)}


# ------------------------------------------------------------------ #
# 告警规则
# ------------------------------------------------------------------ #

@router.post("/rules", response_model=AlertRuleOut, summary="创建告警规则")
async def create_rule(body: AlertRuleCreate, db: AsyncSession = Depends(get_db)):
    rule = AlertRule(**body.model_dump())
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.get("/rules", response_model=list[AlertRuleOut], summary="查询告警规则")
async def list_rules(db: AsyncSession = Depends(get_db)):
    return list((await db.execute(
        select(AlertRule).order_by(AlertRule.created_at.desc())
    )).scalars().all())


@router.patch("/rules/{rule_id}/pause", summary="暂停/恢复告警规则")
async def toggle_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    rule = (await db.execute(select(AlertRule).where(AlertRule.id == rule_id))).scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="规则不存在")
    rule.status = "active" if rule.status == "paused" else "paused"
    await db.commit()
    return {"id": rule_id, "status": rule.status}


# ------------------------------------------------------------------ #
# 告警事件
# ------------------------------------------------------------------ #

@router.post("/alerts/emit", summary="手动发出告警事件")
async def emit_alert(
    level: str = Query("warning", description="info / warning / critical"),
    title: str = Query(...),
    detail: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    event = await _svc.emit_alert(db, level=level, title=title, detail=detail)
    return AlertEventOut.model_validate(event)


@router.get("/alerts", response_model=list[AlertEventOut], summary="查询告警事件")
async def list_alerts(
    unresolved_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    events = await _svc.get_alerts(db, unresolved_only=unresolved_only, limit=limit)
    return [AlertEventOut.model_validate(e) for e in events]


@router.patch("/alerts/{event_id}/resolve", summary="标记告警已处理")
async def resolve_alert(event_id: int, db: AsyncSession = Depends(get_db)):
    ok = await _svc.resolve_alert(db, event_id)
    if not ok:
        raise HTTPException(status_code=404, detail="告警事件不存在")
    return {"id": event_id, "resolved": True}
