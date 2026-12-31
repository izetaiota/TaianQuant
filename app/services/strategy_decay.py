"""策略实盘衰减迟滞状态机

使用连续触发门限（hysteresis）防止单日噪声反复横跳，管理策略全生命周期：
  active ──(连续 >=2 次衰减)──▶ monitoring ──(连续 >=4 次衰减)──▶ decayed ──(连续 >=6 次衰减)──▶ disabled
  monitoring ◀──(连续 >=2 次恢复)── active | decayed ──(连续 >=3 次恢复)──▶ monitoring
  disabled 状态锁定，须人工核查后重置激活。
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

VALID_HEALTH_STATES = ("active", "monitoring", "decayed", "disabled")
HEALTH_LABELS: dict[str, str] = {
    "active": "运行正常",
    "monitoring": "衰减观察",
    "decayed": "显著衰减",
    "disabled": "已触发停用",
}


def _daily_returns_from_equity(equity_curve: Sequence[dict[str, Any]] | None) -> list[float]:
    if not equity_curve or len(equity_curve) < 2:
        return []
    vals: list[float] = []
    for row in equity_curve:
        v = row.get("equity") if isinstance(row, dict) else None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv) and fv > 0:
            vals.append(fv)
    rets: list[float] = []
    for i in range(1, len(vals)):
        rets.append(vals[i] / vals[i - 1] - 1.0)
    return rets


def _annualized_sharpe(rets: Sequence[float], risk_free_annual: float = 0.03) -> float | None:
    if len(rets) < 5:
        return None
    rf_daily = risk_free_annual / 252.0
    excess = [r - rf_daily for r in rets]
    mean = sum(excess) / len(excess)
    var = sum((r - mean) ** 2 for r in excess) / max(len(excess) - 1, 1)
    std = math.sqrt(var)
    if std <= 1e-10:
        return 0.0
    return round((mean / std) * math.sqrt(252.0), 4)


def _information_ratio(vals: Sequence[float] | None) -> float | None:
    if not vals or len(vals) < 5:
        return None
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / max(len(vals) - 1, 1)
    std = math.sqrt(var)
    if std <= 1e-10:
        return 0.0
    return round(mean / std, 4)


def evaluate_strategy_decay(
    *,
    current_state: str = "active",
    decay_streak: int = 0,
    recovery_streak: int = 0,
    daily_returns: Sequence[float] | None = None,
    equity_curve: Sequence[dict[str, Any]] | None = None,
    baseline_sharpe: float | None = None,
    rolling_window: int = 60,
    rolling_ic_series: Sequence[float] | None = None,
) -> dict[str, Any]:
    """纯函数：比较滚窗 Sharpe / IC IR 与基线 Sharpe，按迟滞次数推进健康状态机。"""
    state = current_state if current_state in VALID_HEALTH_STATES else "active"
    rets = list(daily_returns) if daily_returns is not None else _daily_returns_from_equity(equity_curve)
    window = max(10, min(int(rolling_window), len(rets) or rolling_window))
    recent_rets = rets[-window:] if rets else []

    rolling_sharpe = _annualized_sharpe(recent_rets)
    rolling_ir = _information_ratio(recent_rets)
    ic_ir = _information_ratio(rolling_ic_series)

    base_sh = float(baseline_sharpe) if (baseline_sharpe is not None and math.isfinite(float(baseline_sharpe))) else None
    retention = (
        round(rolling_sharpe / base_sh, 4)
        if (rolling_sharpe is not None and base_sh is not None and base_sh > 0.1)
        else None
    )

    if state == "disabled":
        return {
            "prev_state": "disabled",
            "next_state": "disabled",
            "health_label": HEALTH_LABELS["disabled"],
            "changed": False,
            "decay_streak": int(decay_streak),
            "recovery_streak": 0,
            "is_weak": True,
            "reason": "策略处于已熔断停用锁定状态，需人工核查后重置恢复",
            "metrics": {
                "baseline_sharpe": base_sh,
                "rolling_sharpe": rolling_sharpe,
                "rolling_ir": rolling_ir,
                "ic_ir": ic_ir,
                "sharpe_retention": retention,
                "window_days": len(recent_rets),
                "evaluated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"),
            },
        }

    breaches: list[str] = []
    if rolling_sharpe is not None:
        if rolling_sharpe < 0.0:
            breaches.append(f"滚动夏普为负({rolling_sharpe:.2f})")
        elif base_sh is not None and base_sh > 0.3 and rolling_sharpe < base_sh * 0.5:
            breaches.append(f"滚动夏普({rolling_sharpe:.2f})低于基线({base_sh:.2f})一半")
    if ic_ir is not None and ic_ir < 0.2:
        breaches.append(f"滚动 IC IR 偏低({ic_ir:.2f} < 0.20)")

    is_weak = len(breaches) > 0
    is_healthy_recover = (
        not is_weak
        and rolling_sharpe is not None
        and rolling_sharpe >= max(0.3, (base_sh * 0.7) if (base_sh is not None and base_sh > 0) else 0.3)
    )

    next_state = state
    new_decay = int(decay_streak)
    new_recovery = int(recovery_streak)

    if is_weak:
        new_decay += 1
        new_recovery = 0
        if state == "active" and new_decay >= 2:
            next_state = "monitoring"
        elif state == "monitoring" and new_decay >= 4:
            next_state = "decayed"
        elif state == "decayed" and new_decay >= 6:
            next_state = "disabled"
    elif rolling_sharpe is not None:
        new_decay = 0
        if is_healthy_recover:
            new_recovery += 1
            if state == "monitoring" and new_recovery >= 2:
                next_state = "active"
                new_recovery = 0
            elif state == "decayed" and new_recovery >= 3:
                next_state = "monitoring"
                new_recovery = 0
        else:
            new_recovery = 0

    reason = (
        "；".join(breaches)
        if breaches
        else ("指标恢复稳健区间" if is_healthy_recover else "数据样本有限或处于中性缓冲区，保持当前状态")
    )
    return {
        "prev_state": state,
        "next_state": next_state,
        "health_label": HEALTH_LABELS[next_state],
        "changed": next_state != state,
        "decay_streak": new_decay,
        "recovery_streak": new_recovery,
        "is_weak": is_weak,
        "reason": reason,
        "metrics": {
            "baseline_sharpe": base_sh,
            "rolling_sharpe": rolling_sharpe,
            "rolling_ir": rolling_ir,
            "ic_ir": ic_ir,
            "sharpe_retention": retention,
            "window_days": len(recent_rets),
            "evaluated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"),
        },
    }


async def evaluate_and_update_strategy_decay(
    db: AsyncSession,
    strategy_id: int,
    *,
    rolling_window: int = 60,
    rolling_ic_series: Sequence[float] | None = None,
) -> dict[str, Any]:
    """读取策略最近与基线回测结果，推进衰减迟滞状态机并持久化。"""
    from app.models.strategy import BacktestResult, BacktestTask, Strategy

    strategy = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
    if not strategy:
        raise ValueError("策略不存在")

    done_tasks = list(
        (
            await db.execute(
                select(BacktestTask)
                .where(BacktestTask.strategy_id == strategy_id, BacktestTask.status == "done")
                .order_by(desc(BacktestTask.id))
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    latest_res = None
    baseline_res = None
    if done_tasks:
        res_rows = list(
            (
                await db.execute(
                    select(BacktestResult)
                    .where(BacktestResult.task_id.in_([t.id for t in done_tasks]))
                    .order_by(desc(BacktestResult.id))
                )
            )
            .scalars()
            .all()
        )
        if res_rows:
            latest_res = res_rows[0]
            baseline_res = res_rows[-1]

    base_sharpe = float(baseline_res.sharpe_ratio) if (baseline_res and baseline_res.sharpe_ratio is not None) else None
    eval_res = evaluate_strategy_decay(
        current_state=strategy.health_state or "active",
        decay_streak=int(strategy.decay_streak or 0),
        recovery_streak=int(strategy.recovery_streak or 0),
        equity_curve=(latest_res.equity_curve if latest_res else None),
        baseline_sharpe=base_sharpe,
        rolling_window=rolling_window,
        rolling_ic_series=rolling_ic_series,
    )

    strategy.health_state = eval_res["next_state"]
    strategy.decay_streak = eval_res["decay_streak"]
    strategy.recovery_streak = eval_res["recovery_streak"]
    strategy.decay_metrics = {**eval_res["metrics"], "reason": eval_res["reason"], "health_label": eval_res["health_label"]}
    if eval_res["next_state"] == "disabled":
        strategy.status = "disabled"

    await db.commit()
    await db.refresh(strategy)
    return {
        "strategy_id": strategy.id,
        "name": strategy.name,
        "status": strategy.status,
        "health_state": strategy.health_state,
        **eval_res,
    }
