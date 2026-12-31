from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.market import SyncLog
from app.schemas.market import SyncLogOut
from app.tasks.sync_tasks import (
    task_compute_indicators,
    task_compute_indicators_batch,
    task_sync_daily_all,
    task_sync_daily_all_range,
    task_sync_daily_basic,
    task_sync_daily_basic_range,
    task_sync_daily_single,
    task_sync_index_daily,
    task_sync_stock_basic,
)

from app.routers.auth import superuser_required

router = APIRouter(prefix="/tasks", tags=["任务管理"], dependencies=[Depends(superuser_required)])


@router.post("/sync/stock-basic", summary="手动触发：同步股票基本信息")
async def trigger_sync_stock_basic():
    result = task_sync_stock_basic.apply_async()
    return {"task_id": result.id, "status": "queued"}


@router.post("/sync/daily/all", summary="手动触发：同步全市场日线（指定交易日）")
async def trigger_sync_daily_all(
    trade_date: str | None = Query(None, description="交易日期 YYYYMMDD，不填则取今日"),
):
    result = task_sync_daily_all.apply_async(kwargs={"trade_date": trade_date})
    return {"task_id": result.id, "status": "queued", "trade_date": trade_date}


@router.post("/sync/daily/single", summary="手动触发：同步单只股票历史日线")
async def trigger_sync_daily_single(
    ts_code: str = Query(..., description="股票代码，如 600519.SH"),
    start_date: str | None = Query(None, description="开始日期 YYYYMMDD"),
    end_date: str | None = Query(None, description="结束日期 YYYYMMDD"),
):
    result = task_sync_daily_single.apply_async(
        kwargs={"ts_code": ts_code, "start_date": start_date, "end_date": end_date}
    )
    return {"task_id": result.id, "status": "queued", "ts_code": ts_code}


@router.post("/sync/daily/range", summary="手动触发：回补 stock_daily 区间")
async def trigger_sync_daily_all_range(
    start_date: str = Query(..., description="开始日期 YYYYMMDD"),
    end_date: str = Query(..., description="结束日期 YYYYMMDD"),
):
    result = task_sync_daily_all_range.apply_async(
        kwargs={"start_date": start_date, "end_date": end_date}
    )
    return {"task_id": result.id, "status": "queued", "range": f"{start_date}-{end_date}"}


@router.post("/sync/daily-basic", summary="手动触发：同步全市场每日指标（PE/PB/市值，单日）")
async def trigger_sync_daily_basic(
    trade_date: str | None = Query(None, description="交易日期 YYYYMMDD，不填则取今日"),
):
    result = task_sync_daily_basic.apply_async(kwargs={"trade_date": trade_date})
    return {"task_id": result.id, "status": "queued", "trade_date": trade_date}


@router.post("/sync/daily-basic/range", summary="手动触发：回补 stock_daily_basic 区间")
async def trigger_sync_daily_basic_range(
    start_date: str = Query(..., description="开始日期 YYYYMMDD"),
    end_date: str = Query(..., description="结束日期 YYYYMMDD"),
):
    result = task_sync_daily_basic_range.apply_async(
        kwargs={"start_date": start_date, "end_date": end_date}
    )
    return {"task_id": result.id, "status": "queued", "range": f"{start_date}-{end_date}"}


@router.post("/sync/index-daily", summary="手动触发：同步指数日线")
async def trigger_sync_index_daily(
    trade_date: str | None = Query(None, description="交易日期 YYYYMMDD，不填则取近10日"),
):
    result = task_sync_index_daily.apply_async(kwargs={"trade_date": trade_date})
    return {"task_id": result.id, "status": "queued", "trade_date": trade_date}


@router.post("/indicators/single", summary="手动触发：计算单只股票技术指标")
async def trigger_compute_indicators(
    ts_code: str = Query(..., description="股票代码，如 600519.SH"),
    limit: int = Query(500, ge=60, le=2000, description="读取最近 N 条日线"),
):
    result = task_compute_indicators.apply_async(
        kwargs={"ts_code": ts_code.upper(), "limit": limit}
    )
    return {"task_id": result.id, "status": "queued", "ts_code": ts_code.upper()}


@router.post("/indicators/batch", summary="手动触发：批量计算全市场技术指标")
async def trigger_compute_indicators_batch(
    limit: int = Query(500, ge=60, le=2000),
):
    result = task_compute_indicators_batch.apply_async(kwargs={"limit": limit})
    return {"task_id": result.id, "status": "queued"}


@router.get("/logs", response_model=list[SyncLogOut], summary="查看数据同步日志")
async def get_sync_logs(
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(SyncLog).order_by(SyncLog.started_at.desc()).limit(limit)
    result = await db.execute(stmt)
    return [SyncLogOut.model_validate(r) for r in result.scalars().all()]
