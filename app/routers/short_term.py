"""短线情绪 API 路由 — 市场情绪快照、连板梯队、题材热度"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.models.auth import User
from app.models.short_term import MarketEmotionSnapshot, StockLimitPool
from app.routers.auth import current_user
from app.services import market_emotion

# route_class：校验错误按前端能显示提示的格式返回（HTTP 200 + 业务码）
router = APIRouter(prefix="/short-term", tags=["短线情绪"], route_class=ReadableErrors)

PHASE_NOTE = {
    "冰点": "情绪低迷，连板与封板率处于低位；历史上往往是冰点之后才出现修复，但这不代表次日必然反弹",
    "修复": "情绪处于中低位但相对前几个交易日正在回升",
    "升温": "情绪处于中高位且仍在走强",
    "高潮": "情绪处于高位；高位之后常见分化，追高的风险上升",
    "回落": "情绪处于中高位但正在走弱，多出现在高潮之后",
    "退潮": "情绪处于中低位且仍在走弱，连板股承接变差",
}
GROUP_KEYS = ("heat", "profit", "structure")


def _parse_day(value: str) -> date:
    cleaned = value.strip().replace("-", "")
    try:
        return datetime.strptime(cleaned, "%Y%m%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式应为 YYYYMMDD")


async def _latest_pool_day(db: AsyncSession) -> date | None:
    return (await db.execute(select(func.max(StockLimitPool.trade_date)))).scalar()


async def _day_inputs(db: AsyncSession, trade_date: str | None):
    """按入参定位交易日（为空取最新一个有涨跌停数据的日子），并读取原始指标。"""
    from app.services.tushare_service import TushareService

    day = _parse_day(trade_date) if trade_date else await _latest_pool_day(db)
    if day is None:
        raise HTTPException(status_code=404, detail="尚无涨跌停数据，请先执行「涨跌停池」同步任务")
    prev = await TushareService().latest_trading_day(db, day - timedelta(days=1))
    inputs = await market_emotion.collect_inputs(db, day, prev)
    if not inputs.pool:
        raise HTTPException(status_code=404, detail=f"{day} 没有涨跌停数据，请先同步该日的涨跌停池")
    return inputs


async def _snapshot(db: AsyncSession, trade_date: str | None) -> MarketEmotionSnapshot:
    stmt = select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(1)
    if trade_date:
        stmt = select(MarketEmotionSnapshot).where(MarketEmotionSnapshot.trade_date == _parse_day(trade_date))
    row = (await db.execute(stmt)).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="尚无该交易日的情绪快照，请先执行「市场情绪快照」任务")
    return row


def _view(row: MarketEmotionSnapshot) -> dict:
    data = market_emotion.snapshot_to_dict(row)
    data["groups"] = {key: data[key] for key in GROUP_KEYS}
    data["group_labels"] = {key: market_emotion.GROUP_LABELS.get(key, key) for key in GROUP_KEYS}
    base_note = PHASE_NOTE.get(row.phase or "", "")
    debounce_note = data.get("phase_note") or ""
    raw_phase = (row.raw or {}).get("raw_phase") or row.phase
    if debounce_note and raw_phase and raw_phase != row.phase:
        raw_desc = PHASE_NOTE.get(raw_phase, "")
        data["phase_note"] = f"{debounce_note}（{raw_desc}）" if raw_desc else debounce_note
    else:
        data["phase_note"] = f"{base_note}（{debounce_note}）" if (base_note and debounce_note) else (base_note or debounce_note)
    data["note"] = "情绪分描述当日市场状态，用于跨交易日比较，不构成买卖信号。"
    return data


# ──────────────────────────────────────────────
# 市场情绪快照
# ──────────────────────────────────────────────

@router.get("/emotion/latest", summary="最新市场情绪快照")
async def latest_emotion(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(
        select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(1)
    )).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="尚无情绪快照，请先执行「市场情绪快照」任务")
    return ok(_view(row))


@router.get("/emotion", summary="指定交易日的市场情绪快照")
async def emotion_of_day(
    trade_date: str = Query(..., description="交易日 YYYYMMDD"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    return ok(_view(await _snapshot(db, trade_date)))


@router.get("/emotion/history", summary="市场情绪历史序列")
async def emotion_history(
    days: int = Query(60, ge=5, le=250, description="返回最近多少个交易日"),
    end_date: str | None = Query(None, description="截止交易日 YYYYMMDD，默认最新"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    stmt = select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(days)
    if end_date:
        stmt = stmt.where(MarketEmotionSnapshot.trade_date <= _parse_day(end_date))
    rows = (await db.execute(stmt)).scalars().all()
    items = [
        {
            "trade_date": r.trade_date, "score": float(r.emotion_score) if r.emotion_score is not None else None,
            "heat": float(r.heat) if r.heat is not None else None,
            "profit": float(r.profit) if r.profit is not None else None,
            "structure": float(r.structure) if r.structure is not None else None,
            "phase": r.phase, "confidence": r.confidence,
            "trend_vs_prev3": (r.raw or {}).get("trend_vs_prev3"),
        }
        for r in rows
    ]
    items.reverse()      # 时间升序，便于直接画图
    return ok({"items": items, "count": len(items)})


# ──────────────────────────────────────────────
# 观点共识 / 次日验证 / 简报
# ──────────────────────────────────────────────

def _consensus_view(row) -> dict:
    from app.services.viewpoint_service import PERIOD_LABELS, SENTIMENT_LABELS, SOURCE_LABELS

    related = row.related or 0
    sentiment = row.sentiment or {}
    return {
        "trade_date": row.trade_date, "period": row.period, "period_label": PERIOD_LABELS.get(row.period, row.period),
        "window": [row.window_start, row.window_end], "total": row.total, "related": related,
        "sentiment": {SENTIMENT_LABELS[k]: v for k, v in sentiment.items() if k in SENTIMENT_LABELS},
        "bull_share": round(sentiment.get("positive", 0) / related * 100, 1) if related else None,
        "by_source": {SOURCE_LABELS.get(k, k): v for k, v in (row.by_source or {}).items()},
        "stocks": row.stocks or [], "themes": row.themes or [], "top_posts": row.top_posts or [],
        "summary": row.summary,
        "note": "共识是对已分析舆情的统计，不是投资建议；个股定性至少需要被提及两次。",
    }


def _check_view(row) -> dict:
    from app.services.viewpoint_service import PERIOD_LABELS, _verdict

    num = lambda v: float(v) if v is not None else None   # noqa: E731
    return {
        "trade_date": row.trade_date, "period": row.period, "period_label": PERIOD_LABELS.get(row.period, row.period),
        "target_date": row.target_date, "bull_samples": row.bull_samples, "bear_samples": row.bear_samples,
        "bull_hit_rate": num(row.bull_hit_rate), "bear_hit_rate": num(row.bear_hit_rate),
        "baseline_up_ratio": num(row.baseline_up_ratio), "market_median": num(row.market_median),
        "stocks": row.stocks or [], "note": row.note,
        "verdict": _verdict(row.bull_samples, num(row.bull_hit_rate), row.bear_samples, num(row.bear_hit_rate),
                            num(row.baseline_up_ratio), row.bull_samples + row.bear_samples),
    }


@router.get("/consensus", summary="指定交易日与时段的观点共识")
async def consensus_of_day(
    trade_date: str = Query(..., description="交易日 YYYYMMDD"),
    period: str = Query("pre_market", description="pre_market 盘前 / post_market 盘后"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.models.viewpoint import ViewpointConsensus

    row = (await db.execute(
        select(ViewpointConsensus).where(
            ViewpointConsensus.trade_date == _parse_day(trade_date), ViewpointConsensus.period == period,
        )
    )).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="该交易日这个时段还没有观点共识，请先执行「观点共识」任务")
    return ok(_consensus_view(row))


@router.get("/consensus/checks", summary="共识的次日验证记录")
async def consensus_checks(
    days: int = Query(20, ge=1, le=100, description="返回最近多少条"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.models.viewpoint import ViewpointCheck

    rows = (await db.execute(
        select(ViewpointCheck).order_by(desc(ViewpointCheck.target_date), desc(ViewpointCheck.trade_date)).limit(days)
    )).scalars().all()
    items = [_check_view(r) for r in rows]
    bull = [i["bull_hit_rate"] for i in items if i["bull_hit_rate"] is not None]
    return ok({
        "items": items, "count": len(items),
        "avg_bull_hit_rate": round(sum(bull) / len(bull), 1) if bull else None,
        "note": "每条记录的样本数可能很小；看单日的命中率没有意义，要看长期平均与样本量。",
    })


@router.get("/brief", summary="盘前 / 盘后简报")
async def brief(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最新一个有涨跌停数据的日子"),
    period: str = Query("pre_market", description="pre_market 盘前 / post_market 盘后"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.viewpoint_service import PERIODS, build_brief

    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period 只能是 pre_market 或 post_market")
    day = _parse_day(trade_date) if trade_date else await _latest_pool_day(db)
    if day is None:
        raise HTTPException(status_code=404, detail="尚无涨跌停数据，无法确定交易日")
    return ok(await build_brief(db, day, period))


# ──────────────────────────────────────────────
# 连板梯队
# ──────────────────────────────────────────────

@router.get("/ladder", summary="连板梯队与晋级率")
async def ladder(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最新"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    inputs = await _day_inputs(db, trade_date)
    return ok(market_emotion.build_ladder(inputs))


# ──────────────────────────────────────────────
# 题材热度
# ──────────────────────────────────────────────

@router.get("/themes", summary="题材热度（按涨停股的题材标注统计）")
async def theme_heat(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最新"),
    top_n: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    inputs = await _day_inputs(db, trade_date)
    return ok({
        "trade_date": inputs.trade_date, "limit_up": len(inputs.ups()),
        "tagged": sum(1 for p in inputs.ups() if inputs.themes.get(p["ts_code"])),
        "note": "题材来自开盘啦对涨停股的标注，一只股票可能带多个题材；只说明归类，不代表上涨原因。",
        "themes": market_emotion.build_theme_heat(inputs, top_n=top_n),
    })


@router.get("/mainline-10min", summary="每日 10 分钟 A 股主线识别（首板节奏 + 当前/潜在主线池 + 陷阱检查）")
async def mainline_10min(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最新"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.models.short_term import StockKplLimit
    from app.services.tushare_service import TushareService

    inputs = await _day_inputs(db, trade_date)
    prev_day = await TushareService().latest_trading_day(db, inputs.trade_date - timedelta(days=1))
    prev_themes: list[str] = []
    if prev_day:
        kpl_rows = (await db.execute(
            select(StockKplLimit.theme).where(StockKplLimit.trade_date == prev_day)
        )).scalars().all()
        counts: dict[str, int] = {}
        for raw_t in kpl_rows:
            if not raw_t:
                continue
            for t in market_emotion.split_themes(raw_t):
                counts[t] = counts.get(t, 0) + 1
        prev_themes = [k for k, _ in sorted(counts.items(), key=lambda x: -x[1])[:5]]
    return ok(market_emotion.build_mainline_10min(inputs, prev_themes=prev_themes))


@router.get("/theme-index", summary="题材等权参考指数")
async def theme_equal_weight_index(
    name: str = Query(..., min_length=1, description="题材名称，如 华为昇腾"),
    days: int = Query(60, ge=5, le=250, description="回看交易日数"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.short_term_service import get_theme_equal_weight_index

    return ok(await get_theme_equal_weight_index(db, name.strip(), days=days))


# ──────────────────────────────────────────────
# 短线与情绪缺口一键补全（无需 Celery Worker 也可运行）
# ──────────────────────────────────────────────

_emotion_sync_state: dict[str, object] = {
    "running": False,
    "current": 0,
    "total": 0,
    "current_date": "",
    "synced_days": 0,
    "computed_days": 0,
    "latest_date": "",
    "last_error": "",
    "finished_at": "",
}


@router.post("/sync-latest", summary="一键补全短线缺口并重算市场情绪快照")
async def sync_short_term_latest(
    background_tasks: BackgroundTasks,
    lookback_days: int = Query(30, ge=5, le=60, description="最大回溯交易日窗口"),
    user: User = Depends(current_user),
):
    from app.services.short_term_service import sync_short_term_and_emotion_latest

    if _emotion_sync_state["running"]:
        return ok({"mode": "running", "message": "短线数据与情绪快照正在同步中，请稍候…"})

    _emotion_sync_state.update({
        "running": True,
        "current": 0,
        "total": 0,
        "current_date": "",
        "synced_days": 0,
        "computed_days": 0,
        "latest_date": "",
        "last_error": "",
        "finished_at": "",
    })

    def _on_progress(cur: int, tot: int, day_str: str, synced: int, computed: int) -> None:
        _emotion_sync_state.update({
            "current": cur,
            "total": tot,
            "current_date": day_str,
            "synced_days": synced,
            "computed_days": computed,
        })

    async def _run():
        from app.core.database import task_session
        try:
            async with task_session() as _db:
                res = await sync_short_term_and_emotion_latest(
                    _db, lookback_days=lookback_days, progress_cb=_on_progress
                )
                _emotion_sync_state.update({
                    "total": res.get("total_days", 0),
                    "synced_days": res.get("synced_days", 0),
                    "computed_days": res.get("computed_days", 0),
                    "latest_date": res.get("latest_date") or "",
                    "last_error": "; ".join(res.get("errors") or []),
                })
        except Exception as exc:
            _emotion_sync_state["last_error"] = str(exc)
        finally:
            _emotion_sync_state["running"] = False
            _emotion_sync_state["finished_at"] = datetime.utcnow().isoformat()

    background_tasks.add_task(_run)
    return ok({"mode": "started", "message": "已启动短线数据补全与情绪快照重算，完成后将自动刷新"})


@router.get("/sync-latest/status", summary="查询短线与情绪快照同步状态")
async def get_sync_short_term_status(user: User = Depends(current_user)):
    return ok(dict(_emotion_sync_state))


# ──────────────────────────────────────────────
# 免费 A 股补充数据源（竞价抢筹 / 同花顺涨停详因 / 东财大宗 / 分红 / 逐笔大单）
# ──────────────────────────────────────────────

@router.get("/auction-rush", summary="早盘竞价抢筹异动榜（东财/新浪/本地量比兜底）")
async def get_call_auction_rush(
    limit: int = Query(30, ge=5, le=60),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from app.services.short_term_service import get_call_auction_rush_snapshot

    return ok(await get_call_auction_rush_snapshot(db, limit=limit))


@router.get("/ths-limit-pool", summary="同花顺涨停详因池兜底")
async def get_ths_limit_pool(
    trade_date: str | None = Query(None, description="可选交易日 YYYYMMDD"),
    limit: int = Query(100, ge=10, le=200),
    user: User = Depends(current_user),
):
    from app.services.datasource.free_ashare_feeds import fetch_ths_limit_up_pool

    rows = await fetch_ths_limit_up_pool(trade_date=trade_date, limit=limit)
    return ok({"count": len(rows), "items": rows, "source": "ths_limit_up"})


@router.get("/dzjy/{ts_code}", summary="东财大宗交易折溢价明细")
async def get_stock_dzjy(
    ts_code: str,
    days: int = Query(90, ge=7, le=365),
    limit: int = Query(10, ge=1, le=30),
    user: User = Depends(current_user),
):
    from app.services.datasource.free_ashare_feeds import fetch_stock_dzjy

    return ok(await fetch_stock_dzjy(ts_code, days=days, limit=limit))


@router.get("/dividend/{ts_code}", summary="东财分红送转历史与方案")
async def get_stock_dividend(
    ts_code: str,
    limit: int = Query(5, ge=1, le=15),
    user: User = Depends(current_user),
):
    from app.services.datasource.free_ashare_feeds import fetch_stock_dividend_em

    return ok(await fetch_stock_dividend_em(ts_code, limit=limit))


@router.get("/big-deals/{ts_code}", summary="东财个股即时逐笔大单统计")
async def get_stock_big_deals(
    ts_code: str,
    min_amount_wan: float = Query(50.0, ge=10.0, le=5000.0),
    user: User = Depends(current_user),
):
    from app.services.datasource.free_ashare_feeds import fetch_stock_big_deals

    return ok(await fetch_stock_big_deals(ts_code, min_amount_wan=min_amount_wan))
