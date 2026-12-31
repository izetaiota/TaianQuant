"""抖音适配器 — 包装 douyin_service，不改动其内部逻辑。

抖音以手动提交/插件提交为主，采集节奏不固定，因此新鲜度阈值放宽。
Cookie 失效是最常见故障，故 needs_key 指向 DOUYIN_COOKIE。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.news import DouyinVideo
from app.services.datasource.adapters._common import freshness
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult,
)


class DouyinSource(DataSource):
    meta = DataSourceMeta(
        id="douyin",
        name="抖音视频",
        provider="douyin.com",
        category=Category.NEWS,
        description="抖音视频采集 + ASR 转写 + AI 分析（依赖 Cookie，失效需更新）",
        needs_key=True,
        default_ttl=3600,
        endpoints=["抖音分享链接解析", "视频详情接口"],
        consumers=["新闻数据 → 抖音视频"],
    )

    async def has_key(self, db: AsyncSession) -> bool:
        return bool(getattr(settings, "DOUYIN_COOKIE", ""))

    async def _check(self, db: AsyncSession) -> HealthResult:
        latest = (await db.execute(select(func.max(DouyinVideo.created_at)))).scalar()
        total = (await db.execute(select(func.count()).select_from(DouyinVideo))).scalar() or 0
        failed = (await db.execute(
            select(func.count()).select_from(DouyinVideo).where(DouyinVideo.status == "failed")
        )).scalar() or 0

        extra = {"video_count": total, "failed_count": failed}
        # 采集节奏不固定（多为手动提交），阈值放宽
        result = freshness(latest, warn_days=14, fail_days=60, label="最近采集", extra=extra)
        if total and failed / total > 0.3:
            result.message += f"；失败率偏高（{failed}/{total}），Cookie 可能已失效"
        return result
