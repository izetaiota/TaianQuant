"""大模型适配器 — 包装 llm_config，不改动其内部逻辑。

刻意**不做真实调用探活**：调一次模型即产生 token 费用。
health 仅校验配置完整性（api_key / base_url / model 是否齐备），
并把当前生效的 provider 与模型名暴露出来，便于确认是否为多模态模型
（X 推文的图片分析要求所选模型支持视觉）。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)


class LlmSource(DataSource):
    meta = DataSourceMeta(
        id="llm",
        name="大模型（分析引擎）",
        provider="可配置：豆包 / OpenAI 兼容",
        category=Category.AI,
        description="驱动新闻/推文/个股的 AI 分析；支持多模态（图片）输入",
        needs_key=True,
        default_ttl=0,
        endpoints=["/chat/completions"],
        consumers=["新闻联播分析", "X 推文分析", "AI 股票分析"],
    )

    async def has_key(self, db: AsyncSession) -> bool:
        from app.services.llm_config import load_llm_config

        cfg = await load_llm_config(db)
        return bool(cfg.available)

    async def _check(self, db: AsyncSession) -> HealthResult:
        from app.services.llm_config import load_llm_config

        cfg = await load_llm_config(db)
        extra = {
            "provider": getattr(cfg, "provider", ""),
            "model": getattr(cfg, "model", ""),
            "base_url": getattr(cfg, "base_url", "") or "（默认）",
            "temperature": getattr(cfg, "temperature", None),
            "max_tokens": getattr(cfg, "max_tokens", None),
        }
        if not cfg.available:
            return HealthResult(
                status=HealthStatus.NO_KEY,
                message="大模型未配置完整（缺 API Key 或模型名）",
                extra=extra,
            )
        return HealthResult(
            status=HealthStatus.OK,
            message=f"配置就绪：{extra['provider']} / {extra['model']}（未实际调用，避免产生费用）",
            extra=extra,
        )
