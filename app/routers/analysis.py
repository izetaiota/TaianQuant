"""AI 股票分析 API 路由"""
import asyncio
import json
import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.models.analysis import AnalysisTask
from app.models.auth import User
from app.routers.auth import current_user
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisTaskResponse,
    AnalysisListItem,
    MorningNoteRequest,
    StockComparisonRequest,
)

router = APIRouter(prefix="/analysis", tags=["AI 股票分析"], route_class=ReadableErrors)
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# POST /api/v1/analysis/stock  — 提交分析任务
# ──────────────────────────────────────────────

@router.post("/stock", summary="提交股票分析任务")
async def create_analysis_task(
    body: AnalysisCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    task_id = str(uuid.uuid4())

    task = AnalysisTask(
        task_id=task_id,
        user_id=user.id,
        ts_code=body.ts_code,
        stock_name=body.stock_name,
        market_type=body.market_type,
        analysis_depth=body.analysis_depth,
        analyst_types=body.analyst_types,
        provider=body.provider,
        deep_provider=body.deep_provider,
        status="pending",
        progress=0,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    # 初始化进度到 Redis
    from app.services.stock_analysis.progress import update_progress
    update_progress(task_id, status="pending", progress=0, step="init", message="任务已提交，等待执行...")

    # 分发 Celery 任务
    try:
        from app.tasks.analysis_task import task_run_stock_analysis
        task_run_stock_analysis.apply_async(args=[task_id], task_id=task_id)
    except Exception as e:
        logger.error("Celery 任务分发失败: %s", e)
        task.status = "failed"
        task.error_msg = f"任务分发失败: {e}"
        await db.commit()
        raise HTTPException(status_code=500, detail=f"任务分发失败: {e}")

    return ok({
        "task_id": task_id,
        "status": "pending",
        "message": "分析任务已提交",
    })


# ──────────────────────────────────────────────
# GET /api/v1/analysis/tasks  — 任务列表
# ──────────────────────────────────────────────

@router.get("/tasks", summary="获取分析任务列表")
async def list_analysis_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    offset = (page - 1) * page_size
    rows = (
        await db.execute(
            select(AnalysisTask)
            .where(AnalysisTask.user_id == user.id)
            .order_by(desc(AnalysisTask.created_at))
            .offset(offset)
            .limit(page_size)
        )
    ).scalars().all()

    total_count = len(
        (
            await db.execute(
                select(AnalysisTask.id).where(AnalysisTask.user_id == user.id)
            )
        ).all()
    )

    items = [AnalysisListItem.model_validate(r) for r in rows]
    return ok({"items": [i.model_dump() for i in items], "total": total_count, "page": page, "page_size": page_size})


# ──────────────────────────────────────────────
# GET /api/v1/analysis/task/{task_id}  — 任务详情
# ──────────────────────────────────────────────

@router.get("/task/{task_id}", summary="获取任务详情")
async def get_analysis_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    task = (
        await db.execute(
            select(AnalysisTask).where(
                AnalysisTask.task_id == task_id,
                AnalysisTask.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    return ok(AnalysisTaskResponse.model_validate(task).model_dump())


@router.get("/task/{task_id}/export-html", summary="导出零幻觉静态单页 HTML 投研报告")
async def export_analysis_task_html(
    task_id: str,
    as_download: bool = Query(False, description="true 返回附件下载响应；false 返回 JSON 内嵌 html"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.render import render_report_html

    task = (
        await db.execute(
            select(AnalysisTask).where(
                AnalysisTask.task_id == task_id,
                AnalysisTask.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status != "success" or not task.result:
        raise HTTPException(status_code=400, detail="分析尚未成功完成，暂不可导出报告")

    payload = AnalysisTaskResponse.model_validate(task).model_dump()
    html_str = render_report_html(payload)
    filename = f"TaianQuant_{task.ts_code}_{task.task_id[:8]}.html"
    if as_download:
        return HTMLResponse(
            content=html_str,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return ok({"filename": filename, "html": html_str})


# ──────────────────────────────────────────────
# GET /api/v1/analysis/task/{task_id}/progress  — SSE 进度流
# ──────────────────────────────────────────────

@router.get("/task/{task_id}/progress", summary="SSE 实时进度推送")
async def stream_task_progress(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    # 验证任务归属
    task = (
        await db.execute(
            select(AnalysisTask).where(
                AnalysisTask.task_id == task_id,
                AnalysisTask.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    async def event_generator():
        from app.services.stock_analysis.progress import get_progress
        max_polls = 300   # 最多轮询 5 分钟 (300 × 1s)
        polls = 0
        last_progress = -1
        while polls < max_polls:
            data = get_progress(task_id)
            status = data.get("status", "unknown")
            progress = data.get("progress", 0)

            # 只在有变化时推送
            if progress != last_progress or status in ("success", "failed"):
                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                last_progress = progress

            if status in ("success", "failed"):
                break

            await asyncio.sleep(1)
            polls += 1

        yield f"data: {json.dumps({'task_id': task_id, 'status': 'timeout', 'progress': 0})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ──────────────────────────────────────────────
# GET /api/v1/analysis/task/{task_id}/poll  — 轮询进度（SSE 备选）
# ──────────────────────────────────────────────

@router.get("/task/{task_id}/poll", summary="轮询任务进度（非 SSE）")
async def poll_task_progress(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    task = (
        await db.execute(
            select(AnalysisTask).where(
                AnalysisTask.task_id == task_id,
                AnalysisTask.user_id == user.id,
            )
        )
    ).scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    from app.services.stock_analysis.progress import get_progress
    redis_data = get_progress(task_id)

    return ok({
        "task_id": task_id,
        "status": task.status,
        "progress": task.progress,
        "current_step": task.current_step,
        "redis_progress": redis_data,
        "result": task.result if task.status == "success" else None,
        "agent_reports": task.agent_reports if task.status == "success" else None,
        "error_msg": task.error_msg,
    })


# ──────────────────────────────────────────────
# 投研工作台工具：数据质量自检 / 公司一页纸 / 多股对比 / A股晨会纪要
# ──────────────────────────────────────────────


@router.get("/data-quality/{ts_code}", summary="分析前数据质量自检（按板块/报告期校验）")
async def get_stock_data_quality(
    ts_code: str,
    period: str | None = Query(None, description="可选目标报告期 YYYYMMDD"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import check_stock_data_quality

    return ok(await check_stock_data_quality(db, ts_code, period=period))


@router.get("/tear-sheet/{ts_code}", summary="公司一页纸与财务健康诊断")
async def get_stock_tear_sheet(
    ts_code: str,
    period: str | None = Query(None, description="可选截止报告期 YYYYMMDD"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import build_tear_sheet

    return ok(await build_tear_sheet(db, ts_code, period=period))


@router.get("/peers/{ts_code}", summary="获取同行业可比公司候选")
async def get_stock_peers(
    ts_code: str,
    limit: int = Query(8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import get_peer_candidates

    return ok(await get_peer_candidates(db, ts_code, limit=limit))


@router.post("/stock-comparison", summary="多股票横向对比（估值/盈利/成长）")
async def post_stock_comparison(
    body: StockComparisonRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import compare_stocks

    try:
        data = await compare_stocks(db, body.ts_codes, period=body.period)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ok(data)


@router.get("/morning-note", summary="获取最新交易日 A 股结构化晨会纪要")
async def get_morning_note(
    trade_date: str | None = Query(None, description="可选交易日 YYYYMMDD"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import build_morning_note

    return ok(await build_morning_note(db, trade_date=trade_date, with_ai=False))


@router.post("/morning-note", summary="生成 A 股晨会纪要（可选 AI 策略导语）")
async def post_morning_note(
    body: MorningNoteRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.stock_analysis.research_tools import build_morning_note

    return ok(
        await build_morning_note(
            db,
            trade_date=body.trade_date,
            with_ai=body.with_ai,
            provider=body.provider,
        )
    )


@router.get("/notices/{ts_code}", summary="查询 A 股公司巨潮资讯近期公告及 PDF 正文摘要")
async def get_cninfo_notices(
    ts_code: str,
    days: int = Query(90, ge=7, le=365),
    limit: int = Query(8, ge=1, le=20),
    keyword: str | None = Query(None, description="可选标题关键字"),
    with_excerpt: bool = Query(False, description="是否下载最新2份PDF并提取首段正文"),
    user: User = Depends(current_user),
):
    from app.services.datasource.cninfo_announcements import fetch_cninfo_stock_notices
    from app.services.stock_analysis.research_tools import normalize_ts_code

    code = normalize_ts_code(ts_code)
    items = await fetch_cninfo_stock_notices(
        code, days=days, limit=limit, keyword=keyword, fetch_pdf_excerpt=with_excerpt
    )
    return ok({"ts_code": code, "count": len(items), "items": items})
