"""新闻联播适配器 — 包装 cctv_news_service，不改动其内部逻辑。

取数源优先级由 settings.CCTV_NEWS_SOURCE_PRIORITY 控制（当前 akshare 优先，
因为 Tushare 的 cctv_news 接口需要额外积分权限）。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.news import CctvNewsItem
from app.services.datasource.adapters._common import freshness
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult,
)


class CctvNewsSource(DataSource):
    meta = DataSourceMeta(
        id="cctv_news",
        name="新闻联播",
        provider="AkShare / Tushare",
        category=Category.NEWS,
        description="每日新闻联播按条拆分入库，并做政策/受益板块 AI 分析",
        needs_key=False,
        default_ttl=6 * 3600,
        endpoints=["akshare.news_cctv", "tushare.cctv_news"],
        doc_url="https://akshare.akfamily.xyz/data/news/news.html",
        consumers=["新闻数据 → 新闻联播", "政策解读分析"],
    )

    async def _check(self, db: AsyncSession) -> HealthResult:
        latest = (await db.execute(select(func.max(CctvNewsItem.news_date)))).scalar()
        total = (await db.execute(select(func.count()).select_from(CctvNewsItem))).scalar() or 0
        # 各来源条数分布，便于判断当前实际生效的取数源
        rows = (await db.execute(
            select(CctvNewsItem.source, func.count()).group_by(CctvNewsItem.source)
        )).all()

        extra = {
            "item_count": total,
            "source_priority": getattr(settings, "CCTV_NEWS_SOURCE_PRIORITY", ""),
            "by_source": {src: cnt for src, cnt in rows},
        }
        # 联播每日播出：2 天未更新偏旧，7 天判定停更
        return freshness(latest, warn_days=2, fail_days=7, label="最新联播", extra=extra)
