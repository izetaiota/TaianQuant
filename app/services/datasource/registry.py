"""数据源注册表 — 注册、检索、健康检查编排。"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.datasource.base import Category, DataSource, HealthResult, HealthStatus
from app.services.datasource.cache import get_cache

logger = logging.getLogger(__name__)

DATASOURCE_OVERRIDES_KEY = "DATASOURCE_OVERRIDES"


class DataSourceRegistry:
    """数据源注册表（进程内单例）"""

    def __init__(self) -> None:
        self._sources: dict[str, DataSource] = {}
        self._overrides: dict[str, dict[str, Any]] = {}
        self._overrides_loaded: bool = False

    # ------------------------------------------------------------------ #
    # 注册与检索
    # ------------------------------------------------------------------ #

    def register(self, source: DataSource) -> None:
        sid = source.meta.id
        if sid in self._sources:
            logger.warning("[datasource] 重复注册，已覆盖: %s", sid)
        ov = self._overrides.get(sid)
        if ov:
            if "enabled" in ov:
                source.enabled = bool(ov["enabled"])
            if "ttl" in ov:
                source.ttl_override = int(ov["ttl"]) if ov["ttl"] is not None else None
        self._sources[sid] = source

    def is_enabled(self, source_id: str) -> bool:
        src = self.get(source_id)
        return True if src is None else bool(src.enabled)

    def effective_ttl(self, source_id: str) -> int:
        src = self.get(source_id)
        if src is None:
            return 60
        return src.effective_ttl

    def apply_overrides(self, overrides: dict[str, dict[str, Any]] | None) -> None:
        """把配置覆盖映射同步到注册表内的适配器实例。"""
        clean: dict[str, dict[str, Any]] = {}
        for sid, raw in (overrides or {}).items():
            if not isinstance(raw, dict):
                continue
            item: dict[str, Any] = {}
            if "enabled" in raw and raw["enabled"] is not None:
                item["enabled"] = bool(raw["enabled"])
            if "ttl" in raw:
                item["ttl"] = int(raw["ttl"]) if raw["ttl"] is not None else None
            if item:
                clean[sid] = item
        self._overrides = clean
        for sid, src in self._sources.items():
            ov = clean.get(sid, {})
            src.enabled = ov.get("enabled", True)
            src.ttl_override = ov.get("ttl")

    async def load_overrides(self, db: AsyncSession, *, force: bool = False) -> dict[str, dict[str, Any]]:
        """从 SystemConfig 读取已持久化的数据源启停与 TTL 配置。"""
        if self._overrides_loaded and not force:
            return dict(self._overrides)
        from app.models.config import SystemConfig

        try:
            row = (
                await db.execute(
                    select(SystemConfig).where(SystemConfig.key == DATASOURCE_OVERRIDES_KEY)
                )
            ).scalar_one_or_none()
            parsed = json.loads(row.value) if (row and row.value) else {}
            if isinstance(parsed, dict):
                self.apply_overrides(parsed)
        except Exception as exc:
            logger.warning("[datasource] 加载持久化配置失败，使用默认值: %s", exc)
        self._overrides_loaded = True
        return dict(self._overrides)

    async def save_override(
        self,
        db: AsyncSession,
        source_id: str,
        *,
        enabled: bool | None = None,
        ttl: int | None = None,
        reset_ttl: bool = False,
    ) -> dict[str, Any]:
        """更新单个数据源的启停 / TTL 并持久化到 SystemConfig。"""
        from app.models.config import SystemConfig

        if not self._overrides_loaded:
            await self.load_overrides(db)

        next_map = {k: dict(v) for k, v in self._overrides.items()}
        cur = dict(next_map.get(source_id, {}))
        if enabled is not None:
            cur["enabled"] = bool(enabled)
        if reset_ttl:
            cur.pop("ttl", None)
        elif ttl is not None:
            cur["ttl"] = int(ttl)

        if cur == {"enabled": True}:
            cur = {}
        if cur:
            next_map[source_id] = cur
        else:
            next_map.pop(source_id, None)

        self.apply_overrides(next_map)

        payload = json.dumps(self._overrides, ensure_ascii=False)
        existing = (
            await db.execute(
                select(SystemConfig).where(SystemConfig.key == DATASOURCE_OVERRIDES_KEY)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                SystemConfig(
                    key=DATASOURCE_OVERRIDES_KEY,
                    value=payload,
                    group="datasource",
                    remark="数据源启停与缓存 TTL 覆盖配置",
                )
            )
        else:
            existing.value = payload
            existing.group = "datasource"
        await db.commit()
        return dict(self._overrides.get(source_id, {}))

    def get(self, source_id: str) -> DataSource | None:
        return self._sources.get(source_id)

    def all(self) -> list[DataSource]:
        return list(self._sources.values())

    def by_category(self) -> dict[str, list[DataSource]]:
        grouped: dict[str, list[DataSource]] = {}
        for s in self._sources.values():
            grouped.setdefault(s.meta.category.value, []).append(s)
        return grouped

    def categories(self) -> list[dict]:
        """分类列表（含每类数量），供前端渲染分组 Tab"""
        grouped = self.by_category()
        return [
            {"value": c.value, "label": c.label, "count": len(grouped.get(c.value, []))}
            for c in Category
            if grouped.get(c.value)
        ]

    # ------------------------------------------------------------------ #
    # 健康检查
    # ------------------------------------------------------------------ #

    async def health_of(self, db: AsyncSession, source_id: str) -> HealthResult | None:
        src = self.get(source_id)
        if src is None:
            return None
        return await src.health(db)

    async def health_all(
        self, db: AsyncSession, source_ids: list[str] | None = None, timeout: float = 15.0
    ) -> dict[str, HealthResult]:
        """并发探活。单源异常/超时不影响其它源。

        注意：多个探活共用同一个 AsyncSession 会有并发冲突，故这里**串行执行**
        DB 类探活、并发执行纯网络探活是更优做法；当前实现为串行，保证会话安全，
        数据源数量少（<20）时开销可接受。
        """
        targets = [s for s in self.all() if source_ids is None or s.meta.id in source_ids]
        results: dict[str, HealthResult] = {}
        for src in targets:
            try:
                results[src.meta.id] = await asyncio.wait_for(src.health(db), timeout=timeout)
            except asyncio.TimeoutError:
                results[src.meta.id] = HealthResult(
                    status=HealthStatus.FAILED, message=f"探活超时（>{timeout:.0f}s）"
                )
            except Exception as e:
                logger.warning("[datasource] 探活异常 %s: %s", src.meta.id, e)
                results[src.meta.id] = HealthResult(
                    status=HealthStatus.FAILED, message=str(e)[:200]
                )
        return results

    # ------------------------------------------------------------------ #
    # 概览
    # ------------------------------------------------------------------ #

    async def overview(self, db: AsyncSession) -> dict:
        """总览统计：各状态数量 + 缓存指标"""
        health = await self.health_all(db)
        counts = {s.value: 0 for s in HealthStatus}
        for r in health.values():
            counts[r.status.value] += 1
        return {
            "total": len(self._sources),
            "status_counts": counts,
            "cache": get_cache().stats_dict(),
        }


_registry: DataSourceRegistry | None = None


def get_registry() -> DataSourceRegistry:
    """获取注册表单例（首次调用时自动装载内置适配器）"""
    global _registry
    if _registry is None:
        _registry = DataSourceRegistry()
        _bootstrap(_registry)
    return _registry


def _bootstrap(registry: DataSourceRegistry) -> None:
    """装载内置适配器。延迟导入避免循环依赖。"""
    from app.services.datasource.adapters import build_all

    for src in build_all():
        registry.register(src)
    logger.info("[datasource] 已注册 %d 个数据源", len(registry.all()))
