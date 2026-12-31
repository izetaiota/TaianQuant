"""数据源底层基础层。

对外主要入口：
- `get_registry()` —— 数据源注册表（列表 / 检索 / 健康检查 / 总览）
- `get_cache()`    —— 进程内 TTL 缓存（in-flight 合并 + 失败退避）
"""
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)
from app.services.datasource.cache import (
    TTLCache, UpstreamDegraded, get_cache,
)
from app.services.datasource.fetcher import (
    CircuitOpenError,
    ScopedCircuitBreaker,
    SourceDisabledError,
    close_shared_client,
    fetch_bytes,
    fetch_json,
    fetch_json_with_meta,
    fetch_text,
    get_circuit_breaker,
    get_shared_client,
)
from app.services.datasource.registry import DataSourceRegistry, get_registry

__all__ = [
    "Category",
    "DataSource",
    "DataSourceMeta",
    "HealthResult",
    "HealthStatus",
    "TTLCache",
    "UpstreamDegraded",
    "CircuitOpenError",
    "ScopedCircuitBreaker",
    "SourceDisabledError",
    "get_cache",
    "get_circuit_breaker",
    "DataSourceRegistry",
    "get_registry",
    "fetch_bytes",
    "fetch_text",
    "fetch_json",
    "fetch_json_with_meta",
    "get_shared_client",
    "close_shared_client",
]
