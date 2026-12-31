"""twitterapi.io 适配器 — 包装 x_service，不改动其内部逻辑。

刻意**不做上游 API 探活**：twitterapi.io 按请求计费，探活会消耗配额。
改用落库数据判定，并把两个时间分开暴露：
- upstream_time = 最新推文的**发布时间**（上游数据时间）
- extra.last_scan_at = 我们最后一次**拉取时间**

两者差距过大即为「拉取正常但上游索引滞后」——正是 @Valen9223 卡在 7/11 的现象。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.news import XPost, XWatchUser
from app.services.datasource.adapters._common import fmt, freshness
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)


class TwitterApiSource(DataSource):
    meta = DataSourceMeta(
        id="twitterapi_io",
        name="twitterapi.io（X 推文）",
        provider="api.twitterapi.io",
        category=Category.NEWS,
        description="X（推特）博主推文抓取，主源 last_tweets + 兜底 advanced_search 并集去重",
        needs_key=True,
        default_ttl=1800,
        endpoints=[
            "/twitter/user/last_tweets",
            "/twitter/tweet/advanced_search",
            "/twitter/user/info",
        ],
        doc_url="https://docs.twitterapi.io/api-reference/endpoint/get_user_last_tweets",
        consumers=["新闻数据 → X 推文", "美股→A股映射分析"],
    )

    async def has_key(self, db: AsyncSession) -> bool:
        from app.services.x_service import load_x_settings

        cfg = await load_x_settings(db)
        return bool(cfg.get("api_key"))

    async def _check(self, db: AsyncSession) -> HealthResult:
        latest_tweet = (await db.execute(select(func.max(XPost.tweet_time)))).scalar()
        last_scan = (await db.execute(select(func.max(XWatchUser.last_scan_at)))).scalar()
        post_count = (await db.execute(select(func.count()).select_from(XPost))).scalar() or 0
        active_users = (await db.execute(
            select(func.count()).select_from(XWatchUser).where(XWatchUser.is_active == True)  # noqa: E712
        )).scalar() or 0

        extra = {
            "last_scan_at": fmt(last_scan),
            "post_count": post_count,
            "active_watch_users": active_users,
        }

        if active_users == 0:
            return HealthResult(
                status=HealthStatus.DEGRADED,
                message="尚未启用任何关注博主",
                upstream_time=fmt(latest_tweet),
                extra=extra,
            )

        # 推文为高频内容：3 天未更新即视为偏旧，7 天判定上游停更
        result = freshness(
            latest_tweet, warn_days=3, fail_days=7, label="最新推文", extra=extra
        )

        # 若「最近扫描过」但「推文很旧」，明确指出是上游索引滞后而非我们没拉
        if result.status != HealthStatus.OK and last_scan is not None:
            from datetime import datetime

            scan_age_h = (datetime.now() - last_scan).total_seconds() / 3600
            if scan_age_h < 24:
                result.message += f"；但 {scan_age_h:.1f} 小时前刚扫描过，判定为**上游索引滞后**"
        return result
