"""策略定义、回测执行、研究日志与 AI 策略迭代审查路由"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.models.strategy import BacktestResult, BacktestTask, ResearchLog, StockTradePlan, Strategy, TradeReviewLedger
from app.routers.auth import current_user, require_perm
from app.schemas.strategy import (
    BacktestResultOut,
    BacktestTaskCreate,
    BacktestTaskOut,
    ResearchLogOut,
    StrategyCreate,
    StrategyOut,
)
from app.services.backtest_service import BacktestEngine
from app.services.tool_contract import invalidate_readonly_tool_cache

router = APIRouter(
    prefix="/backtest",
    tags=["策略回测"],
    dependencies=[Depends(current_user)],
    route_class=ReadableErrors,
)
_engine = BacktestEngine()


# ------------------------------------------------------------------ #
# 策略 CRUD
# ------------------------------------------------------------------ #

@router.post("/strategies", summary="创建策略")
async def create_strategy(
    body: StrategyCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    exists = (await db.execute(
        select(Strategy).where(Strategy.name == body.name)
    )).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail=f"策略名 '{body.name}' 已存在")
    strategy = Strategy(**body.model_dump())
    db.add(strategy)
    await db.commit()
    await db.refresh(strategy)
    invalidate_readonly_tool_cache()
    return ok(StrategyOut.model_validate(strategy).model_dump())


@router.get("/strategies", summary="查询策略列表")
async def list_strategies(
    status: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Strategy).order_by(Strategy.created_at.desc())
    if status:
        stmt = stmt.where(Strategy.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    return ok([StrategyOut.model_validate(r).model_dump() for r in rows])


@router.get("/strategies/{strategy_id}", summary="查询策略详情")
async def get_strategy(strategy_id: int, db: AsyncSession = Depends(get_db)):
    s = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="策略不存在")
    return ok(StrategyOut.model_validate(s).model_dump())


@router.delete("/strategies/{strategy_id}", summary="归档策略")
async def archive_strategy(
    strategy_id: int,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    s = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="策略不存在")
    s.status = "archived"
    await db.commit()
    return ok({"message": f"策略 {strategy_id} 已归档"})


# ------------------------------------------------------------------ #
# 回测任务
# ------------------------------------------------------------------ #

@router.post("/tasks", summary="提交回测任务（同步执行）")
async def submit_backtest(
    body: BacktestTaskCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    strategy = (await db.execute(
        select(Strategy).where(Strategy.id == body.strategy_id)
    )).scalar_one_or_none()
    if not strategy:
        raise HTTPException(status_code=404, detail=f"策略 {body.strategy_id} 不存在")

    task = BacktestTask(**body.model_dump())
    db.add(task)
    await db.commit()
    await db.refresh(task)

    try:
        await _engine.run(db, task.id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    await db.refresh(task)
    return ok(BacktestTaskOut.model_validate(task).model_dump())


class PortfolioBacktestCreate(BaseModel):
    strategy_id: int
    ts_codes: list[str] = Field(..., min_length=2, max_length=20, description="组合标的列表（2~20只）")
    start_date: date
    end_date: date
    initial_capital: float = Field(1_000_000.0, ge=10_000.0)
    max_positions: int = Field(10, ge=1, le=20, description="最大同时持仓只数")
    max_total_exposure: float = Field(0.95, ge=0.1, le=1.0, description="总仓位敞口上限")
    sizing_mode: str = Field("equal", pattern="^(equal|score|inv_vol)$", description="配权方式 equal/score/inv_vol")
    hold_days: int | None = Field(None, ge=1, le=250, description="可选最大持有交易日数")
    max_adv_pct: float | None = Field(None, gt=0.0, le=1.0, description="可选单日ADV最大参与率(0~1)")
    adv_lookback: int = Field(20, ge=5, le=60, description="ADV滚动回看天数")


@router.post("/portfolio", summary="提交多标的组合回测任务")
async def submit_portfolio_backtest(
    body: PortfolioBacktestCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    try:
        task, _ = await _engine.run_portfolio(
            db,
            strategy_id=body.strategy_id,
            ts_codes=body.ts_codes,
            start_date=body.start_date,
            end_date=body.end_date,
            initial_capital=body.initial_capital,
            max_positions=body.max_positions,
            max_total_exposure=body.max_total_exposure,
            sizing_mode=body.sizing_mode,
            hold_days=body.hold_days,
            max_adv_pct=body.max_adv_pct,
            adv_lookback=body.adv_lookback,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return ok(BacktestTaskOut.model_validate(task).model_dump())


class FactorWeightIn(BaseModel):
    factor_key: str = Field(..., min_length=2, max_length=64)
    weight: float = Field(1.0, ge=-10.0, le=10.0)


class FactorPortfolioBacktestCreate(BaseModel):
    strategy_id: int | None = None
    ts_codes: list[str] = Field(..., min_length=3, max_length=50, description="候选股票池（3~50只）")
    factors: list[FactorWeightIn] = Field(..., min_length=1, max_length=12, description="开源因子及权重")
    rebalance_days: int = Field(5, ge=1, le=60, description="调仓周期（交易日）")
    top_n: int = Field(3, ge=1, le=20, description="每期选股持仓数量")
    max_total_exposure: float = Field(0.95, ge=0.1, le=1.0)
    sizing_mode: str = Field("equal", pattern="^(equal|inv_vol)$")
    start_date: date
    end_date: date
    initial_capital: float = Field(1_000_000.0, ge=10_000.0)
    max_adv_pct: float | None = Field(None, gt=0.0, le=1.0, description="可选单日ADV最大参与率(0~1)")
    adv_lookback: int = Field(20, ge=5, le=60)


@router.get("/factor-library", summary="纯本地开源多因子目录与预置轮动模板")
async def get_factor_library():
    from app.services.alpha_factors import ALPHA_FACTOR_META, ALPHA_PORTFOLIO_PRESETS

    return ok({"factors": ALPHA_FACTOR_META, "presets": ALPHA_PORTFOLIO_PRESETS})


class FactorRankCreate(BaseModel):
    factors: list[FactorWeightIn] = Field(..., min_length=1, max_length=12)
    ts_codes: list[str] | None = Field(None, max_length=200, description="可选指定股池；为空则全市场活跃股扫描")
    top_n: int = Field(20, ge=3, le=100)
    min_amount_yi: float = Field(0.5, ge=0.0, le=50.0, description="全市场过滤最低日成交额(亿元)")
    exclude_st: bool = True


@router.post("/factor-rank", summary="基于最新交易日纯本地开源因子横截面打分选股 Top-N")
async def rank_latest_by_factors(
    body: FactorRankCreate,
    db: AsyncSession = Depends(get_db),
):
    from app.services.factor_research_service import score_latest_alpha_universe

    try:
        return ok(
            await score_latest_alpha_universe(
                db,
                factors=[f.model_dump() for f in body.factors],
                ts_codes=body.ts_codes,
                top_n=body.top_n,
                min_amount_yi=body.min_amount_yi,
                exclude_st=body.exclude_st,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/factor-portfolio", summary="提交纯本地开源多因子 Top-N 定期调仓回测任务")
async def submit_factor_portfolio_backtest(
    body: FactorPortfolioBacktestCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    try:
        task, _ = await _engine.run_factor_portfolio(
            db,
            strategy_id=body.strategy_id,
            ts_codes=body.ts_codes,
            factors=[f.model_dump() for f in body.factors],
            rebalance_days=body.rebalance_days,
            top_n=body.top_n,
            max_total_exposure=body.max_total_exposure,
            sizing_mode=body.sizing_mode,
            start_date=body.start_date,
            end_date=body.end_date,
            initial_capital=body.initial_capital,
            max_adv_pct=body.max_adv_pct,
            adv_lookback=body.adv_lookback,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return ok(BacktestTaskOut.model_validate(task).model_dump())


@router.get("/tasks", summary="查询回测任务列表")
async def list_tasks(
    strategy_id: int | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(BacktestTask).order_by(BacktestTask.created_at.desc()).limit(limit)
    if strategy_id:
        stmt = stmt.where(BacktestTask.strategy_id == strategy_id)
    rows = (await db.execute(stmt)).scalars().all()
    return ok([BacktestTaskOut.model_validate(r).model_dump() for r in rows])


# ------------------------------------------------------------------ #
# 回测结果与研究日志
# ------------------------------------------------------------------ #

@router.get("/tasks/{task_id}/result", summary="查询回测结果")
async def get_result(task_id: int, db: AsyncSession = Depends(get_db)):
    task = (await db.execute(
        select(BacktestTask).where(BacktestTask.id == task_id)
    )).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status != "done":
        raise HTTPException(status_code=400, detail=f"任务状态: {task.status}")

    result = (await db.execute(
        select(BacktestResult).where(BacktestResult.task_id == task_id)
    )).scalar_one_or_none()
    if not result:
        raise HTTPException(status_code=404, detail="结果不存在")
    return ok(BacktestResultOut.model_validate(result).model_dump())


@router.get("/research-logs", summary="查询研究日志（试验变体与样本外记录）")
async def list_research_logs(
    strategy_id: int | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ResearchLog).order_by(ResearchLog.created_at.desc()).limit(limit)
    if strategy_id:
        stmt = stmt.where(ResearchLog.strategy_id == strategy_id)
    rows = (await db.execute(stmt)).scalars().all()
    return ok([ResearchLogOut.model_validate(r).model_dump() for r in rows])


# ------------------------------------------------------------------ #
# AI 策略草稿有界迭代与对抗式审查
# ------------------------------------------------------------------ #

class AiIterateIn(BaseModel):
    goal: str = Field(..., min_length=2, max_length=500, description="策略研究目标描述")
    ts_code: str = Field(..., min_length=6, max_length=16, description="回测标的，如 600519.SH")
    start_date: date
    end_date: date
    max_rounds: int | None = Field(None, ge=1, le=4, description="有界迭代最大轮次（留空读取策略配置，上限 4 轮）")
    initial_capital: float | None = Field(None, ge=10_000.0)


@router.post("/ai-iterate", summary="AI 策略草稿生成与有界迭代优化（含对抗审查）")
async def ai_iterate_strategy(
    body: AiIterateIn,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.ai_strategy_service import iterate_strategy_with_llm

    try:
        data = await iterate_strategy_with_llm(
            db,
            goal=body.goal.strip(),
            ts_code=body.ts_code.strip().upper(),
            start_date=body.start_date,
            end_date=body.end_date,
            max_rounds=body.max_rounds,
            initial_capital=body.initial_capital,
        )
        return ok(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/ai-critique/{task_id}", summary="对已有回测结果执行对抗式基金经理审查")
async def ai_critique_backtest(task_id: int, db: AsyncSession = Depends(get_db)):
    from app.services.ai_strategy_service import critique_strategy_result

    task = (await db.execute(select(BacktestTask).where(BacktestTask.id == task_id))).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="回测任务不存在")
    res = (await db.execute(select(BacktestResult).where(BacktestResult.task_id == task_id))).scalar_one_or_none()
    if not res:
        raise HTTPException(status_code=404, detail="回测结果不存在")
    strategy = (await db.execute(select(Strategy).where(Strategy.id == task.strategy_id))).scalar_one_or_none()

    metrics = {
        "total_return": float(res.total_return or 0),
        "annual_return": float(res.annual_return or 0),
        "sharpe_ratio": float(res.sharpe_ratio or 0),
        "max_drawdown": float(res.max_drawdown or 0),
        "win_rate": float(res.win_rate or 0),
        "trade_count": int(res.trade_count or 0),
        "profit_factor": float(res.profit_factor or 0),
        "calmar_ratio": float(res.calmar_ratio or 0),
        "t_stat": float(res.t_stat or 0),
    }
    data = await critique_strategy_result(
        db,
        strategy_name=strategy.name if strategy else f"Strategy#{task.strategy_id}",
        strategy_type=strategy.strategy_type if strategy else "unknown",
        params=(strategy.params or {}) if strategy else {},
        ts_code=task.ts_code,
        start_date=str(task.start_date),
        end_date=str(task.end_date),
        metrics=metrics,
        quality_report=res.quality_report or {},
    )
    return ok(data)


# ------------------------------------------------------------------ #
# 盘前 7 要素交易计划冻结 & 盘后三本账复盘闭环
# ------------------------------------------------------------------ #

class StockTradePlanCreate(BaseModel):
    ts_code: str = Field(..., min_length=6, max_length=16)
    name: str | None = None
    plan_date: date
    adjust_mode: str = Field("qfq", pattern="^(qfq|raw)$")
    market_and_sector: str | None = None
    entry_rationale: str | None = None
    entry_trigger: str | None = None
    entry_price: float | None = Field(None, gt=0)
    max_entry_price: float | None = Field(None, gt=0)
    invalidation_price: float | None = Field(None, gt=0)
    first_resistance: float | None = Field(None, gt=0)
    early_exit_rule: str | None = None
    trailing_stop_rule: str | None = None
    skip_conditions: str | None = None
    counter_hypothesis: str | None = None
    event_check_note: str | None = None
    risk_budget_yuan: float = Field(10_000.0, gt=0)


class TradeReviewCreate(BaseModel):
    review_date: date
    signal_outcome: str = Field("undecided", pattern="^(hit_target_first|hit_invalid_first|undecided)$")
    first_extreme_date: date | None = None
    confirm_judge_date: date | None = None
    planned_entry_price: float | None = None
    actual_fill_price: float | None = None
    actual_shares: int = Field(0, ge=0)
    exit_price: float | None = None
    pnl_pct: float | None = None
    rule_adherence: str = Field("rule_win", pattern="^(rule_win|rule_loss|lucky_violation|bad_violation|skipped)$")
    deviation_note: str | None = None
    buy_logic_check: str | None = None
    exit_emotion_or_rule: str | None = None
    what_went_right: str | None = None
    biggest_mistake: str | None = None
    weekly_focus_weakness: str | None = None


@router.post("/trade-plans", summary="冻结盘前 7 要素交易计划")
async def create_trade_plan(body: StockTradePlanCreate, db: AsyncSession = Depends(get_db)):
    from decimal import Decimal
    from app.services.stock_analysis.research_tools import normalize_ts_code
    from app.services.thesis_review import _load_close_series, _latest_close_on_or_before
    from datetime import timedelta

    code = normalize_ts_code(body.ts_code)
    bench_code = "000001.SH"
    bench_entry_close = None
    try:
        bench_series = await _load_close_series(
            db, bench_code, start_date=body.plan_date - timedelta(days=15), end_date=body.plan_date, is_index=True
        )
        b_hit = _latest_close_on_or_before(bench_series, body.plan_date)
        bench_entry_close = b_hit[1] if b_hit else None
    except Exception:
        bench_entry_close = None
    sr_ratio: float | None = None
    max_entry = body.max_entry_price
    q_max_100: int | None = None

    if body.entry_price and body.invalidation_price and body.entry_price > body.invalidation_price:
        risk_ps = body.entry_price - body.invalidation_price
        q_max_100 = int((body.risk_budget_yuan / risk_ps) // 100) * 100
        if body.first_resistance and body.first_resistance > body.entry_price:
            sr_ratio = round((body.first_resistance - body.entry_price) / risk_ps, 4)
            if max_entry is None:
                max_entry = round((body.first_resistance + 2.0 * body.invalidation_price) / 3.0, 4)

    row = StockTradePlan(
        ts_code=code,
        name=body.name,
        plan_date=body.plan_date,
        adjust_mode=body.adjust_mode,
        market_and_sector=body.market_and_sector,
        entry_rationale=body.entry_rationale,
        entry_trigger=body.entry_trigger,
        entry_price=Decimal(str(body.entry_price)) if body.entry_price is not None else None,
        max_entry_price=Decimal(str(max_entry)) if max_entry is not None else None,
        invalidation_price=Decimal(str(body.invalidation_price)) if body.invalidation_price is not None else None,
        first_resistance=Decimal(str(body.first_resistance)) if body.first_resistance is not None else None,
        early_exit_rule=body.early_exit_rule,
        trailing_stop_rule=body.trailing_stop_rule,
        skip_conditions=body.skip_conditions,
        counter_hypothesis=body.counter_hypothesis,
        event_check_note=body.event_check_note,
        space_risk_ratio=Decimal(str(sr_ratio)) if sr_ratio is not None else None,
        suggested_shares_100=q_max_100,
        benchmark_code=bench_code,
        benchmark_entry_close=Decimal(str(round(bench_entry_close, 4))) if bench_entry_close is not None else None,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    invalidate_readonly_tool_cache()
    return ok({
        "id": row.id,
        "ts_code": row.ts_code,
        "plan_date": str(row.plan_date),
        "max_entry_price": float(row.max_entry_price) if row.max_entry_price is not None else None,
        "space_risk_ratio": float(row.space_risk_ratio) if row.space_risk_ratio is not None else None,
        "suggested_shares_100": row.suggested_shares_100,
        "status": row.status,
    })


@router.get("/trade-plans", summary="查询盘前交易计划与三本账复盘汇总")
async def list_trade_plans(
    ts_code: str | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(StockTradePlan).order_by(StockTradePlan.created_at.desc()).limit(limit)
    if ts_code:
        stmt = stmt.where(StockTradePlan.ts_code == ts_code.strip().upper())
    plans = (await db.execute(stmt)).scalars().all()
    reviews = (await db.execute(select(TradeReviewLedger).order_by(TradeReviewLedger.created_at.desc()).limit(200))).scalars().all()
    rev_by_plan: dict[int, list[dict]] = {}
    for rv in reviews:
        if rv.plan_id:
            rev_by_plan.setdefault(rv.plan_id, []).append({
                "id": rv.id,
                "review_date": str(rv.review_date),
                "signal_outcome": rv.signal_outcome,
                "actual_shares": rv.actual_shares,
                "slippage_bps": float(rv.slippage_bps) if rv.slippage_bps is not None else None,
                "pnl_pct": float(rv.pnl_pct) if rv.pnl_pct is not None else None,
                "rule_adherence": rv.rule_adherence,
            })

    summary = {
        "total_reviews": len(reviews),
        "signal_ledger": {
            "hit_target_first": sum(1 for r in reviews if r.signal_outcome == "hit_target_first"),
            "hit_invalid_first": sum(1 for r in reviews if r.signal_outcome == "hit_invalid_first"),
            "undecided": sum(1 for r in reviews if r.signal_outcome == "undecided"),
        },
        "discipline_ledger": {
            "rule_win": sum(1 for r in reviews if r.rule_adherence == "rule_win"),
            "rule_loss": sum(1 for r in reviews if r.rule_adherence == "rule_loss"),
            "lucky_violation": sum(1 for r in reviews if r.rule_adherence == "lucky_violation"),
            "bad_violation": sum(1 for r in reviews if r.rule_adherence == "bad_violation"),
            "skipped": sum(1 for r in reviews if r.rule_adherence == "skipped"),
        },
    }
    items = [
        {
            "id": p.id,
            "ts_code": p.ts_code,
            "name": p.name,
            "plan_date": str(p.plan_date),
            "adjust_mode": p.adjust_mode,
            "entry_price": float(p.entry_price) if p.entry_price is not None else None,
            "max_entry_price": float(p.max_entry_price) if p.max_entry_price is not None else None,
            "invalidation_price": float(p.invalidation_price) if p.invalidation_price is not None else None,
            "first_resistance": float(p.first_resistance) if p.first_resistance is not None else None,
            "space_risk_ratio": float(p.space_risk_ratio) if p.space_risk_ratio is not None else None,
            "suggested_shares_100": p.suggested_shares_100,
            "benchmark_code": getattr(p, "benchmark_code", "000001.SH"),
            "benchmark_entry_close": (
                float(getattr(p, "benchmark_entry_close"))
                if getattr(p, "benchmark_entry_close", None) is not None
                else None
            ),
            "horizon_reviews": getattr(p, "horizon_reviews", None) or {},
            "status": p.status,
            "reviews": rev_by_plan.get(p.id, []),
        }
        for p in plans
    ]
    return ok({"items": items, "three_ledgers_summary": summary, "review_4q_template": {
        "per_trade": [
            "1. 买入理由（逻辑）",
            "2. 卖出理由（纪律还是情绪）",
            "3. 做对了什么",
            "4. 最大错误是什么",
        ],
        "weekly_monthly": [
            "1. 哪些操作模式持续赚钱可固化",
            "2. 哪些错误重复犯如何解决",
            "3. 是否严格执行了交易规则",
            "4. 下一阶段专注改进哪一个弱点",
        ],
    }})


@router.post("/trade-plans/{plan_id}/review", summary="录入盘后三本账复盘记录")
async def create_trade_review(plan_id: int, body: TradeReviewCreate, db: AsyncSession = Depends(get_db)):
    from decimal import Decimal

    plan = (await db.execute(select(StockTradePlan).where(StockTradePlan.id == plan_id))).scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="交易计划不存在")

    planned_ep = body.planned_entry_price if body.planned_entry_price is not None else (float(plan.entry_price) if plan.entry_price is not None else None)
    slip_bps = None
    if planned_ep and body.actual_fill_price and planned_ep > 0 and body.actual_shares > 0:
        slip_bps = round((body.actual_fill_price - planned_ep) / planned_ep * 10000.0, 2)

    q4_parts = [
        f"买入逻辑:{body.buy_logic_check}" if body.buy_logic_check else "",
        f"卖出归因:{body.exit_emotion_or_rule}" if body.exit_emotion_or_rule else "",
        f"做对项:{body.what_went_right}" if body.what_went_right else "",
        f"最大错误:{body.biggest_mistake}" if body.biggest_mistake else "",
        f"下阶段改进:{body.weekly_focus_weakness}" if body.weekly_focus_weakness else "",
        body.deviation_note or "",
    ]
    merged_note = " | ".join(p for p in q4_parts if p) or None

    rv = TradeReviewLedger(
        plan_id=plan.id,
        ts_code=plan.ts_code,
        review_date=body.review_date,
        signal_outcome=body.signal_outcome,
        first_extreme_date=body.first_extreme_date,
        confirm_judge_date=body.confirm_judge_date,
        planned_entry_price=Decimal(str(planned_ep)) if planned_ep is not None else None,
        actual_fill_price=Decimal(str(body.actual_fill_price)) if body.actual_fill_price is not None else None,
        actual_shares=body.actual_shares,
        exit_price=Decimal(str(body.exit_price)) if body.exit_price is not None else None,
        slippage_bps=Decimal(str(slip_bps)) if slip_bps is not None else None,
        pnl_pct=Decimal(str(body.pnl_pct)) if body.pnl_pct is not None else None,
        rule_adherence=body.rule_adherence,
        deviation_note=merged_note,
    )
    plan.status = "skipped" if body.rule_adherence == "skipped" or body.actual_shares == 0 else "closed"
    db.add(rv)
    await db.commit()
    await db.refresh(rv)
    invalidate_readonly_tool_cache()
    return ok({
        "id": rv.id,
        "plan_id": plan.id,
        "signal_outcome": rv.signal_outcome,
        "actual_shares": rv.actual_shares,
        "slippage_bps": float(rv.slippage_bps) if rv.slippage_bps is not None else None,
        "rule_adherence": rv.rule_adherence,
        "plan_status": plan.status,
    })


@router.post("/trade-plans/reconcile-theses", summary="自动补齐交易计划与研报 1M/3M/6M 无后见复核节点")
async def reconcile_theses(
    as_of: date | None = Query(None, description="可选截止评估日（默认今日），绝不使用此日之后行情"),
    benchmark_code: str = Query("000001.SH", description="对照基准指数代码"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.thesis_review import reconcile_trade_plan_and_report_theses

    res = await reconcile_trade_plan_and_report_theses(db, as_of=as_of, benchmark_code=benchmark_code)
    invalidate_readonly_tool_cache()
    return ok(res)


@router.post("/strategies/{strategy_id}/evaluate-decay", summary="评估并推进策略实盘衰减迟滞状态机")
async def evaluate_strategy_decay_endpoint(
    strategy_id: int,
    rolling_window: int = Query(60, ge=10, le=250),
    db: AsyncSession = Depends(get_db),
):
    from app.services.strategy_decay import evaluate_and_update_strategy_decay

    try:
        res = await evaluate_and_update_strategy_decay(db, strategy_id, rolling_window=rolling_window)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    invalidate_readonly_tool_cache()
    return ok(res)


@router.post("/strategies/{strategy_id}/reset-health", summary="人工核查后重置策略衰减熔断状态")
async def reset_strategy_health_endpoint(
    strategy_id: int,
    db: AsyncSession = Depends(get_db),
):
    strategy = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
    if not strategy:
        raise HTTPException(status_code=404, detail="策略不存在")
    strategy.health_state = "active"
    strategy.decay_streak = 0
    strategy.recovery_streak = 0
    if strategy.status == "disabled":
        strategy.status = "active"
    await db.commit()
    await db.refresh(strategy)
    invalidate_readonly_tool_cache()
    return ok(StrategyOut.model_validate(strategy).model_dump())


# ------------------------------------------------------------------ #
# SHA-256 冻结快照复跑 & Paper / Shadow 模拟盘
# ------------------------------------------------------------------ #

@router.get("/tasks/{task_id}/snapshot", summary="查看回测确定性冻结快照摘要")
async def get_task_snapshot_meta(task_id: int, db: AsyncSession = Depends(get_db)):
    from app.models.strategy import BacktestSnapshot

    snap = (await db.execute(select(BacktestSnapshot).where(BacktestSnapshot.task_id == task_id))).scalar_one_or_none()
    if not snap:
        raise HTTPException(status_code=404, detail="该回测任务尚无冻结快照")
    payload = snap.payload or {}
    return ok({
        "task_id": task_id,
        "snapshot_hash": snap.snapshot_hash,
        "mode": snap.mode,
        "universe": list((payload.get("bars_by_code") or {}).keys()),
        "expected_summary": payload.get("expected_summary"),
        "created_at": snap.created_at.isoformat() if snap.created_at else None,
    })


@router.post("/tasks/{task_id}/replay-snapshot", summary="基于 SHA-256 冻结快照零联网离线确定性复跑")
async def replay_task_snapshot(task_id: int, db: AsyncSession = Depends(get_db)):
    from app.services.backtest_snapshot import replay_task_snapshot_from_db

    try:
        res = await replay_task_snapshot_from_db(db, task_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return ok(res)


class PaperAccountCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    bar_freq: str = Field("5m", pattern="^(5m|1D)$")
    initial_capital: float = Field(1_000_000.0, ge=10_000.0)
    strategy_id: int | None = None
    shadow_benchmark_code: str = Field("000001.SH", min_length=6, max_length=16)
    universe: list[str] | None = None


class PaperOrderCreate(BaseModel):
    ts_code: str = Field(..., min_length=6, max_length=16)
    side: str = Field(..., pattern="^(buy|sell)$")
    shares: int = Field(..., ge=100)
    fill_price: float | None = Field(None, gt=0)
    note: str | None = Field(None, max_length=200)


class PaperStepIn(BaseModel):
    bar_freq: str | None = Field(None, pattern="^(5m|1D)$")
    shadow_nav_override: float | None = Field(None, gt=0)
    auto_signal: bool = False


class MinuteBarItem(BaseModel):
    trade_time: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float = Field(..., gt=0)
    vol: float = 0.0
    amount: float = 0.0


class MinuteBarIngestIn(BaseModel):
    ts_code: str = Field(..., min_length=6, max_length=16)
    bars: list[MinuteBarItem] = Field(..., min_length=1, max_length=500)


@router.get("/paper/accounts", summary="查询 Paper/Shadow 模拟盘账户列表")
async def list_paper_accounts(db: AsyncSession = Depends(get_db)):
    from app.models.strategy import PaperAccount

    rows = (await db.execute(select(PaperAccount).order_by(PaperAccount.id.desc()))).scalars().all()
    return ok([
        {
            "id": a.id,
            "name": a.name,
            "strategy_id": a.strategy_id,
            "bar_freq": a.bar_freq,
            "initial_capital": float(a.initial_capital),
            "cash": float(a.cash),
            "total_equity": float(a.total_equity),
            "nav": float(a.nav),
            "shadow_benchmark_code": a.shadow_benchmark_code,
            "status": a.status,
            "last_step_time": a.last_step_time.isoformat() if a.last_step_time else None,
        }
        for a in rows
    ])


@router.post("/paper/accounts", summary="创建 Paper/Shadow 模拟盘账户")
async def create_paper_account_endpoint(
    body: PaperAccountCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import create_paper_account

    try:
        acc = await create_paper_account(
            db,
            name=body.name,
            bar_freq=body.bar_freq,
            initial_capital=body.initial_capital,
            strategy_id=body.strategy_id,
            shadow_benchmark_code=body.shadow_benchmark_code,
            universe=body.universe,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    invalidate_readonly_tool_cache()
    return ok({
        "id": acc.id,
        "name": acc.name,
        "bar_freq": acc.bar_freq,
        "initial_capital": float(acc.initial_capital),
        "cash": float(acc.cash),
        "total_equity": float(acc.total_equity),
        "nav": float(acc.nav),
        "shadow_benchmark_code": acc.shadow_benchmark_code,
    })


@router.get("/paper/accounts/{account_id}", summary="获取模拟盘账户持仓、委托与影子净值对照详情")
async def get_paper_account_endpoint(account_id: int, db: AsyncSession = Depends(get_db)):
    from app.services.paper_trading import get_paper_account_detail

    try:
        return ok(await get_paper_account_detail(db, account_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.post("/paper/accounts/{account_id}/orders", summary="模拟盘下达 A 股 T+1 整手买卖委托")
async def place_paper_order_endpoint(
    account_id: int,
    body: PaperOrderCreate,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import place_paper_order

    try:
        res = await place_paper_order(
            db,
            account_id,
            ts_code=body.ts_code,
            side=body.side,
            shares=body.shares,
            fill_price=body.fill_price,
            note=body.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    invalidate_readonly_tool_cache()
    return ok(res)


@router.post("/paper/accounts/{account_id}/step", summary="按 5m StockMinute / 1D 推进模拟盘结算并与影子净值对照")
async def step_paper_account_endpoint(
    account_id: int,
    body: PaperStepIn,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import step_paper_account

    try:
        res = await step_paper_account(
            db,
            account_id,
            bar_freq=body.bar_freq,
            shadow_nav_override=body.shadow_nav_override,
            auto_signal=body.auto_signal,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    invalidate_readonly_tool_cache()
    return ok(res)


@router.post("/paper/minute-bars", summary="写入或补充 StockMinute 分钟线用于 5m 模拟盘推演")
async def ingest_paper_minute_bars(
    body: MinuteBarIngestIn,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import ingest_stock_minute_bars

    inserted = await ingest_stock_minute_bars(
        db, body.ts_code, [b.model_dump() for b in body.bars]
    )
    invalidate_readonly_tool_cache()
    return ok({"ts_code": body.ts_code.upper(), "inserted": inserted})


class PaperMinuteSyncIn(BaseModel):
    ts_codes: list[str] | None = Field(None, max_length=30)
    freq: str = Field("5m", pattern="^(5m|1m)$")
    limit: int = Field(96, ge=5, le=480)


class PaperSyncAndStepIn(BaseModel):
    auto_signal: bool = False
    limit: int = Field(96, ge=5, le=480)


@router.post("/paper/sync-minutes", summary="从免费 A 股源自动拉取 5m 分钟线并入库 StockMinute")
async def sync_paper_minute_bars(
    body: PaperMinuteSyncIn,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import collect_paper_target_codes, sync_minute_bars_for_codes

    codes = body.ts_codes if body.ts_codes else await collect_paper_target_codes(db, include_monitor=True)
    res = await sync_minute_bars_for_codes(db, codes, freq=body.freq, limit=body.limit)
    invalidate_readonly_tool_cache()
    return ok(res)


@router.post("/paper/accounts/{account_id}/sync-and-step", summary="一键同步 5m 分钟线并推进模拟盘结算")
async def sync_and_step_paper_account_endpoint(
    account_id: int,
    body: PaperSyncAndStepIn,
    db: AsyncSession = Depends(get_db),
    _: object = Depends(require_perm("B_BACKTEST_RUN")),
):
    from app.services.paper_trading import sync_and_step_active_paper_accounts

    try:
        res = await sync_and_step_active_paper_accounts(
            db, account_id=account_id, auto_signal=body.auto_signal, limit=body.limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    invalidate_readonly_tool_cache()
    return ok(res)
