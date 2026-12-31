"""交易计划 / 研报 1M / 3M / 6M 无后见复核引擎

核心原则：
1. 入场基准（个股价格与基准指数）于创建计划/研报时用「当日及以前」最近交易日收盘价定格；
2. 满 30 天（1M）、90 天（3M）、180 天（6M）到期后，严格只取 trade_date <= due_date 的最新收盘价计算实际收益与超额收益（绝不用到期后数据制造后见之明）；
3. 已写入的历史节点快照不可改写（immutable），并显式标记 `is_historical_note=True`（「非当前实时事实证据」）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Sequence

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

THESIS_MILESTONES: tuple[tuple[str, int], ...] = (
    ("1M", 30),
    ("3M", 90),
    ("6M", 180),
)


def _latest_close_on_or_before(
    series: Sequence[tuple[date, float]],
    target_date: date,
    *,
    min_date: date | None = None,
) -> tuple[date, float] | None:
    """严格因果检索 <= target_date 的最近有效收盘价（若指定 min_date 则需 >= min_date）。"""
    best: tuple[date, float] | None = None
    for td, px in series:
        if td > target_date:
            continue
        if min_date is not None and td < min_date:
            continue
        if px is None or px <= 0:
            continue
        if best is None or td > best[0]:
            best = (td, float(px))
    return best


def evaluate_thesis_milestones(
    *,
    anchor_date: date,
    entry_price: float | None,
    bench_entry_close: float | None,
    stock_series: Sequence[tuple[date, float]],
    bench_series: Sequence[tuple[date, float]],
    existing_reviews: dict[str, Any] | None = None,
    as_of: date | None = None,
) -> tuple[dict[str, Any], float | None, float | None, list[str]]:
    """纯函数：按 +1M/+3M/+6M 窗口追加不可改写的无后见超额兑现复核。

    返回：(更新后的 horizon_reviews 字典, 校准后的 entry_price, 校准后的 bench_entry_close, 本次新增键列表)
    """
    today = as_of or date.today()
    reviews: dict[str, Any] = dict(existing_reviews) if isinstance(existing_reviews, dict) else {}

    eff_entry = float(entry_price) if (entry_price is not None and entry_price > 0) else None
    if eff_entry is None:
        hit_e = _latest_close_on_or_before(stock_series, anchor_date)
        eff_entry = hit_e[1] if hit_e else None

    eff_bench = float(bench_entry_close) if (bench_entry_close is not None and bench_entry_close > 0) else None
    if eff_bench is None:
        hit_b = _latest_close_on_or_before(bench_series, anchor_date)
        eff_bench = hit_b[1] if hit_b else None

    added: list[str] = []
    if eff_entry is None or eff_entry <= 0:
        return reviews, eff_entry, eff_bench, added

    now_iso = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
    for label, days in THESIS_MILESTONES:
        # 已定格的节点永不改写
        if label in reviews and isinstance(reviews[label], dict):
            continue
        due_date = anchor_date + timedelta(days=days)
        if today < due_date:
            continue

        s_hit = _latest_close_on_or_before(stock_series, due_date, min_date=anchor_date)
        if s_hit is None:
            continue
        eval_date, s_close = s_hit
        stock_ret_pct = round((s_close / eff_entry - 1.0) * 100.0, 2)

        b_eval_date = None
        b_close = None
        bench_ret_pct = None
        excess_ret_pct = None
        if eff_bench is not None and eff_bench > 0:
            b_hit = _latest_close_on_or_before(bench_series, due_date, min_date=anchor_date)
            if b_hit is not None:
                b_eval_date, b_close = b_hit
                bench_ret_pct = round((b_close / eff_bench - 1.0) * 100.0, 2)
                excess_ret_pct = round(stock_ret_pct - bench_ret_pct, 2)

        reviews[label] = {
            "milestone": label,
            "due_date": str(due_date),
            "eval_date": str(eval_date),
            "entry_price": round(eff_entry, 4),
            "stock_close": round(s_close, 4),
            "stock_ret_pct": stock_ret_pct,
            "bench_entry_close": round(eff_bench, 4) if eff_bench is not None else None,
            "bench_eval_date": str(b_eval_date) if b_eval_date else None,
            "bench_close": round(b_close, 4) if b_close is not None else None,
            "bench_ret_pct": bench_ret_pct,
            "excess_ret_pct": excess_ret_pct,
            "recorded_at": now_iso,
            "immutable": True,
            "is_historical_note": True,
            "evidence_warning": "历史节点的固定记录（非当前实时事实证据）",
        }
        added.append(label)

    return reviews, eff_entry, eff_bench, added


async def _load_close_series(
    db: AsyncSession,
    ts_code: str,
    *,
    start_date: date,
    end_date: date,
    is_index: bool = False,
) -> list[tuple[date, float]]:
    if is_index:
        from app.models.market import IndexDaily

        rows = (
            await db.execute(
                select(IndexDaily.trade_date, IndexDaily.close)
                .where(
                    IndexDaily.ts_code == ts_code,
                    IndexDaily.trade_date >= start_date,
                    IndexDaily.trade_date <= end_date,
                )
                .order_by(IndexDaily.trade_date.asc())
            )
        ).all()
    else:
        from app.models.market import StockDaily

        rows = (
            await db.execute(
                select(StockDaily.trade_date, StockDaily.close)
                .where(
                    StockDaily.ts_code == ts_code,
                    StockDaily.trade_date >= start_date,
                    StockDaily.trade_date <= end_date,
                )
                .order_by(StockDaily.trade_date.asc())
            )
        ).all()
    return [(td, float(c)) for td, c in rows if td is not None and c is not None and float(c) > 0]


async def reconcile_trade_plan_and_report_theses(
    db: AsyncSession,
    *,
    as_of: date | None = None,
    benchmark_code: str = "000001.SH",
    limit: int = 100,
) -> dict[str, Any]:
    """扫描已创建的 StockTradePlan 与已完成 AnalysisTask，自动补齐到期的 +1M/+3M/+6M 无后见复核节点。"""
    from app.models.analysis import AnalysisTask
    from app.models.strategy import StockTradePlan

    today = as_of or date.today()
    plans = list(
        (
            await db.execute(
                select(StockTradePlan)
                .order_by(desc(StockTradePlan.plan_date))
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    tasks = list(
        (
            await db.execute(
                select(AnalysisTask)
                .where(AnalysisTask.status == "success")
                .order_by(desc(AnalysisTask.created_at))
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )

    series_cache: dict[tuple[str, bool], list[tuple[date, float]]] = {}

    async def _series(code: str, min_anchor: date, *, is_idx: bool = False) -> list[tuple[date, float]]:
        key = (code, is_idx)
        if key not in series_cache:
            series_cache[key] = await _load_close_series(
                db,
                code,
                start_date=min_anchor - timedelta(days=15),
                end_date=today,
                is_index=is_idx,
            )
        return series_cache[key]

    plans_updated = 0
    milestones_added = 0
    reports_updated = 0

    for p in plans:
        b_code = p.benchmark_code or benchmark_code
        s_ser = await _series(p.ts_code, p.plan_date, is_idx=False)
        b_ser = await _series(b_code, p.plan_date, is_idx=True)
        entry = float(p.entry_price) if p.entry_price is not None else None
        b_entry = float(p.benchmark_entry_close) if p.benchmark_entry_close is not None else None

        reviews, _, eff_bench, added = evaluate_thesis_milestones(
            anchor_date=p.plan_date,
            entry_price=entry,
            bench_entry_close=b_entry,
            stock_series=s_ser,
            bench_series=b_ser,
            existing_reviews=p.horizon_reviews,
            as_of=today,
        )
        dirty = False
        if not p.benchmark_code:
            p.benchmark_code = b_code
            dirty = True
        if p.benchmark_entry_close is None and eff_bench is not None:
            p.benchmark_entry_close = Decimal(str(round(eff_bench, 4)))
            dirty = True
        if added:
            p.horizon_reviews = reviews
            plans_updated += 1
            milestones_added += len(added)

    for t in tasks:
        if not isinstance(t.result, dict):
            continue
        anchor = (t.finished_at or t.created_at).date()
        res_dict = dict(t.result)
        existing_tr = res_dict.get("thesis_reviews")
        b_entry = res_dict.get("benchmark_entry_close")
        s_ser = await _series(t.ts_code, anchor, is_idx=False)
        b_ser = await _series(benchmark_code, anchor, is_idx=True)

        reviews, eff_entry, eff_bench, added = evaluate_thesis_milestones(
            anchor_date=anchor,
            entry_price=res_dict.get("anchor_entry_close"),
            bench_entry_close=b_entry,
            stock_series=s_ser,
            bench_series=b_ser,
            existing_reviews=existing_tr if isinstance(existing_tr, dict) else None,
            as_of=today,
        )
        if added or ("anchor_entry_close" not in res_dict and eff_entry is not None):
            if eff_entry is not None and "anchor_entry_close" not in res_dict:
                res_dict["anchor_entry_close"] = round(eff_entry, 4)
            if eff_bench is not None and "benchmark_entry_close" not in res_dict:
                res_dict["benchmark_entry_close"] = round(eff_bench, 4)
            res_dict["thesis_reviews"] = reviews
            t.result = res_dict
            if added:
                reports_updated += 1
                milestones_added += len(added)

    await db.commit()
    return {
        "as_of": str(today),
        "benchmark_code": benchmark_code,
        "plans_checked": len(plans),
        "plans_updated": plans_updated,
        "reports_checked": len(tasks),
        "reports_updated": reports_updated,
        "milestones_added": milestones_added,
    }
