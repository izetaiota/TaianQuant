"""沪深港通资金流向适配器（Tushare）—— 东财资金流的替补。

背景（2026-08-16 实测）：
- 东财系端点（push2 / push2his）在本机不可达，`institution` 的北向持股因此长期失败；
- 更关键的是 **A股北向「每日持股明细」已不再披露**：Tushare `hk_hold` 传
  exchange=SH/SZ 在任意日期均返回 0 行（只有港股通 HK 数据），东财同样拿不到。
  所以「北向持股明细」不是换个源就能修的问题。

因此改用 Tushare 仍在正常披露的两个沪深港通口径作为替补：
- `moneyflow_hsgt`：沪股通/深股通/港股通资金与北向合计（每日 1 行）
- `hsgt_top10`：沪深股通十大成交股（每日 20 行，含净买入额）

复用既有 TUSHARE_TOKEN，不引入新密钥；取数经缓存层（日频数据，TTL 1 小时）。
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.datasource.adapters._common import freshness
from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)
from app.services.datasource.cache import get_cache

# 日频数据，1 小时缓存足够；配合 in-flight 合并可挡住页面并发
_TTL = 3600
# 回看窗口：覆盖长假，保证总能取到最近一个交易日
_LOOKBACK_DAYS = 15


def _to_float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _pro():
    import tushare as ts

    if not settings.TUSHARE_TOKEN:
        raise RuntimeError("未配置 TUSHARE_TOKEN")
    ts.set_token(settings.TUSHARE_TOKEN)
    return ts.pro_api()


def _fetch_sync() -> dict:
    """同步拉取（在线程中执行，避免阻塞事件循环）"""
    pro = _pro()
    end = datetime.now()
    start = end - timedelta(days=_LOOKBACK_DAYS)
    s, e = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")

    df = pro.moneyflow_hsgt(start_date=s, end_date=e)
    if df is None or df.empty:
        raise RuntimeError(f"moneyflow_hsgt 在 {s}~{e} 无数据")

    df = df.sort_values("trade_date")
    latest = df.iloc[-1]
    trade_date = str(latest["trade_date"])

    # 单位：百万元（Tushare 原始口径，不做换算以免口径失真）
    flows = [
        {
            "trade_date": str(r["trade_date"]),
            "hgt": _to_float(r.get("hgt")),
            "sgt": _to_float(r.get("sgt")),
            "north_money": _to_float(r.get("north_money")),
            "south_money": _to_float(r.get("south_money")),
        }
        for _, r in df.iterrows()
    ]

    # 十大成交股（失败不影响主指标）
    top10: list[dict] = []
    try:
        t = pro.hsgt_top10(trade_date=trade_date)
        if t is not None and not t.empty:
            t = t.sort_values("rank")
            top10 = [
                {
                    "ts_code": r.get("ts_code"),
                    "name": r.get("name"),
                    "rank": int(r["rank"]) if r.get("rank") is not None else None,
                    "close": _to_float(r.get("close")),
                    "change": _to_float(r.get("change")),
                    "amount": _to_float(r.get("amount")),
                    "net_amount": _to_float(r.get("net_amount")),
                }
                for _, r in t.iterrows()
            ]
    except Exception:
        top10 = []

    return {
        "trade_date": trade_date,
        "latest": flows[-1],
        "series": flows,
        "top10": top10,
        "unit": "百万元",
    }


class HsgtFlowSource(DataSource):
    supports_preview = True

    meta = DataSourceMeta(
        id="hsgt_flow",
        name="沪深港通资金流向",
        provider="Tushare Pro",
        category=Category.FLOW,
        description="北向/南向资金与沪深股通十大成交股；东财不可达时的替补口径，复用 TUSHARE_TOKEN",
        needs_key=True,
        default_ttl=_TTL,
        endpoints=["moneyflow_hsgt", "hsgt_top10"],
        doc_url="https://tushare.pro/document/2?doc_id=47",
        consumers=["资金流向看板", "数据源页预览"],
    )

    async def has_key(self, db: AsyncSession) -> bool:
        return bool(settings.TUSHARE_TOKEN)

    async def fetch(self, db: AsyncSession, **params) -> dict:
        ttl = self.effective_ttl
        if ttl <= 0:
            return await asyncio.to_thread(_fetch_sync)
        return await get_cache().cached(
            f"{self.meta.id}:hsgt", ttl, lambda: asyncio.to_thread(_fetch_sync)
        )

    async def _check(self, db: AsyncSession) -> HealthResult:
        """健康信号以**落库数据**新鲜度为准（探活不消耗 Tushare 配额）。

        库为空时才回落到实时取数，用于区分「同步任务没跑」与「上游本身没数据」。
        """
        from sqlalchemy import func, select

        from app.models.institution import HsgtMoneyFlow, HsgtTop10

        latest_db = (await db.execute(select(func.max(HsgtMoneyFlow.trade_date)))).scalar()
        flow_rows = (await db.execute(select(func.count()).select_from(HsgtMoneyFlow))).scalar() or 0
        top_rows = (await db.execute(select(func.count()).select_from(HsgtTop10))).scalar() or 0

        if latest_db is not None:
            row = (await db.execute(
                select(HsgtMoneyFlow).where(HsgtMoneyFlow.trade_date == latest_db)
            )).scalar_one_or_none()
            extra = {
                "flow_rows": flow_rows,
                "top10_rows": top_rows,
                "north_money": float(row.north_money) if row and row.north_money is not None else None,
                "south_money": float(row.south_money) if row and row.south_money is not None else None,
                "unit": "百万元",
            }
            # 日频数据：>4 天算偏旧（覆盖周末），>10 天视为停更
            return freshness(
                latest_db, warn_days=4, fail_days=10,
                label="沪深港通资金流向", extra=extra,
            )

        # 库为空：确认上游是否可用，给出可操作的提示
        try:
            data = await asyncio.wait_for(self.fetch(db), timeout=25)
        except asyncio.TimeoutError:
            return HealthResult(status=HealthStatus.FAILED, message="库内无数据，且 Tushare 取数超时")
        except Exception as e:
            return HealthResult(
                status=HealthStatus.FAILED,
                message=f"库内无数据，且上游取数失败：{str(e)[:120]}",
            )

        return HealthResult(
            status=HealthStatus.DEGRADED,
            message=(
                f"上游可用（最新 {data['trade_date']}），但尚未落库；"
                f"请执行 task_sync_hsgt_flow 或点击「同步」"
            ),
            upstream_time=data["trade_date"],
            extra={"flow_rows": 0, "top10_rows": 0, "upstream_ok": True},
        )
