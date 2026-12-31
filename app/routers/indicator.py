from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.schemas.market import CleanSummaryOut, PageResult, StockIndicatorOut
from app.services.cache_service import CacheService, get_redis
from app.services.cleaner_service import DataCleaner
from app.services.indicator_service import IndicatorService
from app.services.tool_contract import invalidate_readonly_tool_cache
from app.routers.auth import current_user
from app.services.tushare_service import TushareService

router = APIRouter(prefix="/indicator", tags=["技术指标"], dependencies=[Depends(current_user)])

_indicator_svc = IndicatorService()
_tushare_svc = TushareService()
_cleaner = DataCleaner()


@router.post("/compute/{ts_code}", summary="计算并存储单股技术指标")
async def compute_indicators(
    ts_code: str,
    limit: int = Query(500, ge=60, le=2000, description="读取最近 N 条日线"),
    db: AsyncSession = Depends(get_db),
):
    count = await _indicator_svc.compute_and_save(db, ts_code.upper(), limit=limit)
    if count == 0:
        raise HTTPException(status_code=404, detail=f"{ts_code} 无日线数据，请先同步")

    redis = await get_redis()
    cache = CacheService(redis)
    await cache.invalidate_indicators(ts_code.upper())
    invalidate_readonly_tool_cache()

    return ok({"ts_code": ts_code.upper(), "computed": count})


@router.get("/{ts_code}", summary="查询技术指标")
async def get_indicators(
    ts_code: str,
    limit: int = Query(60, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    redis = await get_redis()
    cache = CacheService(redis)
    cache_key = f"api:indicator:{ts_code.upper()}:{limit}"

    cached = await cache.get_json(cache_key)
    if cached:
        return ok(cached)

    rows = await _indicator_svc.get_latest(db, ts_code.upper(), limit=limit)
    items = [StockIndicatorOut.model_validate(r).model_dump(mode='json') for r in rows]
    result = {"total": len(items), "page": 1, "page_size": limit, "items": items}

    await cache.set_json(cache_key, result, ttl=300)
    return ok(result)


@router.get("/clean/{ts_code}", summary="数据质量检查")
async def clean_check(
    ts_code: str,
    limit: int = Query(500, ge=60, le=2000),
    db: AsyncSession = Depends(get_db),
):
    df = await _indicator_svc.load_daily(db, ts_code.upper(), limit=limit)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"{ts_code} 无日线数据")

    cleaned = _cleaner.clean_daily(df)
    summary = _cleaner.summary(cleaned)
    return ok(CleanSummaryOut(ts_code=ts_code.upper(), **summary).model_dump())
