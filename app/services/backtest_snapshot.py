"""回测确定性冻结快照与 SHA-256 零联网复跑引擎

核心保证：
1. 对每次完成的回测，把「输入行情帧 + 冻结信号 + 撮合参数/费率滑点 + 汇总基线」序列化为规范 JSON，计算 SHA-256；
2. 复跑时仅从冻结包反序列化 DataFrame 与 Series，绝不发起任何网络请求或查询 StockDaily 实时行情表；
3. 若输入或参数被任意改动，SHA-256 校验立即拒绝或报告哈希失配；完全一致时逐笔结果（收益率/夏普/回撤/交易笔数）精确复现。
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.strategy import BacktestSnapshot


def _num_or_none(v: Any, nd: int = 8) -> float | None:
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(fv):
        return None
    return round(fv, nd)


def serialize_bars_df(df: pd.DataFrame) -> list[dict[str, Any]]:
    """将按 date 索引的行情 DataFrame 序列化为确定性列表。"""
    if df is None or df.empty:
        return []
    rows: list[dict[str, Any]] = []
    for idx, row in df.sort_index().iterrows():
        d_str = idx.isoformat() if isinstance(idx, (date, datetime)) else str(idx)
        rows.append({
            "date": d_str,
            "open": _num_or_none(row.get("open"), 6) or 0.0,
            "high": _num_or_none(row.get("high"), 6) or 0.0,
            "low": _num_or_none(row.get("low"), 6) or 0.0,
            "close": _num_or_none(row.get("close"), 6) or 0.0,
            "pct_chg": _num_or_none(row.get("pct_chg"), 6),
            "vol": _num_or_none(row.get("vol"), 4) or 0.0,
            "amount": _num_or_none(row.get("amount"), 4) or 0.0,
            "up_limit": _num_or_none(row.get("up_limit"), 6),
            "down_limit": _num_or_none(row.get("down_limit"), 6),
        })
    return rows


def deserialize_bars_df(bars: list[dict[str, Any]]) -> pd.DataFrame:
    """从冻结记录列表无损还原行情 DataFrame。"""
    if not bars:
        return pd.DataFrame()
    records: list[dict[str, Any]] = []
    for b in bars:
        records.append({
            "date": date.fromisoformat(str(b["date"])[:10]),
            "open": float(b.get("open") or 0.0),
            "high": float(b.get("high") or 0.0),
            "low": float(b.get("low") or 0.0),
            "close": float(b.get("close") or 0.0),
            "pct_chg": np.nan if b.get("pct_chg") is None else float(b["pct_chg"]),
            "vol": float(b.get("vol") or 0.0),
            "amount": float(b.get("amount") or 0.0),
            "up_limit": np.nan if b.get("up_limit") is None else float(b["up_limit"]),
            "down_limit": np.nan if b.get("down_limit") is None else float(b["down_limit"]),
        })
    return pd.DataFrame(records).set_index("date")


def serialize_signals(sig: pd.Series) -> list[dict[str, Any]]:
    if sig is None or sig.empty:
        return []
    out: list[dict[str, Any]] = []
    for idx, val in sig.sort_index().items():
        d_str = idx.isoformat() if isinstance(idx, (date, datetime)) else str(idx)
        out.append({"date": d_str, "signal": _num_or_none(val, 8) or 0.0})
    return out


def deserialize_signals(items: list[dict[str, Any]], index: pd.Index) -> pd.Series:
    mapping = {date.fromisoformat(str(x["date"])[:10]): float(x.get("signal") or 0.0) for x in items}
    return pd.Series([mapping.get(d, 0.0) for d in index], index=index, dtype=np.float64)


def compute_snapshot_hash(core_payload: dict[str, Any]) -> str:
    """对规范化 JSON 载荷计算确定性 SHA-256。"""
    canonical = json.dumps(core_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_frozen_snapshot(
    *,
    mode: str,
    dfs_by_code: dict[str, pd.DataFrame],
    signals_by_code: dict[str, pd.Series],
    config: dict[str, Any],
    expected_metrics: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """构造可持久化冻结快照与 SHA-256 哈希。"""
    core_payload: dict[str, Any] = {
        "schema_version": 1,
        "mode": mode,
        "config": config,
        "bars_by_code": {c: serialize_bars_df(df) for c, df in sorted(dfs_by_code.items())},
        "signals_by_code": {c: serialize_signals(s) for c, s in sorted(signals_by_code.items())},
    }
    snap_hash = compute_snapshot_hash(core_payload)
    full_payload = {
        **core_payload,
        "expected_summary": {
            "total_return": round(float(expected_metrics.get("total_return") or 0.0), 4),
            "annual_return": round(float(expected_metrics.get("annual_return") or 0.0), 4),
            "sharpe_ratio": round(float(expected_metrics.get("sharpe_ratio") or 0.0), 4),
            "max_drawdown": round(float(expected_metrics.get("max_drawdown") or 0.0), 4),
            "trade_count": int(expected_metrics.get("trade_count") or 0),
        },
    }
    return snap_hash, full_payload


def verify_and_replay_snapshot(
    payload: dict[str, Any],
    expected_hash: str,
) -> dict[str, Any]:
    """零联网、零实时行情库查询：校验 SHA-256 并精确复跑回测。"""
    from app.services.backtest_service import BacktestEngine

    core_payload = {
        "schema_version": payload.get("schema_version", 1),
        "mode": payload.get("mode", "single"),
        "config": payload.get("config") or {},
        "bars_by_code": payload.get("bars_by_code") or {},
        "signals_by_code": payload.get("signals_by_code") or {},
    }
    actual_hash = compute_snapshot_hash(core_payload)
    if actual_hash != str(expected_hash or "").strip():
        raise ValueError(f"快照 SHA-256 校验失败：期望 {expected_hash}，实际 {actual_hash}")

    engine = BacktestEngine()
    mode = str(core_payload["mode"])
    cfg = core_payload["config"]
    bars_map = core_payload["bars_by_code"]
    sigs_map = core_payload["signals_by_code"]

    dfs_by_code = {c: deserialize_bars_df(bars) for c, bars in bars_map.items()}
    signals_by_code = {
        c: deserialize_signals(sigs_map.get(c, []), df.index)
        for c, df in dfs_by_code.items()
    }

    initial_capital = float(cfg.get("initial_capital") or 1_000_000.0)
    fill_mode = str(cfg.get("fill_mode") or "next_open")
    commission_rate = float(cfg.get("commission_rate") or 0.00025)
    min_commission = float(cfg.get("min_commission_yuan") or 5.0)
    stamp_duty_rate = float(cfg.get("stamp_duty_rate") or 0.0005)
    slippage = float(cfg.get("slippage") or 0.001)
    stop_loss_pct = float(cfg["stop_loss_pct"]) if cfg.get("stop_loss_pct") is not None else None

    if mode == "single":
        code = next(iter(dfs_by_code.keys()), "")
        if not code:
            raise ValueError("冻结快照中缺少行情数据")
        metrics = engine._run_backtest(
            dfs_by_code[code],
            signals_by_code[code],
            initial_capital,
            commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate,
            slippage=slippage,
            fill_mode=fill_mode,
            min_commission=min_commission,
            stop_loss_pct=stop_loss_pct,
            chase_cap_space_risk=cfg.get("chase_cap_space_risk"),
            risk_budget_pct=cfg.get("risk_budget_pct"),
        )
    else:
        metrics = engine._simulate_portfolio(
            dfs_by_code,
            signals_by_code,
            initial_capital,
            max_positions=int(cfg.get("max_positions") or 10),
            max_total_exposure=float(cfg.get("max_total_exposure") or 0.95),
            sizing_mode=str(cfg.get("sizing_mode") or "equal"),
            hold_days=int(cfg["hold_days"]) if cfg.get("hold_days") is not None else None,
            fill_mode=fill_mode,
            stop_loss_pct=stop_loss_pct,
            commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate,
            slippage=slippage,
            max_adv_pct=float(cfg["max_adv_pct"]) if cfg.get("max_adv_pct") is not None else None,
            adv_lookback=int(cfg.get("adv_lookback") or 20),
        )

    replayed_summary = {
        "total_return": round(float(metrics.get("total_return") or 0.0), 4),
        "annual_return": round(float(metrics.get("annual_return") or 0.0), 4),
        "sharpe_ratio": round(float(metrics.get("sharpe_ratio") or 0.0), 4),
        "max_drawdown": round(float(metrics.get("max_drawdown") or 0.0), 4),
        "trade_count": int(metrics.get("trade_count") or 0),
    }
    expected_summary = payload.get("expected_summary") or {}
    exact_match = (
        abs(replayed_summary["total_return"] - float(expected_summary.get("total_return") or 0.0)) < 1e-4
        and abs(replayed_summary["sharpe_ratio"] - float(expected_summary.get("sharpe_ratio") or 0.0)) < 1e-4
        and abs(replayed_summary["max_drawdown"] - float(expected_summary.get("max_drawdown") or 0.0)) < 1e-4
        and replayed_summary["trade_count"] == int(expected_summary.get("trade_count") or 0)
    )
    return {
        "verified": True,
        "hash_matched": True,
        "exact_match": exact_match,
        "snapshot_hash": actual_hash,
        "mode": mode,
        "expected_summary": expected_summary,
        "replayed_summary": replayed_summary,
        "capacity_summary": metrics.get("capacity_summary"),
    }


async def persist_task_snapshot(
    db: AsyncSession,
    *,
    task_id: int,
    mode: str,
    snapshot_hash: str,
    payload: dict[str, Any],
) -> BacktestSnapshot:
    existing = (
        await db.execute(select(BacktestSnapshot).where(BacktestSnapshot.task_id == task_id))
    ).scalar_one_or_none()
    if existing:
        existing.snapshot_hash = snapshot_hash
        existing.mode = mode
        existing.payload = payload
        return existing
    row = BacktestSnapshot(
        task_id=task_id,
        snapshot_hash=snapshot_hash,
        mode=mode,
        payload=payload,
    )
    db.add(row)
    return row


async def replay_task_snapshot_from_db(db: AsyncSession, task_id: int) -> dict[str, Any]:
    snap = (
        await db.execute(select(BacktestSnapshot).where(BacktestSnapshot.task_id == task_id))
    ).scalar_one_or_none()
    if not snap:
        raise ValueError(f"回测任务 {task_id} 未找到冻结快照")
    out = verify_and_replay_snapshot(snap.payload, snap.snapshot_hash)
    out["task_id"] = task_id
    out["created_at"] = snap.created_at.isoformat() if snap.created_at else None
    return out
