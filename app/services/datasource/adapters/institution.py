"""机构与北向资金适配器 — 包装 institution_service，不改动其内部逻辑。

该数据源为**混合上游**：
- 北向资金持股（日频）走 AkShare（东方财富）
- 机构持股汇总（季频）走 Tushare top10_floatholders
健康判定以日频的北向数据为主信号，季频数据作为 extra 展示。
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.institution import InstitutionHolding, NorthboundHold
from app.services.datasource.adapters._common import fmt, freshness
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult,
)


class InstitutionSource(DataSource):
    meta = DataSourceMeta(
        id="institution",
        name="机构 / 北向资金",
        provider="AkShare（东财） + Tushare",
        category=Category.FLOW,
        description="北向资金持股（日频）与机构持股汇总（季频，前十大流通股东）",
        needs_key=False,
        default_ttl=6 * 3600,
        endpoints=[
            "akshare.stock_hsgt_hold_stock_em",
            "tushare.hk_hold（替补）",
            "tushare.top10_floatholders",
        ],
        consumers=["资金流向面板", "机构持仓分析"],
    )

    async def _check(self, db: AsyncSession) -> HealthResult:
        latest_nb = (await db.execute(select(func.max(NorthboundHold.trade_date)))).scalar()
        latest_period = (await db.execute(select(func.max(InstitutionHolding.period)))).scalar()
        nb_count = (await db.execute(select(func.count()).select_from(NorthboundHold))).scalar() or 0
        inst_count = (await db.execute(select(func.count()).select_from(InstitutionHolding))).scalar() or 0

        extra = {
            "institution_rows": inst_count,
            "latest_holding_period": fmt(latest_period),
            "northbound_rows": nb_count,
            "northbound_latest_date": fmt(latest_nb),
        }
        # 机构前十大流通股东为季频数据（法定披露间隔约 90~120 天），作为主健康信号；
        # 北向每日持股明细已停止披露，仅作历史存量参考（实时替代见 hsgt_flow）。
        result = freshness(
            latest_period, warn_days=140, fail_days=240, label="机构季报持仓", extra=extra
        )
        if nb_count == 0:
            result.message += "（北向每日持股明细已停披，北向资金请看「沪深港通资金流向」）"
        return result
