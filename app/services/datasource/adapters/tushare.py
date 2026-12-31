"""Tushare Pro 适配器 — 包装 tushare_service，不改动其内部逻辑。

健康检查采用「真实上游探活 + 落库新鲜度」双信号：
- 上游探活用 trade_cal（免费接口，开销极低），可验证 token 是否有效/过期
- 落库新鲜度报告最新交易日与股票数量，作为 extra 指标
"""
from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.market import StockBasic, StockDaily
from app.services.datasource.adapters._common import fmt
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)


class TushareSource(DataSource):
    meta = DataSourceMeta(
        id="tushare",
        name="Tushare Pro",
        provider="tushare.pro",
        category=Category.BASIC,
        description="主数据源：股票基础信息、日线行情、每日指标、财务三表、指数日线",
        needs_key=True,
        default_ttl=3600,
        endpoints=[
            "stock_basic", "daily", "daily_basic",
            "income", "balancesheet", "index_daily", "trade_cal",
        ],
        doc_url="https://tushare.pro/document/2",
        consumers=["基础数据", "技术数据", "财务数据", "回测", "AI分析"],
    )

    async def has_key(self, db: AsyncSession) -> bool:
        return bool(getattr(settings, "TUSHARE_TOKEN", ""))

    async def _check(self, db: AsyncSession) -> HealthResult:
        # 1) 落库新鲜度（廉价，先取）
        latest_trade = (await db.execute(select(func.max(StockDaily.trade_date)))).scalar()
        stock_count = (await db.execute(select(func.count()).select_from(StockBasic))).scalar() or 0
        extra = {
            "latest_trade_date": fmt(latest_trade),
            "stock_count": stock_count,
        }

        # 2) 真实上游探活：trade_cal 免费且轻量，能验证 token 有效性
        today = datetime.now().strftime("%Y%m%d")

        def _probe():
            from app.services.tushare_service import TushareService
            svc = TushareService()
            return svc.pro.trade_cal(
                exchange="SSE", start_date=today, end_date=today, fields="cal_date,is_open"
            )

        try:
            df = await asyncio.wait_for(asyncio.to_thread(_probe), timeout=12)
        except asyncio.TimeoutError:
            return HealthResult(
                status=HealthStatus.DEGRADED,
                message="上游探活超时（>12s），Tushare 可能拥塞",
                upstream_time=fmt(latest_trade),
                extra=extra,
            )
        except Exception as e:
            msg = str(e)[:180]
            # token 无效/权限不足属于配置问题，单独提示
            status = HealthStatus.FAILED
            return HealthResult(
                status=status,
                message=f"上游探活失败：{msg}",
                upstream_time=fmt(latest_trade),
                extra=extra,
            )

        if df is None or df.empty:
            return HealthResult(
                status=HealthStatus.DEGRADED,
                message="上游可达，但 trade_cal 返回为空",
                upstream_time=fmt(latest_trade),
                extra=extra,
            )

        extra["is_open_today"] = str(df.iloc[0].get("is_open", ""))
        return HealthResult(
            status=HealthStatus.OK,
            message=f"上游可达，token 有效；本地 {stock_count} 只股票",
            upstream_time=fmt(latest_trade),
            extra=extra,
        )
