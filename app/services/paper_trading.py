"""Paper / Shadow 模拟盘与实盘影子对照引擎（支持 StockMinute 5m 聚合 / 1D 日线推进）

核心职责：
1. 账户管理（5m / 1D 模式切换、绑定策略与影子基准指数）；
2. A 股 T+1 整手撮合、佣金/印花税/过户费复用 backtest_service 统一口径；
3. 从 `StockMinute` 自动聚合 5 分钟 OHLCV（缺失分钟线自动回退 `StockDaily` 并标注 `data_source`）；
4. 计算模拟盘净值 `paper_nav` 与影子基准/实盘净值 `shadow_nav` 的偏离度（`nav_diff_pct`）与跟踪误差（`tracking_error_pct`）。
"""
from __future__ import annotations

import asyncio
import math
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Sequence

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.market import IndexDaily, StockDaily, StockMinute
from app.models.strategy import PaperAccount, PaperNavLog, PaperOrder, PaperPosition, Strategy
from app.services.backtest_service import MIN_COMMISSION_YUAN, BacktestEngine, calc_fee_rate
from app.services.stock_analysis.research_tools import normalize_ts_code

VALID_PAPER_FREQS = ("5m", "1D")


def aggregate_minute_bars_5m(rows: Sequence[Any]) -> list[dict[str, Any]]:
    """将分钟线按 5 分钟整点桶聚合成 OHLCV，保留先后顺序并标注聚合来源。"""
    if not rows:
        return []
    ordered = sorted(rows, key=lambda r: r.trade_time)
    buckets: dict[datetime, dict[str, Any]] = {}
    max_bucket_count = 1
    for r in ordered:
        tt: datetime = r.trade_time
        btime = tt.replace(minute=(tt.minute // 5) * 5, second=0, microsecond=0)
        o = float(r.open or r.close or 0.0)
        h = float(r.high or r.close or o)
        l = float(r.low or r.close or o)
        c = float(r.close or o)
        v = float(r.vol or 0.0)
        amt = float(r.amount or 0.0)
        if btime not in buckets:
            buckets[btime] = {
                "bar_time": btime,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "vol": v,
                "amount": amt,
                "raw_count": 1,
            }
        else:
            b = buckets[btime]
            b["high"] = max(b["high"], h)
            b["low"] = min(b["low"], l)
            b["close"] = c
            b["vol"] += v
            b["amount"] += amt
            b["raw_count"] += 1
            if b["raw_count"] > max_bucket_count:
                max_bucket_count = b["raw_count"]

    src = "stock_minute_agg_5m" if max_bucket_count > 1 else "stock_minute_5m"
    out = []
    for bt in sorted(buckets.keys()):
        b = dict(buckets[bt])
        b["data_source"] = src
        out.append(b)
    return out


async def ingest_stock_minute_bars(
    db: AsyncSession,
    ts_code: str,
    bars: Sequence[dict[str, Any]],
) -> int:
    """将分钟线数据幂等写入 `StockMinute` 超表（已存在时间戳跳过）。"""
    code = normalize_ts_code(ts_code)
    if not code or not bars:
        return 0
    times = []
    parsed: list[dict[str, Any]] = []
    for b in bars:
        raw_t = b.get("trade_time")
        if isinstance(raw_t, str):
            tt = datetime.fromisoformat(raw_t.replace("Z", "+00:00").replace("+00:00", ""))
        elif isinstance(raw_t, datetime):
            tt = raw_t
        else:
            continue
        times.append(tt)
        parsed.append({
            "trade_time": tt,
            "open": Decimal(str(b.get("open") or b.get("close") or 0)),
            "high": Decimal(str(b.get("high") or b.get("close") or 0)),
            "low": Decimal(str(b.get("low") or b.get("close") or 0)),
            "close": Decimal(str(b.get("close") or 0)),
            "vol": Decimal(str(b.get("vol") or 0)),
            "amount": Decimal(str(b.get("amount") or 0)),
        })
    if not parsed:
        return 0

    existing_times = set(
        (
            await db.execute(
                select(StockMinute.trade_time)
                .where(StockMinute.ts_code == code, StockMinute.trade_time.in_(times))
            )
        )
        .scalars()
        .all()
    )
    inserted = 0
    for item in parsed:
        if item["trade_time"] in existing_times:
            continue
        db.add(StockMinute(ts_code=code, **item))
        existing_times.add(item["trade_time"])
        inserted += 1
    await db.commit()
    return inserted


async def load_latest_paper_quotes(
    db: AsyncSession,
    ts_codes: Sequence[str],
    *,
    bar_freq: str = "5m",
    as_of_time: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    """按 5m（StockMinute 优先，缺省回退 StockDaily）或 1D 加载各标的最新行权/估值价格。"""
    clean_codes = [normalize_ts_code(c) for c in ts_codes if c]
    clean_codes = [c for c in dict.fromkeys(clean_codes) if c]
    if not clean_codes:
        return {}

    quotes: dict[str, dict[str, Any]] = {}
    if bar_freq == "5m":
        for code in clean_codes:
            stmt = select(StockMinute).where(StockMinute.ts_code == code)
            if as_of_time is not None:
                stmt = stmt.where(StockMinute.trade_time <= as_of_time)
            rows = (await db.execute(stmt.order_by(desc(StockMinute.trade_time)).limit(40))).scalars().all()
            if rows:
                agg = aggregate_minute_bars_5m(rows)
                latest = agg[-1]
                quotes[code] = {
                    "ts_code": code,
                    "price": float(latest["close"]),
                    "bar_time": latest["bar_time"],
                    "bar_freq": "5m",
                    "data_source": latest["data_source"],
                }

    missing_codes = [c for c in clean_codes if c not in quotes]
    if missing_codes:
        as_of_date = as_of_time.date() if as_of_time is not None else None
        for code in missing_codes:
            stmt = select(StockDaily).where(StockDaily.ts_code == code)
            if as_of_date is not None:
                stmt = stmt.where(StockDaily.trade_date <= as_of_date)
            row = (await db.execute(stmt.order_by(desc(StockDaily.trade_date)).limit(1))).scalar_one_or_none()
            if row and row.close is not None:
                bt = datetime.combine(row.trade_date, datetime.min.time().replace(hour=15, minute=0))
                quotes[code] = {
                    "ts_code": code,
                    "price": float(row.close),
                    "bar_time": bt,
                    "bar_freq": bar_freq,
                    "data_source": "stock_daily_fallback" if bar_freq == "5m" else "stock_daily",
                }
    return quotes


async def _unlock_t1_positions(
    db: AsyncSession,
    account_id: int,
    current_date: date,
) -> None:
    positions = (
        await db.execute(select(PaperPosition).where(PaperPosition.account_id == account_id))
    ).scalars().all()
    for pos in positions:
        if pos.shares > 0 and pos.last_buy_date is not None and pos.last_buy_date < current_date:
            pos.available_shares = pos.shares


def _compute_tracking_error_pct(logs: Sequence[PaperNavLog]) -> float | None:
    diffs: list[float] = []
    ordered = sorted(logs, key=lambda x: x.snap_time)
    for i in range(1, len(ordered)):
        p0, p1 = float(ordered[i - 1].paper_nav or 1.0), float(ordered[i].paper_nav or 1.0)
        s0 = float(ordered[i - 1].shadow_nav) if ordered[i - 1].shadow_nav is not None else None
        s1 = float(ordered[i].shadow_nav) if ordered[i].shadow_nav is not None else None
        if p0 > 0 and s0 is not None and s0 > 0 and s1 is not None:
            diffs.append((p1 / p0 - 1.0) - (s1 / s0 - 1.0))
    if len(diffs) < 2:
        return 0.0 if diffs else None
    mean = sum(diffs) / len(diffs)
    var = sum((x - mean) ** 2 for x in diffs) / (len(diffs) - 1)
    return round(math.sqrt(max(var, 0.0)) * math.sqrt(252.0) * 100.0, 4)


async def _resolve_shadow_nav(
    db: AsyncSession,
    account: PaperAccount,
    step_date: date,
    shadow_nav_override: float | None,
) -> float | None:
    if shadow_nav_override is not None and math.isfinite(shadow_nav_override) and shadow_nav_override > 0:
        return round(float(shadow_nav_override), 6)
    bench = account.shadow_benchmark_code or "000001.SH"
    start_d = account.created_at.date() if account.created_at else step_date
    base_row = (
        await db.execute(
            select(IndexDaily)
            .where(IndexDaily.ts_code == bench, IndexDaily.trade_date <= start_d)
            .order_by(desc(IndexDaily.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    if not base_row:
        base_row = (
            await db.execute(
                select(IndexDaily)
                .where(IndexDaily.ts_code == bench, IndexDaily.trade_date <= step_date)
                .order_by(IndexDaily.trade_date.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
    cur_row = (
        await db.execute(
            select(IndexDaily)
            .where(IndexDaily.ts_code == bench, IndexDaily.trade_date <= step_date)
            .order_by(desc(IndexDaily.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    if base_row and cur_row and base_row.close and float(base_row.close) > 0 and cur_row.close:
        return round(float(cur_row.close) / float(base_row.close), 6)
    return 1.0


async def create_paper_account(
    db: AsyncSession,
    *,
    name: str,
    bar_freq: str = "5m",
    initial_capital: float = 1_000_000.0,
    strategy_id: int | None = None,
    shadow_benchmark_code: str = "000001.SH",
    universe: Sequence[str] | None = None,
) -> PaperAccount:
    if bar_freq not in VALID_PAPER_FREQS:
        raise ValueError(f"bar_freq 仅支持 {VALID_PAPER_FREQS}")
    exists = (await db.execute(select(PaperAccount).where(PaperAccount.name == name))).scalar_one_or_none()
    if exists:
        raise ValueError(f"模拟盘名称 '{name}' 已存在")

    clean_universe = [normalize_ts_code(c) for c in (universe or []) if c]
    acc = PaperAccount(
        name=name.strip(),
        strategy_id=strategy_id,
        bar_freq=bar_freq,
        initial_capital=Decimal(str(initial_capital)),
        cash=Decimal(str(initial_capital)),
        total_equity=Decimal(str(initial_capital)),
        nav=Decimal("1.000000"),
        shadow_benchmark_code=normalize_ts_code(shadow_benchmark_code) or "000001.SH",
        config={
            "universe": [c for c in clean_universe if c],
            "commission_rate": 0.00025,
            "stamp_duty_rate": 0.0005,
            "slippage": 0.0005,
        },
        last_step_time=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(acc)
    await db.commit()
    await db.refresh(acc)
    db.add(
        PaperNavLog(
            account_id=acc.id,
            snap_time=acc.created_at or datetime.now(timezone.utc).replace(tzinfo=None),
            bar_freq=acc.bar_freq,
            data_source="init",
            paper_equity=acc.total_equity,
            paper_nav=Decimal("1.000000"),
            shadow_nav=Decimal("1.000000"),
            nav_diff_pct=Decimal("0.0000"),
            tracking_error_pct=Decimal("0.0000"),
        )
    )
    await db.commit()
    return acc


async def place_paper_order(
    db: AsyncSession,
    account_id: int,
    *,
    ts_code: str,
    side: str,
    shares: int,
    fill_price: float | None = None,
    bar_time: datetime | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """在模拟盘下达 A 股整手委托（含 T+1 可卖股数、现金与费率校验）。"""
    acc = (await db.execute(select(PaperAccount).where(PaperAccount.id == account_id))).scalar_one_or_none()
    if not acc:
        raise ValueError(f"模拟盘账户 {account_id} 不存在")
    code = normalize_ts_code(ts_code)
    if not code:
        raise ValueError("无效标的 TS 代码")
    if side not in ("buy", "sell"):
        raise ValueError("side 仅支持 buy / sell")
    if shares < 100 or shares % 100 != 0:
        raise ValueError("A 股模拟盘委托股数必须为 100 的整数倍")

    step_time = bar_time or datetime.now(timezone.utc).replace(tzinfo=None)
    await _unlock_t1_positions(db, account_id, step_time.date())

    quote_map = await load_latest_paper_quotes(db, [code], bar_freq=acc.bar_freq, as_of_time=step_time)
    q = quote_map.get(code)
    px = float(fill_price) if fill_price is not None and fill_price > 0 else (q["price"] if q else 0.0)
    if px <= 0:
        raise ValueError(f"{code} 无可用行情价且未传入参考成交价")
    data_source = "manual_quote" if fill_price is not None and fill_price > 0 else q["data_source"]
    exec_time = step_time if fill_price is not None else q["bar_time"]

    cfg = acc.config or {}
    comm_rate = float(cfg.get("commission_rate", 0.00025))
    duty_rate = float(cfg.get("stamp_duty_rate", 0.0005))
    slip = float(cfg.get("slippage", 0.0005))
    eff_px = px * (1.0 + slip if side == "buy" else 1.0 - slip)
    notional = eff_px * shares
    fee_rate = calc_fee_rate(notional, is_sell=(side == "sell"), commission_rate=comm_rate, stamp_duty_rate=duty_rate, slippage=0.0)
    fee_yuan = max(MIN_COMMISSION_YUAN, notional * fee_rate)

    pos = (
        await db.execute(select(PaperPosition).where(PaperPosition.account_id == account_id, PaperPosition.ts_code == code))
    ).scalar_one_or_none()

    if side == "buy":
        total_cost = notional + fee_yuan
        if float(acc.cash) < total_cost:
            db.add(
                PaperOrder(
                    account_id=account_id,
                    ts_code=code,
                    side=side,
                    shares=shares,
                    fill_price=Decimal(str(round(eff_px, 4))),
                    fee_yuan=Decimal(str(round(fee_yuan, 4))),
                    bar_time=exec_time,
                    bar_freq=acc.bar_freq,
                    data_source=data_source,
                    status="rejected_cash",
                    note=f"现金不足：需 {total_cost:.2f}，可用 {float(acc.cash):.2f}",
                )
            )
            await db.commit()
            raise ValueError(f"现金不足：需 {total_cost:.2f} 元，可用 {float(acc.cash):.2f} 元")
        acc.cash = Decimal(str(round(float(acc.cash) - total_cost, 2)))
        if not pos:
            pos = PaperPosition(
                account_id=account_id,
                ts_code=code,
                shares=shares,
                available_shares=0,  # A 股 T+1 当日买入不可卖
                avg_cost=Decimal(str(round(total_cost / shares, 4))),
                last_price=Decimal(str(round(px, 4))),
                last_buy_date=exec_time.date(),
            )
            db.add(pos)
        else:
            old_shares = int(pos.shares or 0)
            old_val = old_shares * float(pos.avg_cost or 0)
            new_shares = old_shares + shares
            pos.shares = new_shares
            # 今日新买部分锁定，保留原有非今日可卖股数
            pos.avg_cost = Decimal(str(round((old_val + total_cost) / max(new_shares, 1), 4)))
            pos.last_price = Decimal(str(round(px, 4)))
            pos.last_buy_date = exec_time.date()
    else:
        avail = int(pos.available_shares or 0) if pos else 0
        if not pos or avail < shares:
            db.add(
                PaperOrder(
                    account_id=account_id,
                    ts_code=code,
                    side=side,
                    shares=shares,
                    fill_price=Decimal(str(round(eff_px, 4))),
                    fee_yuan=Decimal(str(round(fee_yuan, 4))),
                    bar_time=exec_time,
                    bar_freq=acc.bar_freq,
                    data_source=data_source,
                    status="rejected_t1",
                    note=f"T+1 可卖不足：可卖 {avail} 股，委托 {shares} 股",
                )
            )
            await db.commit()
            raise ValueError(f"T+1 可卖股数不足：{code} 当前可卖 {avail} 股，委托 {shares} 股")
        proceeds = notional - fee_yuan
        acc.cash = Decimal(str(round(float(acc.cash) + proceeds, 2)))
        pos.shares = int(pos.shares) - shares
        pos.available_shares = avail - shares
        pos.last_price = Decimal(str(round(px, 4)))

    order = PaperOrder(
        account_id=account_id,
        ts_code=code,
        side=side,
        shares=shares,
        fill_price=Decimal(str(round(eff_px, 4))),
        fee_yuan=Decimal(str(round(fee_yuan, 4))),
        bar_time=exec_time,
        bar_freq=acc.bar_freq,
        data_source=data_source,
        status="filled",
        note=note,
    )
    db.add(order)
    if hasattr(db, "flush"):
        await db.flush()

    all_pos = (await db.execute(select(PaperPosition).where(PaperPosition.account_id == account_id))).scalars().all()
    pos_val = sum(int(p.shares or 0) * float(p.last_price or 0) for p in all_pos)
    equity = float(acc.cash) + pos_val
    acc.total_equity = Decimal(str(round(equity, 2)))
    acc.nav = Decimal(str(round(equity / max(float(acc.initial_capital), 1.0), 6)))
    acc.last_step_time = exec_time
    await db.commit()
    await db.refresh(order)
    return {
        "order_id": order.id,
        "ts_code": order.ts_code,
        "side": order.side,
        "shares": order.shares,
        "fill_price": float(order.fill_price),
        "fee_yuan": float(order.fee_yuan),
        "data_source": order.data_source,
        "bar_time": order.bar_time.isoformat(),
        "cash": float(acc.cash),
        "total_equity": float(acc.total_equity),
        "nav": float(acc.nav),
    }


async def step_paper_account(
    db: AsyncSession,
    account_id: int,
    *,
    bar_freq: str | None = None,
    as_of_time: datetime | None = None,
    shadow_nav_override: float | None = None,
    auto_signal: bool = False,
) -> dict[str, Any]:
    """按最新 5m（StockMinute）或 1D 行情推进模拟盘市值结算，并记录与影子基准的偏离对照。"""
    acc = (await db.execute(select(PaperAccount).where(PaperAccount.id == account_id))).scalar_one_or_none()
    if not acc:
        raise ValueError(f"模拟盘账户 {account_id} 不存在")
    eff_freq = bar_freq or acc.bar_freq
    if eff_freq not in VALID_PAPER_FREQS:
        raise ValueError(f"bar_freq 仅支持 {VALID_PAPER_FREQS}")
    acc.bar_freq = eff_freq
    step_time = as_of_time or datetime.now(timezone.utc).replace(tzinfo=None)

    await _unlock_t1_positions(db, account_id, step_time.date())
    positions = (
        await db.execute(select(PaperPosition).where(PaperPosition.account_id == account_id, PaperPosition.shares > 0))
    ).scalars().all()

    auto_orders: list[dict[str, Any]] = []
    if auto_signal and acc.strategy_id:
        strat = (await db.execute(select(Strategy).where(Strategy.id == acc.strategy_id))).scalar_one_or_none()
        cfg = acc.config or {}
        universe = [normalize_ts_code(c) for c in (cfg.get("universe") or []) if c]
        if strat and universe:
            engine = BacktestEngine()
            params = await engine._resolve_strategy_params(db, strat)
            held_map = {p.ts_code: p for p in positions}
            for code in universe[:10]:
                df = await engine._load_price(
                    db,
                    code,
                    date.fromordinal(max(1, step_time.date().toordinal() - 120)),
                    step_time.date(),
                )
                if len(df) < 15:
                    continue
                sig_series = engine._get_signals(df, strat.strategy_type, params)
                latest_sig = float(sig_series.iloc[-1]) if not sig_series.empty else 0.0
                if latest_sig > 0 and code not in held_map:
                    last_c = float(df["close"].iloc[-1] or 0.0)
                    budget = min(float(acc.cash) * 0.25, float(acc.initial_capital) * 0.20)
                    lots = int(budget // max(last_c * 100.0, 1.0)) * 100
                    if lots >= 100:
                        try:
                            auto_orders.append(
                                await place_paper_order(
                                    db, account_id, ts_code=code, side="buy", shares=lots, bar_time=step_time, note="auto_signal"
                                )
                            )
                        except ValueError:
                            pass
                elif latest_sig < 0 and code in held_map and held_map[code].available_shares >= 100:
                    try:
                        sell_sh = (int(held_map[code].available_shares) // 100) * 100
                        auto_orders.append(
                            await place_paper_order(
                                db, account_id, ts_code=code, side="sell", shares=sell_sh, bar_time=step_time, note="auto_signal"
                            )
                        )
                    except ValueError:
                        pass
            positions = (
                await db.execute(select(PaperPosition).where(PaperPosition.account_id == account_id, PaperPosition.shares > 0))
            ).scalars().all()

    codes = [p.ts_code for p in positions]
    quotes = await load_latest_paper_quotes(db, codes, bar_freq=eff_freq, as_of_time=step_time)

    pos_market_value = 0.0
    source_counts: dict[str, int] = {}
    latest_bar_time = step_time
    for pos in positions:
        q = quotes.get(pos.ts_code)
        if q:
            pos.last_price = Decimal(str(round(q["price"], 4)))
            src = q["data_source"]
            source_counts[src] = source_counts.get(src, 0) + 1
            if q["bar_time"] and (latest_bar_time is None or q["bar_time"] > latest_bar_time):
                latest_bar_time = q["bar_time"]
        else:
            source_counts["prev_mark"] = source_counts.get("prev_mark", 0) + 1
        pos_market_value += int(pos.shares or 0) * float(pos.last_price or pos.avg_cost or 0.0)

    equity = float(acc.cash) + pos_market_value
    paper_nav = equity / max(float(acc.initial_capital), 1.0)
    shadow_nav = await _resolve_shadow_nav(db, acc, step_time.date(), shadow_nav_override)
    nav_diff_pct = (paper_nav - shadow_nav) * 100.0 if shadow_nav is not None else None

    if eff_freq == "5m":
        dom_source = (
            "stock_minute_5m"
            if any(k.startswith("stock_minute") for k in source_counts)
            else ("stock_daily_fallback" if source_counts else "cash_only")
        )
    else:
        dom_source = "stock_daily" if source_counts else "cash_only"

    prev_logs = (
        await db.execute(
            select(PaperNavLog).where(PaperNavLog.account_id == account_id).order_by(PaperNavLog.snap_time.asc())
        )
    ).scalars().all()

    new_log = PaperNavLog(
        account_id=account_id,
        snap_time=step_time,
        bar_freq=eff_freq,
        data_source=dom_source,
        paper_equity=Decimal(str(round(equity, 2))),
        paper_nav=Decimal(str(round(paper_nav, 6))),
        shadow_nav=Decimal(str(round(shadow_nav, 6))) if shadow_nav is not None else None,
        nav_diff_pct=Decimal(str(round(nav_diff_pct, 4))) if nav_diff_pct is not None else None,
        tracking_error_pct=None,
    )
    te_pct = _compute_tracking_error_pct([*prev_logs, new_log])
    new_log.tracking_error_pct = Decimal(str(te_pct)) if te_pct is not None else None

    acc.total_equity = Decimal(str(round(equity, 2)))
    acc.nav = Decimal(str(round(paper_nav, 6)))
    acc.last_step_time = step_time
    db.add(new_log)
    await db.commit()
    return {
        "account_id": acc.id,
        "bar_freq": eff_freq,
        "data_source": dom_source,
        "source_breakdown": source_counts,
        "snap_time": step_time.isoformat(),
        "cash": float(acc.cash),
        "total_equity": float(acc.total_equity),
        "paper_nav": round(paper_nav, 6),
        "shadow_nav": shadow_nav,
        "nav_diff_pct": round(nav_diff_pct, 4) if nav_diff_pct is not None else None,
        "tracking_error_pct": te_pct,
        "auto_orders_count": len(auto_orders),
    }


async def get_paper_account_detail(db: AsyncSession, account_id: int) -> dict[str, Any]:
    acc = (await db.execute(select(PaperAccount).where(PaperAccount.id == account_id))).scalar_one_or_none()
    if not acc:
        raise ValueError(f"模拟盘账户 {account_id} 不存在")
    positions = (
        await db.execute(
            select(PaperPosition).where(PaperPosition.account_id == account_id, PaperPosition.shares > 0).order_by(PaperPosition.ts_code)
        )
    ).scalars().all()
    orders = (
        await db.execute(
            select(PaperOrder).where(PaperOrder.account_id == account_id).order_by(desc(PaperOrder.id)).limit(50)
        )
    ).scalars().all()
    logs = (
        await db.execute(
            select(PaperNavLog).where(PaperNavLog.account_id == account_id).order_by(PaperNavLog.snap_time.asc()).limit(240)
        )
    ).scalars().all()

    diffs = [abs(float(l.nav_diff_pct)) for l in logs if l.nav_diff_pct is not None]
    latest_log = logs[-1] if logs else None
    return {
        "account": {
            "id": acc.id,
            "name": acc.name,
            "strategy_id": acc.strategy_id,
            "bar_freq": acc.bar_freq,
            "initial_capital": float(acc.initial_capital),
            "cash": float(acc.cash),
            "total_equity": float(acc.total_equity),
            "nav": float(acc.nav),
            "shadow_benchmark_code": acc.shadow_benchmark_code,
            "status": acc.status,
            "config": acc.config,
            "last_step_time": acc.last_step_time.isoformat() if acc.last_step_time else None,
            "created_at": acc.created_at.isoformat() if acc.created_at else None,
        },
        "positions": [
            {
                "ts_code": p.ts_code,
                "shares": p.shares,
                "available_shares": p.available_shares,
                "avg_cost": float(p.avg_cost),
                "last_price": float(p.last_price),
                "market_value": round(int(p.shares) * float(p.last_price or p.avg_cost), 2),
                "unrealized_pnl_pct": (
                    round((float(p.last_price) / float(p.avg_cost) - 1.0) * 100.0, 2)
                    if p.avg_cost and float(p.avg_cost) > 0 and p.last_price
                    else 0.0
                ),
                "last_buy_date": str(p.last_buy_date) if p.last_buy_date else None,
            }
            for p in positions
        ],
        "orders": [
            {
                "id": o.id,
                "ts_code": o.ts_code,
                "side": o.side,
                "shares": o.shares,
                "fill_price": float(o.fill_price),
                "fee_yuan": float(o.fee_yuan),
                "bar_time": o.bar_time.isoformat(),
                "bar_freq": o.bar_freq,
                "data_source": o.data_source,
                "status": o.status,
                "note": o.note,
            }
            for o in orders
        ],
        "nav_logs": [
            {
                "snap_time": l.snap_time.isoformat(),
                "bar_freq": l.bar_freq,
                "data_source": l.data_source,
                "paper_equity": float(l.paper_equity),
                "paper_nav": float(l.paper_nav),
                "shadow_nav": float(l.shadow_nav) if l.shadow_nav is not None else None,
                "nav_diff_pct": float(l.nav_diff_pct) if l.nav_diff_pct is not None else None,
                "tracking_error_pct": float(l.tracking_error_pct) if l.tracking_error_pct is not None else None,
            }
            for l in logs
        ],
        "shadow_comparison": {
            "shadow_benchmark_code": acc.shadow_benchmark_code,
            "latest_paper_nav": float(acc.nav),
            "latest_shadow_nav": float(latest_log.shadow_nav) if latest_log and latest_log.shadow_nav is not None else None,
            "latest_nav_diff_pct": float(latest_log.nav_diff_pct) if latest_log and latest_log.nav_diff_pct is not None else 0.0,
            "tracking_error_pct": float(latest_log.tracking_error_pct) if latest_log and latest_log.tracking_error_pct is not None else 0.0,
            "max_abs_diff_pct": round(max(diffs), 4) if diffs else 0.0,
            "latest_data_source": latest_log.data_source if latest_log else "init",
        },
    }


async def collect_paper_target_codes(
    db: AsyncSession,
    *,
    account_id: int | None = None,
    include_monitor: bool = False,
    limit: int = 30,
) -> list[str]:
    """收集模拟盘持仓、股票池（及可选监控池）需要同步 5m 分钟线的 A 股代码。"""
    codes: list[str] = []

    def _add(raw: Any) -> None:
        c = normalize_ts_code(str(raw or ""))
        if c and c not in codes and len(codes) < limit:
            codes.append(c)

    acc_stmt = select(PaperAccount).where(PaperAccount.status == "active")
    if account_id is not None:
        acc_stmt = acc_stmt.where(PaperAccount.id == account_id)
    accounts = (await db.execute(acc_stmt)).scalars().all()
    acc_ids = [a.id for a in accounts]
    for a in accounts:
        cfg = a.config or {}
        for c in cfg.get("universe") or []:
            _add(c)

    if acc_ids or account_id is not None:
        pos_stmt = select(PaperPosition).where(PaperPosition.shares > 0)
        if account_id is not None:
            pos_stmt = pos_stmt.where(PaperPosition.account_id == account_id)
        elif acc_ids:
            pos_stmt = pos_stmt.where(PaperPosition.account_id.in_(acc_ids))
        for p in (await db.execute(pos_stmt)).scalars().all():
            _add(p.ts_code)

    if include_monitor and len(codes) < limit:
        try:
            from app.models.monitor import MonitorItem

            m_rows = (
                await db.execute(select(MonitorItem).where(MonitorItem.enabled.is_(True)).limit(limit))
            ).scalars().all()
            for m in m_rows:
                _add(m.ts_code)
        except Exception:
            pass
    return codes


async def sync_minute_bars_for_codes(
    db: AsyncSession,
    ts_codes: Sequence[str],
    *,
    freq: str = "5m",
    limit: int = 96,
) -> dict[str, Any]:
    """从免费 A 股源并发抓取 5m 分钟线并顺序幂等写入 StockMinute。"""
    from app.services.datasource.free_ashare_feeds import fetch_stock_minute_bars

    clean = [normalize_ts_code(c) for c in ts_codes if c]
    clean = [c for c in dict.fromkeys(clean) if c][:30]
    if not clean:
        return {"codes_requested": 0, "codes_synced": 0, "total_inserted": 0, "details": []}

    sem = asyncio.Semaphore(4)

    async def _fetch_one(code: str) -> dict[str, Any]:
        async with sem:
            try:
                return await fetch_stock_minute_bars(code, freq=freq, limit=limit)
            except Exception as exc:
                return {"ts_code": code, "bars": [], "count": 0, "source": f"error:{exc}"}

    fetched_list = await asyncio.gather(*[_fetch_one(c) for c in clean])

    total_inserted = 0
    codes_synced = 0
    details: list[dict[str, Any]] = []
    for item in fetched_list:
        code = item["ts_code"]
        bars = item.get("bars") or []
        inserted = 0
        if bars:
            inserted = await ingest_stock_minute_bars(db, code, bars)
            codes_synced += 1
            total_inserted += inserted
        details.append({
            "ts_code": code,
            "fetched": len(bars),
            "inserted": inserted,
            "source": item.get("source", "unavailable"),
        })

    return {
        "codes_requested": len(clean),
        "codes_synced": codes_synced,
        "total_inserted": total_inserted,
        "details": details,
    }


async def sync_and_step_active_paper_accounts(
    db: AsyncSession,
    *,
    account_id: int | None = None,
    auto_signal: bool = False,
    limit: int = 96,
) -> dict[str, Any]:
    """同步模拟盘标的 5m StockMinute 并按最新分时行情推进账户净值结算。"""
    codes = await collect_paper_target_codes(db, account_id=account_id, include_monitor=(account_id is None))
    sync_summary = await sync_minute_bars_for_codes(db, codes, freq="5m", limit=limit)

    acc_stmt = select(PaperAccount).where(PaperAccount.status == "active").order_by(PaperAccount.id.asc())
    if account_id is not None:
        acc_stmt = select(PaperAccount).where(PaperAccount.id == account_id)
    accounts = (await db.execute(acc_stmt)).scalars().all()
    stepped: list[dict[str, Any]] = []
    for acc in accounts:
        res = await step_paper_account(
            db,
            acc.id,
            bar_freq=acc.bar_freq,
            auto_signal=auto_signal,
        )
        stepped.append(res)

    return {
        "sync_summary": sync_summary,
        "accounts_stepped": len(stepped),
        "steps": stepped,
    }
