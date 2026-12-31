"""存储后端工厂

优先从 system_config 表（group="storage"）读取存储后端和密钥/Bucket 配置，
未在 DB 配置的字段回退到 .env settings。保存配置后调用 get_storage.cache_clear()。

    local       → LocalStorage（默认）
    aliyun_oss  → AliyunOSSStorage
    qiniu       → QiniuStorage
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from .base import StorageBackend


def _build_storage(db_map: dict[str, str] | None = None) -> StorageBackend:
    from app.core.config import settings
    from app.core.security import decrypt_field_or_plain

    cfg = db_map or {}

    def val(key: str) -> str:
        db_v = cfg.get(key)
        if db_v is not None and db_v != "":
            return db_v
        return str(getattr(settings, key, "") or "")

    backend = (val("STORAGE_BACKEND") or "local").strip().lower()

    if backend == "aliyun_oss":
        from .aliyun_oss import AliyunOSSStorage

        return AliyunOSSStorage(
            access_key_id=val("ALIYUN_OSS_ACCESS_KEY_ID"),
            access_key_secret=decrypt_field_or_plain(val("ALIYUN_OSS_ACCESS_KEY_SECRET")),
            bucket_name=val("ALIYUN_OSS_BUCKET_NAME"),
            endpoint=val("ALIYUN_OSS_ENDPOINT") or "oss-cn-hangzhou.aliyuncs.com",
            cdn_url=val("ALIYUN_OSS_CDN_URL"),
            prefix=val("ALIYUN_OSS_PREFIX") or "uploads",
        )

    if backend == "qiniu":
        from .qiniu import QiniuStorage

        return QiniuStorage(
            access_key=val("QINIU_ACCESS_KEY"),
            secret_key=decrypt_field_or_plain(val("QINIU_SECRET_KEY")),
            bucket_name=val("QINIU_BUCKET_NAME"),
            domain=val("QINIU_DOMAIN"),
            prefix=val("QINIU_PREFIX") or "uploads",
        )

    from .local import LocalStorage

    return LocalStorage()


async def _load_storage_map(db: Any | None = None) -> dict[str, str]:
    from sqlalchemy import select
    from app.models.config import SystemConfig

    if db is not None:
        rows = (await db.execute(select(SystemConfig).where(SystemConfig.group == "storage"))).scalars().all()
        return {r.key: (r.value or "") for r in rows}

    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(select(SystemConfig).where(SystemConfig.group == "storage"))).scalars().all()
        return {r.key: (r.value or "") for r in rows}


async def get_storage_async(db: Any | None = None) -> StorageBackend:
    """异步上下文（FastAPI 路由等）专用：直接从 DB 读取配置并构造存储实例。"""
    try:
        cfg_map = await _load_storage_map(db)
    except Exception:
        cfg_map = {}
    return _build_storage(cfg_map)


@lru_cache(maxsize=1)
def get_storage() -> StorageBackend:
    """同步脚本/非异步上下文兼容入口；异步接口请优先调用 get_storage_async(db)。"""
    cfg_map: dict[str, str] = {}
    try:
        import asyncio

        try:
            loop = asyncio.get_event_loop()
            if not loop.is_running():
                cfg_map = loop.run_until_complete(_load_storage_map(None))
        except RuntimeError:
            pass
    except Exception:
        cfg_map = {}
    return _build_storage(cfg_map)
