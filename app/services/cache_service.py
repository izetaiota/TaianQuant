"""
Redis 缓存服务
- 实时行情缓存：realtime:{ts_code} → Hash，TTL 60s
- 热点股票榜：hot_stocks → Sorted Set
- 指标缓存：indicator:{ts_code}:{period} → Hash，TTL 1h
- API 限流：ratelimit:{key} → 计数器，TTL 60s
"""
import json
import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

_pool: aioredis.ConnectionPool | None = None


def get_redis_pool() -> aioredis.ConnectionPool:
    global _pool
    if _pool is None:
        _pool = aioredis.ConnectionPool.from_url(
            settings.REDIS_URL,
            max_connections=20,
            decode_responses=True,
        )
    return _pool


async def get_redis() -> aioredis.Redis:
    return aioredis.Redis(connection_pool=get_redis_pool())


async def close_redis_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


class CacheService:
    """Redis 缓存操作封装"""

    TTL_REALTIME = 60
    TTL_INDICATOR = 3600
    TTL_RATELIMIT = 60

    def __init__(self, redis: aioredis.Redis):
        self.r = redis

    # ------------------------------------------------------------------ #
    # 实时行情缓存
    # ------------------------------------------------------------------ #

    async def set_realtime(self, ts_code: str, data: dict[str, Any]) -> None:
        key = f"realtime:{ts_code}"
        await self.r.hset(key, mapping={k: str(v) for k, v in data.items() if v is not None})
        await self.r.expire(key, self.TTL_REALTIME)

    async def get_realtime(self, ts_code: str) -> dict[str, str] | None:
        key = f"realtime:{ts_code}"
        data = await self.r.hgetall(key)
        return data if data else None

    async def delete_realtime(self, ts_code: str) -> None:
        await self.r.delete(f"realtime:{ts_code}")

    # ------------------------------------------------------------------ #
    # 热点股票榜（Sorted Set，score = 热度值）
    # ------------------------------------------------------------------ #

    async def update_hot_score(self, ts_code: str, score: float) -> None:
        await self.r.zadd("hot_stocks", {ts_code: score})

    async def get_hot_stocks(self, top_n: int = 20) -> list[tuple[str, float]]:
        results = await self.r.zrevrange("hot_stocks", 0, top_n - 1, withscores=True)
        return [(item, score) for item, score in results]

    # ------------------------------------------------------------------ #
    # 技术指标缓存
    # ------------------------------------------------------------------ #

    async def set_indicators(self, ts_code: str, period: str, data: dict[str, Any]) -> None:
        key = f"indicator:{ts_code}:{period}"
        await self.r.set(key, json.dumps(data, default=str), ex=self.TTL_INDICATOR)

    async def get_indicators(self, ts_code: str, period: str) -> dict | None:
        key = f"indicator:{ts_code}:{period}"
        raw = await self.r.get(key)
        return json.loads(raw) if raw else None

    async def invalidate_indicators(self, ts_code: str) -> None:
        keys: list[str] = []
        for pattern in (f"indicator:{ts_code}:*", f"api:indicator:{ts_code}:*"):
            keys.extend([k async for k in self.r.scan_iter(match=pattern, count=100)])
        if keys:
            await self.r.delete(*keys)

    # ------------------------------------------------------------------ #
    # API 限流（Lua 原子 INCR + EXPIRE）
    # ------------------------------------------------------------------ #

    _RATE_LIMIT_LUA = """
    local current = redis.call('INCR', KEYS[1])
    if current == 1 then
        redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    end
    return current
    """

    _UNLOCK_LUA = """
    if redis.call('GET', KEYS[1]) == ARGV[1] then
        return redis.call('DEL', KEYS[1])
    end
    return 0
    """

    async def check_rate_limit(self, key: str, limit: int = 60, window_seconds: int | None = None) -> bool:
        """返回 True 表示未超限，False 表示已超限"""
        rkey = f"ratelimit:{key}"
        ttl = window_seconds if window_seconds is not None else self.TTL_RATELIMIT
        current = int(await self.r.eval(self._RATE_LIMIT_LUA, 1, rkey, ttl))
        return current <= limit

    async def acquire_task_lock(self, lock_name: str, token: str, ttl_seconds: int = 900) -> bool:
        """获取分布式任务防重入锁，成功返回 True。"""
        return bool(await self.r.set(f"tasklock:{lock_name}", token, nx=True, ex=ttl_seconds))

    async def release_task_lock(self, lock_name: str, token: str) -> bool:
        """仅当锁仍归当前 token 持有时释放。"""
        return bool(await self.r.eval(self._UNLOCK_LUA, 1, f"tasklock:{lock_name}", token))

    # ------------------------------------------------------------------ #
    # 通用 JSON 缓存
    # ------------------------------------------------------------------ #

    async def set_json(self, key: str, data: Any, ttl: int = 300) -> None:
        await self.r.set(key, json.dumps(data, default=str), ex=ttl)

    async def get_json(self, key: str) -> Any | None:
        raw = await self.r.get(key)
        return json.loads(raw) if raw else None


@asynccontextmanager
async def distributed_task_lock(lock_name: str, ttl_seconds: int = 900):
    """Celery/异步任务分布式防重入锁上下文管理器。

    - 为当前事件循环创建独立 Redis 客户端并在退出时关闭（兼容 Celery asyncio.run）。
    - 获取锁成功 yield True，已被其他任务占用 yield False。
    - Redis 不可用时降级放行（yield True）并记录警告，避免阻塞正常任务。
    """
    token = uuid.uuid4().hex
    client: aioredis.Redis | None = None
    svc: CacheService | None = None
    acquired = True
    try:
        client = aioredis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=2)
        svc = CacheService(client)
        acquired = await svc.acquire_task_lock(lock_name, token, ttl_seconds=ttl_seconds)
    except Exception as exc:
        logger.warning("[task_lock] Redis 不可用，降级放行锁 %s: %s", lock_name, exc)
        acquired = True
        svc = None

    try:
        yield acquired
    finally:
        if acquired and svc is not None:
            try:
                await svc.release_task_lock(lock_name, token)
            except Exception as exc:
                logger.warning("[task_lock] 释放锁 %s 失败: %s", lock_name, exc)
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                pass
