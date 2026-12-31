"""进程内 TTL 缓存 — in-flight 合并 + 失败退避 + 负缓存 + 有界 LRU。

与 `app/services/cache_service.py`（Redis）的分工：
- Redis 缓存：跨进程共享的业务数据（行情快照、指标结果）
- 本模块：**进程内**上游请求收敛。in-flight 合并必须在进程内完成，Redis 做不到。

三个关键能力：
1. in-flight 合并：并发未命中共享同一次上游请求，不重复打上游
2. 失败退避 + 负缓存：5s → 15s → 45s → 120s，成功即复位；
   退避窗口内不再打上游，有旧数据降级返回，无旧数据抛 UpstreamDegraded
3. 有界 LRU：超限先清过期，再按插入序淘汰
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable

CACHE_MAX = 2000
# 时序指标：按分钟分桶，最多保留 24 小时（进程内存，重启即清）
TIMELINE_MAX_MINUTES = 24 * 60
# 失败退避阶梯（秒）：与参考项目报价通道口径一致
BACKOFF_STEPS: tuple[int, ...] = (5, 15, 45, 120)

_MISSING = object()


class UpstreamDegraded(RuntimeError):
    """上游处于退避窗口且无历史数据可降级返回"""


def backoff_of(fail_count: int) -> int:
    """连续失败次数 → 退避秒数（上限为阶梯最后一档）"""
    if fail_count <= 0:
        return 0
    return BACKOFF_STEPS[min(fail_count - 1, len(BACKOFF_STEPS) - 1)]


@dataclass
class _Entry:
    ts: float = 0.0                     # 数据写入时间（monotonic）
    data: Any = _MISSING                # 缓存数据
    ttl: float = 60.0                   # 软有效期（秒）
    max_age: float = 300.0              # 硬有效期上限（秒，超时禁止旧数据兜底）
    provenance: str = ""                # 实际命中数据来源
    fail_at: float | None = None        # 最近失败时间
    fail_count: int = 0                 # 连续失败次数
    inflight: asyncio.Future | None = None


@dataclass
class CacheStats:
    hits: int = 0         # 新鲜命中
    misses: int = 0       # 未命中（触发上游）
    merged: int = 0       # in-flight 合并次数
    degraded: int = 0     # 退避窗口内降级返回旧数据
    stale_hits: int = 0   # 过期兜底命中（is_stale=True）
    hard_expired: int = 0 # 超过硬 TTL 拒绝兜底次数
    errors: int = 0       # 上游失败次数
    upstream: int = 0     # 实际打上游次数

    def to_dict(self, size: int = 0, backoff_keys: int = 0) -> dict:
        total = self.hits + self.misses + self.merged + self.degraded
        hit_rate = round((self.hits + self.merged) / total * 100, 2) if total else 0.0
        return {
            "hits": self.hits,
            "misses": self.misses,
            "merged": self.merged,
            "degraded": self.degraded,
            "stale_hits": self.stale_hits,
            "hard_expired": self.hard_expired,
            "errors": self.errors,
            "upstream": self.upstream,
            "hit_rate": hit_rate,
            "size": size,
            "backoff_keys": backoff_keys,
        }


class TTLCache:
    """带 in-flight 合并与失败退避的进程内缓存"""

    def __init__(self, max_size: int = CACHE_MAX):
        self._store: dict[str, _Entry] = {}
        self._max = max_size
        self.stats = CacheStats()
        # 分钟粒度时序桶：{分钟时间戳(epoch分钟): {指标: 计数}}
        self._timeline: dict[int, dict[str, int]] = {}

    # ------------------------------------------------------------------ #
    # 时序指标
    # ------------------------------------------------------------------ #

    def _tick(self, metric: str) -> None:
        """记一笔指标到当前分钟桶（与累计 stats 同步递增）"""
        minute = int(time.time() // 60)
        bucket = self._timeline.get(minute)
        if bucket is None:
            bucket = {}
            self._timeline[minute] = bucket
            # 超出保留窗口的旧桶直接丢弃
            if len(self._timeline) > TIMELINE_MAX_MINUTES:
                cutoff = minute - TIMELINE_MAX_MINUTES
                for m in [m for m in self._timeline if m <= cutoff]:
                    del self._timeline[m]
        bucket[metric] = bucket.get(metric, 0) + 1

    def timeline(self, minutes: int = 60, bucket_minutes: int = 5) -> list[dict]:
        """返回最近 `minutes` 分钟的聚合时序，按 `bucket_minutes` 分桶。

        空区间也会补 0，便于前端直接画连续曲线。
        """
        bucket_minutes = max(1, bucket_minutes)
        now_min = int(time.time() // 60)
        start = now_min - minutes + 1

        slots: list[dict] = []
        for edge in range(start, now_min + 1, bucket_minutes):
            agg = {"hits": 0, "misses": 0, "merged": 0, "degraded": 0, "errors": 0, "upstream": 0}
            for m in range(edge, min(edge + bucket_minutes, now_min + 1)):
                for k, v in self._timeline.get(m, {}).items():
                    if k in agg:
                        agg[k] += v
            served = agg["hits"] + agg["merged"]
            total = served + agg["misses"] + agg["degraded"]
            slots.append({
                "time": datetime.fromtimestamp(edge * 60).strftime("%H:%M"),
                "requests": total,
                "hit_rate": round(served / total * 100, 1) if total else 0.0,
                **agg,
            })
        return slots

    # ------------------------------------------------------------------ #
    # 读写
    # ------------------------------------------------------------------ #

    async def cached_with_meta(
        self,
        key: str,
        ttl: float,
        fn: Callable[[], Awaitable[Any]],
        *,
        max_age: float | None = None,
        source: str = "upstream",
    ) -> tuple[Any, dict[str, Any]]:
        """取缓存并返回数据及状态元数据（软/硬双 TTL + is_stale + provenance）。"""
        now = time.monotonic()
        soft_ttl = float(ttl)
        hard_ttl = max(float(max_age), soft_ttl) if max_age is not None else max(soft_ttl * 5.0, 300.0)
        e = self._store.get(key)

        if e is not None:
            age = max(0.0, now - e.ts) if e.ts > 0 else float("inf")
            eff_soft = e.ttl or soft_ttl
            eff_hard = e.max_age or hard_ttl
            # 1) 新鲜命中（未超软 TTL）
            if e.data is not _MISSING and age < eff_soft:
                self.stats.hits += 1
                self._tick("hits")
                return e.data, {
                    "is_stale": False,
                    "age_s": round(age, 2),
                    "provenance": e.provenance or source,
                    "cache_state": "fresh",
                }
            # 2) 已有在途请求（或半开探测）→ 合并等待
            if e.inflight is not None and not e.inflight.done():
                self.stats.merged += 1
                self._tick("merged")
                return await asyncio.shield(e.inflight)
            # 3) 失败退避窗口内 → 未超硬 TTL 可降级返回并标注 is_stale=True，超时拒绝兜底
            if e.fail_at is not None and now - e.fail_at < backoff_of(e.fail_count):
                if e.data is not _MISSING and age <= eff_hard:
                    self.stats.degraded += 1
                    self.stats.stale_hits += 1
                    self._tick("degraded")
                    return e.data, {
                        "is_stale": True,
                        "age_s": round(age, 2),
                        "provenance": e.provenance or source,
                        "cache_state": "stale_backoff",
                    }
                if e.data is not _MISSING and age > eff_hard:
                    self.stats.hard_expired += 1
                raise UpstreamDegraded(f"上游降级中（连续失败 {e.fail_count} 次），暂不重试：{key}")

        self.stats.misses += 1
        self._tick("misses")
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()

        prev = e or _Entry()
        self._put(key, _Entry(
            ts=prev.ts, data=prev.data, ttl=soft_ttl, max_age=hard_ttl,
            provenance=prev.provenance or source,
            fail_at=prev.fail_at, fail_count=prev.fail_count, inflight=fut,
        ))

        try:
            self.stats.upstream += 1
            self._tick("upstream")
            data = await fn()
        except Exception as exc:
            self.stats.errors += 1
            self._tick("errors")
            cur = self._store.get(key)
            old = cur.data if cur is not None else _MISSING
            old_age = max(0.0, time.monotonic() - cur.ts) if (cur and cur.ts > 0) else float("inf")
            if old is not _MISSING and old_age <= hard_ttl:
                meta = {
                    "is_stale": True,
                    "age_s": round(old_age, 2),
                    "provenance": (cur.provenance if cur else "") or source,
                    "cache_state": "stale_fallback",
                }
                self._put(key, _Entry(
                    ts=cur.ts if cur else 0.0, data=old, ttl=soft_ttl, max_age=hard_ttl,
                    provenance=meta["provenance"],
                    fail_at=time.monotonic(),
                    fail_count=(cur.fail_count + 1) if cur else 1,
                    inflight=None,
                ))
                if not fut.done():
                    fut.set_result((old, meta))
                self.stats.degraded += 1
                self.stats.stale_hits += 1
                self._tick("degraded")
                return old, meta

            if old is not _MISSING and old_age > hard_ttl:
                self.stats.hard_expired += 1
            self._put(key, _Entry(
                ts=cur.ts if cur else 0.0, data=_MISSING, ttl=soft_ttl, max_age=hard_ttl,
                provenance=source,
                fail_at=time.monotonic(),
                fail_count=(cur.fail_count + 1) if cur else 1,
                inflight=None,
            ))
            if not fut.done():
                fut.set_exception(exc)
                fut.add_done_callback(lambda f: f.exception())
            raise
        else:
            prov = source
            meta = {"is_stale": False, "age_s": 0.0, "provenance": prov, "cache_state": "miss_live"}
            self._put(key, _Entry(
                ts=time.monotonic(), data=data, ttl=soft_ttl, max_age=hard_ttl,
                provenance=prov, inflight=None,
            ))
            if not fut.done():
                fut.set_result((data, meta))
            return data, meta

    async def cached(
        self,
        key: str,
        ttl: float,
        fn: Callable[[], Awaitable[Any]],
        *,
        max_age: float | None = None,
        source: str = "upstream",
    ) -> Any:
        """取缓存或调用 fn 拉取。fn 必须是返回 awaitable 的无参调用。"""
        data, _meta = await self.cached_with_meta(key, ttl, fn, max_age=max_age, source=source)
        return data

    # ------------------------------------------------------------------ #
    # 维护
    # ------------------------------------------------------------------ #

    def _put(self, key: str, entry: _Entry) -> None:
        """写入并维持插入序（用于 LRU 淘汰）"""
        if key in self._store:
            del self._store[key]
        self._store[key] = entry
        if len(self._store) <= self._max:
            return
        self.sweep()
        while len(self._store) > self._max:
            victim = next((k for k, v in self._store.items() if v.inflight is None), None)
            if victim is None:
                break  # 全部在途，不淘汰
            del self._store[victim]

    def sweep(self) -> int:
        """清理过期且不在退避窗口内的条目，返回清理数量"""
        now = time.monotonic()
        removed = 0
        for k in list(self._store.keys()):
            v = self._store[k]
            if v.inflight is not None:
                continue
            in_backoff = v.fail_at is not None and now - v.fail_at < backoff_of(v.fail_count)
            hard_limit = max(v.max_age or 0.0, v.ttl or 60.0)
            if v.data is _MISSING or (now - v.ts > hard_limit and not in_backoff):
                del self._store[k]
                removed += 1
        return removed

    def invalidate(self, key: str) -> bool:
        """失效单个 key（手动刷新用）"""
        return self._store.pop(key, None) is not None

    def invalidate_prefix(self, prefix: str) -> int:
        """按前缀批量失效，返回失效数量"""
        keys = [k for k in self._store if k.startswith(prefix)]
        for k in keys:
            del self._store[k]
        return len(keys)

    def backoff_keys(self) -> list[str]:
        """当前处于退避窗口的 key 列表"""
        now = time.monotonic()
        return [
            k for k, v in self._store.items()
            if v.fail_at is not None and now - v.fail_at < backoff_of(v.fail_count)
        ]

    def stats_dict(self) -> dict:
        return self.stats.to_dict(size=len(self._store), backoff_keys=len(self.backoff_keys()))


# 全局单例：数据源层共用一份进程内缓存
_cache: TTLCache | None = None


def get_cache() -> TTLCache:
    global _cache
    if _cache is None:
        _cache = TTLCache()
    return _cache
