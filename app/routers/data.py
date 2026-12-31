from datetime import date, datetime
from typing import Any

from celery.result import AsyncResult
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.core.utils import fmt_dt
from app.models.market import SyncLog
from app.routers.auth import current_user, require_perm

router = APIRouter(
    prefix="/data",
    tags=["数据管理"],
    dependencies=[Depends(current_user)],
    route_class=ReadableErrors,
)

# ── 任务 key → Celery task name 映射 ────────────────────────────
TASK_MAP: dict[str, str] = {
    "stock_basic":          "app.tasks.sync_tasks.task_sync_stock_basic",
    "daily":                "app.tasks.sync_tasks.task_sync_daily_all",
    "daily_basic":          "app.tasks.sync_tasks.task_sync_daily_basic",
    "indicators":           "app.tasks.sync_tasks.task_compute_indicators_batch",
    "financial":            "app.tasks.sync_tasks.task_sync_financial_reports",
    "index_daily":          "app.tasks.sync_tasks.task_sync_index_daily",
    "trade_calendar":       "app.tasks.short_term_tasks.task_sync_trade_calendar",
    "limit_up":             "app.tasks.short_term_tasks.task_sync_limit_daily",
    "top_list":             "app.tasks.short_term_tasks.task_sync_top_list_daily",
    "theme":                "app.tasks.short_term_tasks.task_sync_theme_daily",
    "traders":              "app.tasks.short_term_tasks.task_sync_trader_directory",
    "emotion":              "app.tasks.short_term_tasks.task_compute_market_emotion",
    "hsgt_flow":            "app.tasks.institution_tasks.task_sync_hsgt_flow",
    "institution_holdings": "app.tasks.institution_tasks.task_sync_institution_holdings",
    "etf_daily_share":      "app.tasks.institution_tasks.task_sync_etf_daily_share",
    "etf_holders_cninfo":   "app.tasks.institution_tasks.task_sync_etf_holders_cninfo",
    "consensus":            "app.tasks.viewpoint_tasks.task_build_viewpoint_consensus",
    "verify":               "app.tasks.viewpoint_tasks.task_verify_viewpoints",
    "monitor":              "app.tasks.monitor_tasks.task_monitor_daily",
    "inspection":           "app.tasks.monitor_tasks.task_portfolio_inspection",
}
# 触发时额外要带的参数：这些任务的入参不是 trade_date
TASK_KWARGS: dict[str, dict] = {
    "consensus": {"period": "pre_market"},
    "verify": {},
    "hsgt_flow": {},
    "institution_holdings": {},
    "etf_daily_share": {},
    "etf_holders_cninfo": {},
}

TASK_LABELS: dict[str, str] = {
    "stock_basic":          "股票基础信息",
    "daily":                "日线行情",
    "daily_basic":          "每日指标",
    "indicators":           "技术指标",
    "financial":            "财务报表",
    "index_daily":          "指数日线行情",
    "trade_calendar":       "交易日历",
    "limit_up":             "涨跌停池 / 开盘啦榜单",
    "top_list":             "龙虎榜",
    "theme":                "开盘啦题材库",
    "traders":              "游资名录",
    "emotion":              "市场情绪快照",
    "hsgt_flow":            "沪深港通资金流向",
    "institution_holdings": "机构季度重仓股",
    "etf_daily_share":      "宽基/行业 ETF 份额",
    "etf_holders_cninfo":   "巨潮 ETF 前十大持有人",
    "consensus":            "观点共识（盘前）",
    "verify":               "共识次日验证",
    "monitor":              "收盘评估",
    "inspection":           "持仓巡检",
}


def _get_celery():
    from app.tasks.celery_app import celery_app
    return celery_app


# ── 手动触发拉取任务 ─────────────────────────────────────────────
@router.post("/trigger/{task_key}", summary="手动触发数据拉取")
async def trigger_task(
    task_key: str,
    trade_date: str | None = Query(None, description="交易日期 YYYYMMDD"),
    _: object = Depends(require_perm("B_STOCK_SYNC")),
):
    if task_key not in TASK_MAP:
        raise HTTPException(status_code=400, detail=f"未知任务 key: {task_key}，可选: {list(TASK_MAP)}")
    celery_app = _get_celery()
    task_name = TASK_MAP[task_key]
    if task_key in TASK_KWARGS:
        kwargs = dict(TASK_KWARGS[task_key])
    else:
        kwargs = {"trade_date": trade_date} if trade_date else {}
    result: AsyncResult = celery_app.send_task(task_name, kwargs=kwargs, queue="history_sync")
    return ok({
        "task_id": result.id,
        "task_key": task_key,
        "task_name": task_name,
        "label": TASK_LABELS.get(task_key, task_key),
    })


# ── 查询 Celery 任务状态 ─────────────────────────────────────────
@router.get("/task-status/{task_id}", summary="查询任务执行状态")
async def task_status(task_id: str):
    celery_app = _get_celery()
    result = AsyncResult(task_id, app=celery_app)
    payload: dict[str, Any] = {
        "task_id": task_id,
        "state": result.state,   # PENDING / STARTED / SUCCESS / FAILURE / RETRY
    }
    if result.state == "SUCCESS":
        payload["result"] = result.result
    elif result.state == "FAILURE":
        payload["error"] = str(result.result)
    elif result.state == "RETRY":
        payload["info"] = str(result.info)
    return ok(payload)


