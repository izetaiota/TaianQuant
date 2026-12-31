"""数据源抽象层 — 元数据协议与基类。

设计目标：
1. 每个数据源以统一元数据自描述，前端「数据中心 → 数据源」页直接渲染；
2. 健康检查区分「未配置密钥 / 正常 / 降级 / 失败」，并暴露**上游数据时间**
   （而非仅拉取时间），以便发现类似 twitterapi.io 索引滞后这类问题；
3. 适配器只做包装，不改动既有 service 内部逻辑。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


class Category(str, Enum):
    """数据源分类（对应前端分组 Tab）"""

    BASIC = "basic"       # 基础数据：股票列表、交易日历
    QUOTE = "quote"       # 行情：日线、指数、实时
    FINANCE = "finance"   # 财务：三表、指标
    FLOW = "flow"         # 资金流：北向、机构持仓
    MACRO = "macro"       # 宏观：利率、商品
    NEWS = "news"         # 资讯：联播、X、抖音
    AI = "ai"             # 大模型：分析/多模态
    INFRA = "infra"       # 基础设施：任务队列、缓存（数据流转的前置依赖）

    @property
    def label(self) -> str:
        return {
            "basic": "基础数据",
            "quote": "行情数据",
            "finance": "财务数据",
            "flow": "资金流向",
            "macro": "宏观数据",
            "news": "资讯数据",
            "ai": "大模型",
            "infra": "基础设施",
        }[self.value]


class HealthStatus(str, Enum):
    OK = "ok"              # 正常
    DEGRADED = "degraded"  # 降级：数据偏旧 / 处于退避窗口
    FAILED = "failed"      # 探活失败
    NO_KEY = "no_key"      # 未配置密钥
    DISABLED = "disabled"  # 已停用
    UNKNOWN = "unknown"    # 未探活

    @property
    def label(self) -> str:
        return {
            "ok": "正常",
            "degraded": "降级",
            "failed": "失败",
            "no_key": "未配置",
            "disabled": "已停用",
            "unknown": "未知",
        }[self.value]


@dataclass
class HealthResult:
    """单次健康检查结果"""

    status: HealthStatus = HealthStatus.UNKNOWN
    latency_ms: int | None = None
    message: str = ""
    # 上游数据自身的时间（如最新推文时间、最新交易日），用于暴露上游滞后
    upstream_time: str | None = None
    # 附加指标，前端按需展示（如 记录数、最后同步时间）
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "status_label": self.status.label,
            "latency_ms": self.latency_ms,
            "message": self.message,
            "upstream_time": self.upstream_time,
            "extra": self.extra,
        }


@dataclass
class DataSourceMeta:
    """数据源静态元数据"""

    id: str
    name: str
    provider: str
    category: Category
    description: str = ""
    # 是否需要密钥；配合 has_key() 得出 key_configured
    needs_key: bool = False
    # 建议缓存 TTL（秒），0 表示不缓存
    default_ttl: int = 300
    # 上游端点（仅用于展示，便于排查）
    endpoints: list[str] = field(default_factory=list)
    doc_url: str | None = None
    # 消费该数据源的业务模块，便于评估故障影响面
    consumers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "category": self.category.value,
            "category_label": self.category.label,
            "description": self.description,
            "needs_key": self.needs_key,
            "default_ttl": self.default_ttl,
            "endpoints": list(self.endpoints),
            "doc_url": self.doc_url,
            "consumers": list(self.consumers),
        }


class DataSource:
    """数据源适配器基类。

    子类至少要提供 `meta`；按需覆写 `has_key()` 与 `_check()`。
    若为「实时取数型」数据源（不落库，现拉现用），可设 `supports_preview=True`
    并实现 `fetch()`，即可在数据源页直接预览上游原始数据。
    """

    meta: DataSourceMeta

    # 是否支持在页面上直接预览取数结果
    supports_preview: bool = False
    # 运行时可配置状态（由 DataSourceRegistry 从 SystemConfig 加载并覆盖）
    enabled: bool = True
    ttl_override: int | None = None

    @property
    def effective_ttl(self) -> int:
        return self.meta.default_ttl if self.ttl_override is None else self.ttl_override

    # ------------------------------------------------------------------ #
    # 密钥
    # ------------------------------------------------------------------ #

    async def has_key(self, db: AsyncSession) -> bool:
        """密钥是否已配置。不需要密钥的数据源恒为 True。

        注意：只返回布尔值，**绝不回显明文密钥**。
        """
        return True

    # ------------------------------------------------------------------ #
    # 健康检查
    # ------------------------------------------------------------------ #

    async def health(self, db: AsyncSession) -> HealthResult:
        """统一健康检查入口：先判停用与密钥，再计时执行 `_check()`。"""
        if not self.enabled:
            return HealthResult(
                status=HealthStatus.DISABLED,
                message="数据源已手动停用，暂停上游探测与缓存取数",
            )
        if self.meta.needs_key and not await self.has_key(db):
            return HealthResult(
                status=HealthStatus.NO_KEY,
                message="未配置密钥，请在「配置中心」填写",
            )
        started = time.perf_counter()
        try:
            result = await self._check(db)
        except Exception as e:  # 探活失败不应影响其它数据源
            return HealthResult(
                status=HealthStatus.FAILED,
                latency_ms=int((time.perf_counter() - started) * 1000),
                message=str(e)[:200],
            )
        if result.latency_ms is None:
            result.latency_ms = int((time.perf_counter() - started) * 1000)
        return result

    async def _check(self, db: AsyncSession) -> HealthResult:
        """子类实现具体探活逻辑。默认视为未知。"""
        return HealthResult(status=HealthStatus.UNKNOWN, message="该数据源未实现探活")

    # ------------------------------------------------------------------ #
    # 实时取数（可选）
    # ------------------------------------------------------------------ #

    async def fetch(self, db: AsyncSession, **params: Any) -> Any:
        """实时拉取上游数据（建议经缓存层）。仅 supports_preview 的源需实现。"""
        raise NotImplementedError(f"{self.meta.id} 不支持实时取数")
