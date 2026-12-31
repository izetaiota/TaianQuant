"""数据中心 → 数据源 API。

对应前端页面 /data/sources，把数据源作为底层基础统一呈现：
列表（元数据 + 健康状态）、单源探活、启停与 TTL 配置、缓存统计与失效。
"""
import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, fail, ok
from app.routers.auth import current_user
from app.services.datasource import get_cache, get_circuit_breaker, get_registry

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/datasource",
    tags=["数据源"],
    dependencies=[Depends(current_user)],
    route_class=ReadableErrors,
)


class DataSourcePatchBody(BaseModel):
    enabled: bool | None = Field(None, description="是否启用该数据源")
    ttl: int | None = Field(None, ge=0, le=604800, description="缓存 TTL（秒），0 表示不缓存，最高 7 天")
    reset_ttl: bool = Field(False, description="是否恢复为数据源默认 TTL")


def _serialize_source(src) -> dict:
    row = src.meta.to_dict()
    row["enabled"] = bool(src.enabled)
    row["effective_ttl"] = src.effective_ttl
    return row


@router.get("/list", summary="数据源列表（含健康状态）")
async def list_datasources(
    category: str | None = Query(None, description="按分类过滤"),
    with_health: bool = Query(True, description="是否附带健康检查结果"),
    db: AsyncSession = Depends(get_db),
):
    reg = get_registry()
    await reg.load_overrides(db)
    sources = reg.all()
    if category:
        sources = [s for s in sources if s.meta.category.value == category]

    health_map = {}
    if with_health:
        health_map = await reg.health_all(db, [s.meta.id for s in sources])

    items = []
    for s in sources:
        row = _serialize_source(s)
        # 只暴露「是否已配置」，绝不回显明文密钥
        row["key_configured"] = (not s.meta.needs_key) or await s.has_key(db)
        row["supports_preview"] = s.supports_preview
        h = health_map.get(s.meta.id)
        row["health"] = h.to_dict() if h else None
        items.append(row)

    return ok({
        "items": items,
        "categories": reg.categories(),
        "total": len(items),
    })


@router.get("/overview", summary="数据源总览（状态分布 + 缓存指标）")
async def datasource_overview(db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    await reg.load_overrides(db)
    return ok(await reg.overview(db))


@router.get("/stats", summary="缓存与上游调用统计")
async def datasource_stats():
    c = get_cache()
    return ok({
        "cache": c.stats_dict(),
        "backoff_keys": c.backoff_keys()[:50],
        "breakers": get_circuit_breaker().snapshot(),
    })


@router.get("/timeline", summary="调用趋势时序（进程内指标，重启即清）")
async def datasource_timeline(
    minutes: int = Query(60, ge=5, le=1440, description="回看时长（分钟）"),
    bucket: int = Query(5, ge=1, le=60, description="分桶粒度（分钟）"),
):
    return ok({
        "points": get_cache().timeline(minutes=minutes, bucket_minutes=bucket),
        "minutes": minutes,
        "bucket": bucket,
    })


@router.get("/{source_id}/health", summary="单个数据源探活")
async def datasource_health(source_id: str, db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    await reg.load_overrides(db)
    src = reg.get(source_id)
    if src is None:
        return fail("数据源不存在", code=404)
    result = await src.health(db)
    return ok({
        "id": source_id,
        "enabled": bool(src.enabled),
        "default_ttl": src.meta.default_ttl,
        "effective_ttl": src.effective_ttl,
        "key_configured": (not src.meta.needs_key) or await src.has_key(db),
        **result.to_dict(),
    })


@router.patch("/{source_id}", summary="调整数据源启停与缓存 TTL")
async def patch_datasource(
    source_id: str,
    body: DataSourcePatchBody,
    db: AsyncSession = Depends(get_db),
):
    reg = get_registry()
    src = reg.get(source_id)
    if src is None:
        return fail("数据源不存在", code=404)
    if body.enabled is None and body.ttl is None and not body.reset_ttl:
        return fail("请至少传入 enabled、ttl 或 reset_ttl", code=400)

    await reg.save_override(
        db,
        source_id,
        enabled=body.enabled,
        ttl=body.ttl,
        reset_ttl=body.reset_ttl,
    )
    invalidated = get_cache().invalidate_prefix(f"{source_id}:")
    health = await src.health(db)
    return ok({
        **_serialize_source(src),
        "key_configured": (not src.meta.needs_key) or await src.has_key(db),
        "supports_preview": src.supports_preview,
        "invalidated": invalidated,
        "health": health.to_dict(),
    }, msg="数据源配置已更新")


@router.post("/{source_id}/refresh", summary="清除该数据源缓存（下次访问重新拉取）")
async def datasource_refresh(source_id: str, db: AsyncSession = Depends(get_db)):
    reg = get_registry()
    await reg.load_overrides(db)
    src = reg.get(source_id)
    if src is None:
        return fail("数据源不存在", code=404)
    # 约定：数据源相关缓存键统一以 "<source_id>:" 前缀命名
    removed = get_cache().invalidate_prefix(f"{source_id}:")
    result = await src.health(db)
    return ok(
        {"id": source_id, "invalidated": removed, **result.to_dict()},
        msg=f"已清除 {removed} 个缓存键",
    )


@router.get("/{source_id}/preview", summary="实时取数预览（仅支持的数据源）")
async def datasource_preview(
    source_id: str,
    symbols: str | None = Query(None, description="逗号分隔的标的代码，如 sh000001,sz399001"),
    db: AsyncSession = Depends(get_db),
):
    reg = get_registry()
    await reg.load_overrides(db)
    src = reg.get(source_id)
    if src is None:
        return fail("数据源不存在", code=404)
    if not src.enabled:
        return fail(f"{src.meta.name} 已停用，请先启用后再预览", code=400)
    if not src.supports_preview:
        return fail(f"{src.meta.name} 不支持实时取数预览", code=400)
    try:
        data = await src.fetch(db, symbols=symbols)
    except Exception as e:
        logger.warning("数据源 %s 预览取数失败: %s", source_id, e)
        return fail(f"取数失败：{str(e)[:180]}", code=500)
    return ok({"id": source_id, "data": data})


@router.post("/cache/sweep", summary="清理过期缓存条目")
async def datasource_cache_sweep():
    removed = get_cache().sweep()
    return ok({"removed": removed}, msg=f"已清理 {removed} 个过期条目")
