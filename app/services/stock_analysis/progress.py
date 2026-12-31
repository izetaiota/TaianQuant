"""Redis 进度追踪器 — 供 Agent 节点和 SSE 端点使用"""
import json
import logging
from datetime import datetime

import redis

from app.core.config import settings
from app.services.stock_analysis.config import ANALYST_ORDER, ANALYST_STEP_LABELS, PROGRESS_RANGES

logger = logging.getLogger(__name__)

_redis_client: redis.Redis | None = None


def _get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB,
            decode_responses=True,
        )
    return _redis_client


def _key(task_id: str) -> str:
    return f"analysis:progress:{task_id}"


def _analysts_key(task_id: str) -> str:
    return f"analysis:analysts:{task_id}"


def reset_analysts(task_id: str) -> None:
    """开始新一轮分析前清掉上一次留下的已完成标记。"""
    try:
        _get_redis().delete(_analysts_key(task_id))
    except Exception as e:
        logger.warning("清理分析标记失败: %s", e)


def update_progress(
    task_id: str,
    *,
    status: str = "running",
    progress: int = 0,
    step: str = "",
    message: str = "",
) -> None:
    """写入 Redis 进度快照 (同步，可在 Celery worker 中调用)"""
    try:
        r = _get_redis()
        data = {
            "task_id": task_id,
            "status": status,
            "progress": progress,
            "step": step,
            "message": message,
            "updated_at": datetime.utcnow().isoformat(),
        }
        r.setex(_key(task_id), settings.ANALYSIS_PROGRESS_TTL, json.dumps(data))
    except Exception as e:
        logger.warning("进度写入 Redis 失败: %s", e)


def get_progress(task_id: str) -> dict:
    """读取 Redis 进度快照"""
    try:
        r = _get_redis()
        raw = r.get(_key(task_id))
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning("进度读取 Redis 失败: %s", e)
    return {
        "task_id": task_id,
        "status": "unknown",
        "progress": 0,
        "step": "",
        "message": "",
        "updated_at": "",
    }


def mark_analyst_done(task_id: str, dimension: str, *, total: int, failed: bool = False) -> None:
    """三位分析师并行时，用已完成的维度数推进进度。

    步骤名始终取第一个还没完成的维度：前端按步骤顺序号判断完成情况，
    各节点各报各的步骤名会让步骤条来回跳。
    """
    done, finished = 1, {dimension}
    try:
        r = _get_redis()
        key = _analysts_key(task_id)
        r.sadd(key, dimension)
        r.expire(key, settings.ANALYSIS_PROGRESS_TTL)
        done, finished = int(r.scard(key)), set(r.smembers(key) or [])
    except Exception as e:
        logger.warning("分析标记写入 Redis 失败: %s", e)

    start, end = PROGRESS_RANGES["analysts"]
    progress = min(end, start + (end - start) * done // max(total, 1))
    step = next((d for d in ANALYST_ORDER if d not in finished), ANALYST_ORDER[-1])
    state = "失败" if failed else "完成"
    pending = [ANALYST_STEP_LABELS[d] for d in ANALYST_ORDER if d not in finished]
    message = f"{ANALYST_STEP_LABELS[dimension]}{state}（{done}/{total}）"
    message += f"，等待{'、'.join(pending)}" if pending and done < total else ""
    update_progress(task_id, status="running", progress=progress, step=step, message=message)


def delete_progress(task_id: str) -> None:
    try:
        r = _get_redis()
        r.delete(_key(task_id))
        r.delete(_analysts_key(task_id))
    except Exception:
        pass