# ── 分页查询同步日志 ─────────────────────────────────────────────
@router.get("/sync-logs", summary="分页查询拉取日志")
async def list_sync_logs(
    task_name: str | None = Query(None, description="任务名过滤"),
    status: str | None = Query(None, description="success/failed/running"),
    start_date: str | None = Query(None, description="开始日期 YYYY-MM-DD"),
    end_date: str | None = Query(None, description="结束日期 YYYY-MM-DD"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(SyncLog)
    if task_name:
        stmt = stmt.where(SyncLog.task_name.contains(task_name))
    if status:
        stmt = stmt.where(SyncLog.status == status)
    if start_date:
        stmt = stmt.where(SyncLog.started_at >= datetime.strptime(start_date, "%Y-%m-%d"))
    if end_date:
        stmt = stmt.where(SyncLog.started_at < datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int((await db.execute(count_stmt)).scalar() or 0)

    stmt = stmt.order_by(desc(SyncLog.started_at)).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()

    items = [
        {
            "id": r.id,
            "task_name": r.task_name,
            "status": r.status,
            "records": r.records,
            "message": r.message,
            "retry_count": r.retry_count,
            "started_at": fmt_dt(r.started_at),
            "finished_at": fmt_dt(r.finished_at),
            "duration_s": (
                round((r.finished_at - r.started_at).total_seconds())
                if r.finished_at and r.started_at else None
            ),
        }
        for r in rows
    ]
    return ok({"total": total, "page": page, "page_size": page_size, "items": items})


# ── 单条日志详情（含 error_detail） ──────────────────────────────
@router.get("/sync-logs/{log_id}", summary="日志详情（含完整错误栈）")
async def get_sync_log(log_id: int, db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(SyncLog).where(SyncLog.id == log_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="日志不存在")
    return ok({
        "id": row.id,
        "task_name": row.task_name,
        "status": row.status,
        "records": row.records,
        "message": row.message,
        "error_detail": row.error_detail,
        "retry_count": row.retry_count,
        "started_at": fmt_dt(row.started_at),
        "finished_at": fmt_dt(row.finished_at),
        "duration_s": (
            round((row.finished_at - row.started_at).total_seconds())
            if row.finished_at and row.started_at else None
        ),
    })


# ── 最近一次各任务状态摘要 ────────────────────────────────────────
@router.get("/task-summary", summary="各任务最近一次执行摘要")
async def task_summary(db: AsyncSession = Depends(get_db)):
    task_names = list(TASK_MAP.keys())
    # task_name in DB uses full names like "sync_stock_basic", map accordingly
    db_name_map = {
        "stock_basic":  "sync_stock_basic",
        "daily":        "sync_daily_all",
        "daily_basic":  "sync_daily_basic",
        "indicators":   "compute_indicators_batch",
        "financial":    "sync_financial_reports",
        "index_daily":  "sync_index_daily",
        "trade_calendar": "sync_trade_calendar",
        "limit_up":     "sync_limit_daily",
        "top_list":     "sync_top_list",
        "theme":        "sync_theme",
        "traders":      "sync_trader_directory",
        "emotion":              "compute_market_emotion",
        "hsgt_flow":            "sync_hsgt_flow",
        "institution_holdings": "sync_institution_holdings",
        "etf_daily_share":      "sync_etf_daily_share",
        "etf_holders_cninfo":   "sync_etf_holders_cninfo",
        "consensus":            "viewpoint_consensus",
        "verify":       "verify_viewpoints",
        "monitor":      "monitor_daily",
        "inspection":   "portfolio_inspection",
    }
    result = []
    for key in task_names:
        db_name = db_name_map[key]
        # 财报任务的日志名带报告期后缀（sync_financial_reports:20250930），用前缀匹配
        row = (
            await db.execute(
                select(SyncLog)
                .where(SyncLog.task_name == db_name)
                .order_by(desc(SyncLog.started_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            row = (
                await db.execute(
                    select(SyncLog)
                    .where(SyncLog.task_name.like(f"{db_name}:%"))
                    .order_by(desc(SyncLog.started_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
        result.append({
            "task_key": key,
            "label": TASK_LABELS[key],
            "task_name": db_name,
            "last_status": row.status if row else None,
            "last_records": row.records if row else None,
            "last_started_at": fmt_dt(row.started_at) if row else None,
            "last_finished_at": fmt_dt(row.finished_at) if row else None,
            "last_duration_s": (
                round((row.finished_at - row.started_at).total_seconds())
                if row and row.finished_at and row.started_at else None
            ),
        })
    return ok(result)


class ExportDatasetIn(BaseModel):
    start_date: date
    end_date: date
    ts_codes: list[str] | None = Field(None, max_length=200)
    adjust_mode: str = Field("qfq", pattern="^(qfq|raw)$")


@router.get("/factor-ic", summary="A 股多因子横截面 Rank IC / 滚动 ICIR / 分位多空差检验")
async def get_factor_ic(
    horizon_days: int = Query(5, ge=1, le=30, description="未来收益窗口（交易日）"),
    eval_date: date | None = Query(None, description="可选基准交易日"),
    rolling_periods: int = Query(1, ge=1, le=12, description="多期非重叠滚动检验期数（>1 时输出 ICIR 与胜率）"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.factor_research_service import compute_cross_sectional_ic

    return ok(
        await compute_cross_sectional_ic(
            db, horizon_days=horizon_days, eval_date=eval_date, rolling_periods=rolling_periods,
        )
    )


@router.post("/export-dataset", summary="导出 A 股日线/指标/复权离线数据集（Parquet/gzip CSV）")
async def export_dataset(body: ExportDatasetIn, db: AsyncSession = Depends(get_db)):
    from app.services.factor_research_service import export_a_share_dataset

    if body.end_date < body.start_date:
        raise HTTPException(status_code=400, detail="end_date 不能早于 start_date")
    return ok(
        await export_a_share_dataset(
            db,
            start_date=body.start_date,
            end_date=body.end_date,
            ts_codes=body.ts_codes,
            adjust_mode=body.adjust_mode,
        )
    )
