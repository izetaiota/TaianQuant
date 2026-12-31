"""
向量化回测引擎
支持策略类型：ma_cross / rsi / macd / custom
输出指标：总收益率、年化收益率、夏普比率、最大回撤、胜率、盈亏比
"""
import logging
from datetime import date, datetime
from decimal import Decimal

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.market import StockAdjFactor, StockDaily, StockPriceLimit
from app.models.strategy import BacktestResult, BacktestTask, ResearchLog, Strategy
from app.services.backtest_stats import (
    benjamini_hochberg,
    check_signal_redraw_gone,
    check_trade_causality,
    check_truncation_no_lookahead,
    deflated_sharpe_ratio,
    newey_west_t_stat,
    two_sided_p_from_t,
)

logger = logging.getLogger(__name__)

RISK_FREE_RATE = 0.03
MIN_COMMISSION_YUAN = 5.0
TRANSFER_FEE_RATE = 0.00001  # 万分之0.1 过户费


def calc_fee_rate(
    notional: float,
    *,
    is_sell: bool,
    commission_rate: float,
    stamp_duty_rate: float,
    slippage: float,
    min_commission: float = MIN_COMMISSION_YUAN,
    transfer_fee_rate: float = TRANSFER_FEE_RATE,
) -> float:
    """按 A 股法定分段规则计算单边交易总成本率（佣金最低 5 元 + 过户费 + 卖出印花税 + 滑点）。"""
    if commission_rate <= 0 and stamp_duty_rate <= 0:
        return max(slippage, 0.0)
    base_amt = max(notional, 1.0)
    comm = max(base_amt * commission_rate, min_commission) if commission_rate > 0 else 0.0
    duty = base_amt * stamp_duty_rate if is_sell else 0.0
    transfer = base_amt * transfer_fee_rate if commission_rate > 0 else 0.0
    return (comm + duty + transfer) / base_amt + max(slippage, 0.0)


class BacktestEngine:

    # ------------------------------------------------------------------ #
    # 数据加载
    # ------------------------------------------------------------------ #

    async def _load_price(
        self,
        db: AsyncSession,
        ts_code: str,
        start_date: date,
        end_date: date,
        *,
        adjust_mode: str = "qfq",
    ) -> pd.DataFrame:
        stmt = (
            select(StockDaily)
            .where(StockDaily.ts_code == ts_code)
            .where(StockDaily.trade_date >= start_date)
            .where(StockDaily.trade_date <= end_date)
            .order_by(StockDaily.trade_date.asc())
        )
        rows = (await db.execute(stmt)).scalars().all()
        if not rows:
            return pd.DataFrame()

        # 附带读取涨跌停参考价（用于一字涨跌停不可成交约束）
        limit_stmt = (
            select(StockPriceLimit.trade_date, StockPriceLimit.up_limit, StockPriceLimit.down_limit)
            .where(StockPriceLimit.ts_code == ts_code)
            .where(StockPriceLimit.trade_date >= start_date)
            .where(StockPriceLimit.trade_date <= end_date)
        )
        limit_map = {
            r[0]: (float(r[1]) if r[1] is not None else np.nan, float(r[2]) if r[2] is not None else np.nan)
            for r in (await db.execute(limit_stmt)).all()
        }

        # 附带读取复权因子（用于实时计算前复权 QFQ，防止分红除权日产生假破位）
        adj_stmt = (
            select(StockAdjFactor.trade_date, StockAdjFactor.adj_factor)
            .where(StockAdjFactor.ts_code == ts_code)
            .where(StockAdjFactor.trade_date >= start_date)
            .where(StockAdjFactor.trade_date <= end_date)
        )
        adj_map = {
            r[0]: float(r[1])
            for r in (await db.execute(adj_stmt)).all()
            if r[1] is not None
        }

        records = []
        for r in rows:
            up_lim, down_lim = limit_map.get(r.trade_date, (np.nan, np.nan))
            adj_val = adj_map.get(r.trade_date, np.nan)
            records.append({
                "date": r.trade_date,
                "open": float(r.open or 0),
                "high": float(r.high or 0),
                "low": float(r.low or 0),
                "close": float(r.close or 0),
                "pct_chg": float(r.pct_chg) if r.pct_chg is not None else np.nan,
                "vol": float(r.vol or 0),
                "amount": float(r.amount or 0) if getattr(r, "amount", None) is not None else 0.0,
                "up_limit": up_lim,
                "down_limit": down_lim,
                "adj_factor": adj_val,
            })
        df = pd.DataFrame(records).set_index("date")
        if str(adjust_mode or "qfq").lower() == "raw":
            df.attrs["adjusted_mode"] = "raw"
            return df
        return self._apply_qfq(df)

    @staticmethod
    def _apply_qfq(df: pd.DataFrame) -> pd.DataFrame:
        """若存在有效复权因子列 adj_factor，则自动转换为前复权价格（qfq）；缺失时显式标记告警。"""
        if df.empty or "adj_factor" not in df.columns:
            out = df.copy()
            out.attrs["adjusted_mode"] = "unadjusted_warning"
            return out
        factors = pd.to_numeric(df["adj_factor"], errors="coerce")
        valid_factors = factors.dropna()
        if valid_factors.empty or float(valid_factors.iloc[-1]) <= 0:
            out = df.copy()
            out.attrs["adjusted_mode"] = "unadjusted_warning"
            return out
        latest_factor = float(valid_factors.iloc[-1])
        # 前向填充后按最新交易日复权因子归一化（禁止未来因子向前填，先 ffill 再 bfill 处理起初缺失）
        norm_factors = factors.ffill().bfill()
        ratio = (norm_factors / latest_factor).fillna(1.0)
        out = df.copy()
        for col in ("open", "high", "low", "close", "up_limit", "down_limit"):
            if col in out.columns:
                out[col] = out[col] * ratio
        out.attrs["adjusted_mode"] = "qfq"
        return out

    # ------------------------------------------------------------------ #
    # 信号生成
    # ------------------------------------------------------------------ #

    def _signals_ma_cross(self, df: pd.DataFrame, params: dict) -> pd.Series:
        fast = int(params.get("fast", 5))
        slow = int(params.get("slow", 20))
        df["ma_fast"] = df["close"].rolling(fast).mean()
        df["ma_slow"] = df["close"].rolling(slow).mean()
        signal = pd.Series(0, index=df.index)
        signal[df["ma_fast"] > df["ma_slow"]] = 1
        signal[df["ma_fast"] < df["ma_slow"]] = -1
        return signal

    def _signals_rsi(self, df: pd.DataFrame, params: dict) -> pd.Series:
        period = int(params.get("period", 14))
        oversold = float(params.get("oversold", 30))
        overbought = float(params.get("overbought", 70))
        delta = df["close"].diff()
        gain = delta.clip(lower=0).rolling(period).mean()
        loss = (-delta.clip(upper=0)).rolling(period).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - 100 / (1 + rs)
        signal = pd.Series(0, index=df.index)
        signal[rsi < oversold] = 1
        signal[rsi > overbought] = -1
        return signal

    def _signals_macd(self, df: pd.DataFrame, params: dict) -> pd.Series:
        fast = int(params.get("fast", 12))
        slow = int(params.get("slow", 26))
        signal_p = int(params.get("signal", 9))
        ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
        ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
        dif = ema_fast - ema_slow
        dea = dif.ewm(span=signal_p, adjust=False).mean()
        signal = pd.Series(0, index=df.index)
        signal[dif > dea] = 1
        signal[dif < dea] = -1
        return signal

    def _get_signals(self, df: pd.DataFrame, strategy_type: str, params: dict) -> pd.Series:
        if strategy_type == "ma_cross":
            return self._signals_ma_cross(df, params)
        elif strategy_type == "rsi":
            return self._signals_rsi(df, params)
        elif strategy_type == "macd":
            return self._signals_macd(df, params)
        elif strategy_type == "custom":
            from app.services.custom_signal_service import evaluate_backtest_custom_signals
            return evaluate_backtest_custom_signals(df, params)
        return pd.Series(0, index=df.index)

    # ------------------------------------------------------------------ #
    # 向量化回测核心
    # ------------------------------------------------------------------ #

    @staticmethod
    def _signals_to_positions(signals: pd.Series, df: pd.DataFrame | None = None) -> pd.Series:
        """将离散开平仓信号（1 买入 / -1 卖出 / 0 保持）转为持续持仓状态（0 或 1）。

        当提供行情 df 时，附加 A 股基础成交约束：
        - 停牌（vol <= 0）不可买入/卖出；
        - 一字涨停（全天最低价 >= 涨停价，或无涨停价时一字板且涨幅 >= 9.8%）不可买入；
        - 一字跌停（全天最高价 <= 跌停价，或无跌停价时一字板且跌幅 <= -9.8%）不可卖出。
        """
        n = len(signals)
        pos = np.zeros(n, dtype=np.float64)
        holding = 0.0
        vals = signals.to_numpy()

        has_df = df is not None and len(df) == n
        vols = df["vol"].to_numpy() if has_df and "vol" in df.columns else None
        opens = df["open"].to_numpy() if has_df and "open" in df.columns else None
        highs = df["high"].to_numpy() if has_df and "high" in df.columns else None
        lows = df["low"].to_numpy() if has_df and "low" in df.columns else None
        closes = df["close"].to_numpy() if has_df and "close" in df.columns else None
        pcts = df["pct_chg"].to_numpy() if has_df and "pct_chg" in df.columns else None
        up_limits = df["up_limit"].to_numpy() if has_df and "up_limit" in df.columns else None
        down_limits = df["down_limit"].to_numpy() if has_df and "down_limit" in df.columns else None

        for i, sig in enumerate(vals):
            if vols is not None and vols[i] <= 0:
                pos[i] = holding
                continue

            if sig > 0 and holding == 0.0:
                blocked_up = False
                if up_limits is not None and lows is not None and not np.isnan(up_limits[i]) and up_limits[i] > 0:
                    blocked_up = lows[i] >= up_limits[i] - 1e-4
                elif opens is not None and highs is not None and lows is not None and closes is not None and pcts is not None:
                    if not np.isnan(pcts[i]) and opens[i] == highs[i] == lows[i] == closes[i] and pcts[i] >= 9.8:
                        blocked_up = True
                if not blocked_up:
                    holding = 1.0
            elif sig < 0 and holding == 1.0:
                blocked_down = False
                if down_limits is not None and highs is not None and not np.isnan(down_limits[i]) and down_limits[i] > 0:
                    blocked_down = highs[i] <= down_limits[i] + 1e-4
                elif opens is not None and highs is not None and lows is not None and closes is not None and pcts is not None:
                    if not np.isnan(pcts[i]) and opens[i] == highs[i] == lows[i] == closes[i] and pcts[i] <= -9.8:
                        blocked_down = True
                if not blocked_down:
                    holding = 0.0

            pos[i] = holding
        return pd.Series(pos, index=signals.index)

    @staticmethod
    def _is_limit_blocked(
        *,
        is_buy: bool,
        open_px: float,
        high_px: float,
        low_px: float,
        close_px: float,
        pct_chg: float | None,
        up_limit: float | None,
        down_limit: float | None,
        slippage: float = 0.0,
        pre_close: float | None = None,
    ) -> bool:
        """判断开盘含滑点拟成交价是否被涨跌停挡单（优先用涨跌停价带与昨收估算，避免依赖当根收盘）。"""
        eff_up = up_limit if (up_limit is not None and not np.isnan(up_limit) and up_limit > 0) else None
        eff_dn = down_limit if (down_limit is not None and not np.isnan(down_limit) and down_limit > 0) else None
        if eff_up is None and pre_close is not None and not np.isnan(pre_close) and pre_close > 0:
            eff_up = pre_close * 1.098
        if eff_dn is None and pre_close is not None and not np.isnan(pre_close) and pre_close > 0:
            eff_dn = pre_close * 0.902

        slip = max(0.0, float(slippage))
        if is_buy:
            prospective_buy = open_px * (1.0 + slip)
            if eff_up is not None:
                if open_px >= eff_up - 1e-4:
                    return True
                if prospective_buy >= eff_up - 1e-4 and open_px >= eff_up * 0.997:
                    return True
                return False
            return (
                pct_chg is not None and not np.isnan(pct_chg)
                and open_px == high_px == low_px == close_px and pct_chg >= 9.8
            )

        prospective_sell = open_px * (1.0 - slip)
        if eff_dn is not None:
            if open_px <= eff_dn + 1e-4:
                return True
            if prospective_sell <= eff_dn + 1e-4 and open_px <= eff_dn * 1.003:
                return True
            return False
        return (
            pct_chg is not None and not np.isnan(pct_chg)
            and open_px == high_px == low_px == close_px and pct_chg <= -9.8
        )

    @staticmethod
    def _summarize_metrics(
        strat_ret_s: pd.Series,
        trades: list[dict],
        initial_capital: float,
    ) -> dict:
        """统一计算单标的与组合回测的收益、风险与稳健统计指标。"""
        equity = initial_capital * (1.0 + strat_ret_s).cumprod()
        equity_curve = [
            {"date": str(d), "equity": round(float(v), 2)}
            for d, v in equity.items()
        ]

        total_ret = float((equity.iloc[-1] / initial_capital - 1.0) * 100.0) if len(equity) else 0.0
        n_days = max(len(strat_ret_s), 1)
        if total_ret <= -100.0:
            annual_ret = -100.0
        else:
            raw_annual = ((1.0 + total_ret / 100.0) ** (252.0 / n_days) - 1.0) * 100.0
            annual_ret = float(np.clip(raw_annual, -99999.0, 99999.0))

        excess = strat_ret_s - RISK_FREE_RATE / 252.0
        sharpe = float(excess.mean() / excess.std() * np.sqrt(252.0)) if excess.std() > 0 else 0.0
        t_stat = float(sharpe * np.sqrt(n_days / 252.0))
        nw_t_stat = newey_west_t_stat(excess.to_numpy(dtype=np.float64))

        roll_max = equity.cummax()
        drawdown = (equity - roll_max) / roll_max.replace(0, np.nan)
        max_dd = float(drawdown.min() * 100.0) if not drawdown.isna().all() else 0.0

        max_uw = cur_uw = 0
        for is_uw in (equity < roll_max).to_numpy():
            cur_uw = cur_uw + 1 if is_uw else 0
            if cur_uw > max_uw:
                max_uw = cur_uw

        calmar = float(np.clip(annual_ret / abs(max_dd), -9999.0, 9999.0)) if max_dd < -1e-6 else 0.0

        wins = [t for t in trades if t["pnl_pct"] > 0]
        losses = [t for t in trades if t["pnl_pct"] <= 0]
        win_rate = len(wins) / len(trades) * 100.0 if trades else 0.0
        avg_win = float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0
        avg_loss = abs(float(np.mean([t["pnl_pct"] for t in losses]))) if losses else 0.0
        if avg_loss > 0:
            profit_factor = float(np.clip(avg_win / avg_loss, 0.0, 9999.0))
        elif avg_win > 0:
            profit_factor = 9999.0
        else:
            profit_factor = 0.0

        return {
            "total_return": round(total_ret, 4),
            "annual_return": round(annual_ret, 4),
            "sharpe_ratio": round(sharpe, 4),
            "max_drawdown": round(max_dd, 4),
            "calmar_ratio": round(calmar, 4),
            "t_stat": round(t_stat, 4),
            "newey_west_t_stat": round(nw_t_stat, 4),
            "max_underwater_days": int(max_uw),
            "win_rate": round(win_rate, 4),
            "trade_count": len(trades),
            "profit_factor": round(profit_factor, 4),
            "equity_curve": equity_curve,
            "trades": trades[:200],
            "_all_trades": trades,
            "_returns": strat_ret_s.to_numpy(dtype=np.float64),
        }

    def _run_backtest(
        self,
        df: pd.DataFrame,
        signals: pd.Series,
        initial_capital: float,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage: float = 0.001,
        *,
        fill_mode: str = "close",
        min_commission: float = MIN_COMMISSION_YUAN,
        stop_loss_pct: float | None = None,
        chase_cap_space_risk: float | None = None,
        risk_budget_pct: float | None = None,
    ) -> dict:
        if df.empty:
            return {
                "total_return": 0.0, "annual_return": 0.0, "sharpe_ratio": 0.0,
                "max_drawdown": 0.0, "calmar_ratio": 0.0, "t_stat": 0.0,
                "newey_west_t_stat": 0.0,
                "max_underwater_days": 0, "win_rate": 0.0, "trade_count": 0,
                "profit_factor": 0.0, "equity_curve": [], "trades": [],
                "_all_trades": [], "_returns": np.zeros(0, dtype=np.float64),
                "skipped_chase_cap": 0, "ambiguous_intraday_order_count": 0,
            }

        idx_list = list(df.index)
        n = len(df)
        closes = df["close"].to_numpy(dtype=np.float64)
        opens = df["open"].to_numpy(dtype=np.float64) if "open" in df.columns else closes
        highs = df["high"].to_numpy(dtype=np.float64) if "high" in df.columns else closes
        lows = df["low"].to_numpy(dtype=np.float64) if "low" in df.columns else closes
        vols = df["vol"].to_numpy(dtype=np.float64) if "vol" in df.columns else None
        pcts = df["pct_chg"].to_numpy(dtype=np.float64) if "pct_chg" in df.columns else None
        up_limits = df["up_limit"].to_numpy(dtype=np.float64) if "up_limit" in df.columns else None
        down_limits = df["down_limit"].to_numpy(dtype=np.float64) if "down_limit" in df.columns else None

        next_r_arr = np.full(n, np.nan)
        thrust_low_arr = np.full(n, np.nan)
        if chase_cap_space_risk is not None or risk_budget_pct is not None or stop_loss_pct is not None:
            from app.services.structure_engine import compute_structure_series
            sdf = compute_structure_series(df)
            next_r_arr = sdf["next_resistance_lower"].to_numpy(dtype=np.float64)
            thrust_low_arr = sdf["thrust_low"].to_numpy(dtype=np.float64)

        buy_fee_rate = calc_fee_rate(
            initial_capital, is_sell=False, commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate, slippage=slippage, min_commission=min_commission,
        )
        sell_fee_rate = calc_fee_rate(
            initial_capital, is_sell=True, commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate, slippage=slippage, min_commission=min_commission,
        )

        skipped_chase_cap = 0
        ambiguous_intraday_order_count = 0

        if fill_mode == "next_open" and "open" in df.columns:
            # 信号在 i-1 收盘产生，于第 i 日开盘撮合（T+1，开盘一字涨跌停或停牌拒单，含追高上限 P_max 与风险定仓）
            raw_sig = signals.to_numpy(dtype=np.float64)
            strategy_returns = np.zeros(n, dtype=np.float64)
            trades = []
            holding = False
            entry_idx = -1
            entry_px = 0.0
            pos_weight = 1.0
            cur_target = np.nan
            for i in range(1, n):
                sig_prev = raw_sig[i - 1]
                suspended = vols is not None and vols[i] <= 0
                open_px = opens[i] if opens[i] > 0 else closes[i]
                prev_close = closes[i - 1] if closes[i - 1] > 0 else open_px

                # 检测单根 K 线同时触及止损参考与上方目标（「顺序未明」，保守优先触发止损）
                if holding and stop_loss_pct and entry_px > 0:
                    stop_ref = entry_px * (1.0 - stop_loss_pct)
                    hit_stop_bar = lows[i] <= stop_ref
                    hit_tgt_bar = np.isfinite(cur_target) and highs[i] >= cur_target
                    if hit_stop_bar and hit_tgt_bar:
                        ambiguous_intraday_order_count += 1

                # 若已持仓，检查开盘/盘中止损或平仓信号
                want_exit = holding and (
                    sig_prev < 0 or (stop_loss_pct and entry_px > 0 and closes[i - 1] <= entry_px * (1 - stop_loss_pct))
                )
                if want_exit and not suspended:
                    blocked_dn = self._is_limit_blocked(
                        is_buy=False,
                        open_px=open_px,
                        high_px=highs[i],
                        low_px=lows[i],
                        close_px=closes[i],
                        pct_chg=None if pcts is None or np.isnan(pcts[i]) else float(pcts[i]),
                        up_limit=None if up_limits is None or np.isnan(up_limits[i]) else float(up_limits[i]),
                        down_limit=None if down_limits is None or np.isnan(down_limits[i]) else float(down_limits[i]),
                        slippage=slippage,
                        pre_close=prev_close,
                    )
                    if not blocked_dn:
                        # 平仓在开盘，赚取隔夜至今日开盘这段收益并扣除卖出费用
                        strategy_returns[i] = pos_weight * ((open_px / prev_close - 1.0) - sell_fee_rate)
                        pnl = ((open_px - entry_px) / entry_px - (buy_fee_rate + sell_fee_rate)) * 100.0
                        trades.append({
                            "signal_date": str(idx_list[max(0, entry_idx - 1)]),
                            "entry": str(idx_list[entry_idx]), "exit": str(idx_list[i]),
                            "entry_price": round(float(entry_px), 4), "exit_price": round(float(open_px), 4),
                            "weight_pct": round(pos_weight * 100.0, 1),
                            "pnl_pct": round(float(pnl), 4),
                        })
                        holding = False
                        pos_weight = 1.0
                        cur_target = np.nan
                        continue

                if holding:
                    strategy_returns[i] = pos_weight * (closes[i] / prev_close - 1.0)
                elif sig_prev > 0 and not suspended:
                    blocked_up = self._is_limit_blocked(
                        is_buy=True,
                        open_px=open_px,
                        high_px=highs[i],
                        low_px=lows[i],
                        close_px=closes[i],
                        pct_chg=None if pcts is None or np.isnan(pcts[i]) else float(pcts[i]),
                        up_limit=None if up_limits is None or np.isnan(up_limits[i]) else float(up_limits[i]),
                        down_limit=None if down_limits is None or np.isnan(down_limits[i]) else float(down_limits[i]),
                        slippage=slippage,
                        pre_close=prev_close,
                    )

                    # Space/Risk 追高上限过滤（次日开盘价高于 P_max 则放弃追入）
                    nr_prev = float(next_r_arr[i - 1]) if np.isfinite(next_r_arr[i - 1]) else np.nan
                    inv_prev = float(thrust_low_arr[i - 1]) if np.isfinite(thrust_low_arr[i - 1]) else np.nan
                    if not np.isfinite(inv_prev) and stop_loss_pct and open_px > 0:
                        inv_prev = open_px * (1.0 - stop_loss_pct)

                    if chase_cap_space_risk is not None and np.isfinite(nr_prev) and np.isfinite(inv_prev) and open_px > inv_prev:
                        sr_open = (nr_prev - open_px) / (open_px - inv_prev)
                        if sr_open < chase_cap_space_risk:
                            skipped_chase_cap += 1
                            continue

                    if not blocked_up and open_px > 0:
                        w = 1.0
                        if risk_budget_pct is not None and np.isfinite(inv_prev) and open_px > inv_prev:
                            risk_ratio_px = max((open_px - inv_prev) / open_px, 0.01)
                            w = float(min(1.0, max(0.05, risk_budget_pct / risk_ratio_px)))
                        holding = True
                        entry_idx = i
                        entry_px = open_px
                        pos_weight = w
                        cur_target = nr_prev
                        strategy_returns[i] = pos_weight * ((closes[i] / open_px - 1.0) - buy_fee_rate)

            if holding and entry_idx >= 0 and entry_px > 0:
                last_px = closes[-1]
                pnl = ((last_px - entry_px) / entry_px - (buy_fee_rate + sell_fee_rate)) * 100.0
                trades.append({
                    "signal_date": str(idx_list[max(0, entry_idx - 1)]),
                    "entry": str(idx_list[entry_idx]), "exit": str(idx_list[-1]),
                    "entry_price": round(float(entry_px), 4), "exit_price": round(float(last_px), 4),
                    "weight_pct": round(pos_weight * 100.0, 1),
                    "pnl_pct": round(float(pnl), 4),
                })
            strat_ret_s = pd.Series(strategy_returns, index=df.index)
        else:
            # 默认当日收盘产生信号，于当日收盘成交（次日起享受仓位收益，无未来函数）
            held = self._signals_to_positions(signals, df)
            positions = held.shift(1).fillna(0.0)
            daily_returns = df["close"].pct_change().fillna(0.0)
            turnover = positions.diff().fillna(0.0)
            buy_cost = (turnover > 0).astype(float) * buy_fee_rate
            sell_cost = (turnover < 0).astype(float) * sell_fee_rate
            strat_ret_s = positions * daily_returns - buy_cost - sell_cost

            pos_changes = positions.diff().fillna(0.0)
            entry_locs = [i - 1 for i in np.flatnonzero(pos_changes.to_numpy() > 0) if i > 0]
            exit_locs = [i - 1 for i in np.flatnonzero(pos_changes.to_numpy() < 0) if i > 0]
            round_trip_cost = buy_fee_rate + sell_fee_rate
            trades = []
            for i, entry_i in enumerate(entry_locs):
                exit_i = exit_locs[i] if i < len(exit_locs) else len(idx_list) - 1
                entry_price = float(df.iloc[entry_i]["close"])
                exit_price = float(df.iloc[exit_i]["close"])
                if entry_price <= 0:
                    continue
                pnl = ((exit_price - entry_price) / entry_price - round_trip_cost) * 100.0
                trades.append({
                    "signal_date": str(idx_list[entry_i]),
                    "entry": str(idx_list[entry_i]), "exit": str(idx_list[exit_i]),
                    "entry_price": round(entry_price, 4),
                    "exit_price": round(exit_price, 4),
                    "pnl_pct": round(pnl, 4),
                })

        out_metrics = self._summarize_metrics(strat_ret_s, trades, initial_capital)
        out_metrics["skipped_chase_cap"] = int(skipped_chase_cap)
        out_metrics["ambiguous_intraday_order_count"] = int(ambiguous_intraday_order_count)
        return out_metrics

    def evaluate_quality(
        self,
        df: pd.DataFrame,
        strategy_type: str,
        params: dict,
        initial_capital: float,
        base_metrics: dict,
        *,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage: float = 0.001,
        fill_mode: str = "close",
        num_trials: int = 1,
        min_trades: int = 10,
        min_t_stat: float = 2.0,
        min_sharpe: float | None = None,
        max_drawdown_limit: float | None = None,
        oos_ratio: float = 0.30,
    ) -> dict:
        """回测防过拟合、未来函数核查与稳健统计检查。"""
        checks: list[dict] = []
        t_val = float(base_metrics.get("t_stat") or 0.0)
        nw_t_val = float(base_metrics.get("newey_west_t_stat") or t_val)
        raw_ret = base_metrics.get("_returns")
        dsr = (
            deflated_sharpe_ratio(
                float(base_metrics.get("sharpe_ratio") or 0.0),
                raw_ret - RISK_FREE_RATE / 252.0,
                num_trials=num_trials,
            )
            if raw_ret is not None and len(raw_ret) >= 10
            else 0.0
        )

        checks.append({
            "name": f"Newey-West HAC 稳健统计检验 (t >= {min_t_stat:.2f})",
            "passed": nw_t_val >= min_t_stat,
            "detail": f"NW t = {nw_t_val:.2f}（常规 t = {t_val:.2f}）",
        })
        if num_trials > 1:
            checks.append({
                "name": f"Deflated Sharpe 防多次试错校正 (trials={num_trials})",
                "passed": dsr >= 0.5,
                "detail": f"DSR = {dsr:.3f}",
            })
        tc = int(base_metrics.get("trade_count") or 0)
        checks.append({
            "name": f"成交样本充足 (>= {min_trades} 笔)",
            "passed": tc >= min_trades,
            "detail": f"共 {tc} 笔",
        })
        if min_sharpe is not None:
            sr = float(base_metrics.get("sharpe_ratio") or 0.0)
            checks.append({
                "name": f"夏普比率达标 (>= {min_sharpe:.2f})",
                "passed": sr >= min_sharpe,
                "detail": f"夏普 {sr:.2f}",
            })
        if max_drawdown_limit is not None:
            dd_pct = abs(float(base_metrics.get("max_drawdown") or 0.0))
            lim_pct = float(max_drawdown_limit) * 100.0
            checks.append({
                "name": f"最大回撤受控 (<= {lim_pct:.1f}%)",
                "passed": dd_pct <= lim_pct,
                "detail": f"最大回撤 {dd_pct:.2f}%",
            })

        # 未来函数三重核查：1) 截断重算；2) 逐根重绘 gone；3) 成交因果顺序
        trunc_res = check_truncation_no_lookahead(
            df, lambda sub_df: self._get_signals(sub_df, strategy_type, params)
        )
        checks.append({
            "name": "截断重算未来函数抽样核查",
            "passed": bool(trunc_res["passed"]),
            "detail": str(trunc_res["detail"]),
        })
        all_trades = list(base_metrics.get("_all_trades") or base_metrics.get("trades") or [])
        gone_res = check_signal_redraw_gone(
            df,
            lambda sub_df: self._get_signals(sub_df, strategy_type, params),
            trades=all_trades,
        )
        checks.append({
            "name": "结构/信号重绘统计核查 (gone=0)",
            "passed": bool(gone_res["passed"]),
            "detail": str(gone_res["detail"]),
        })
        causal_res = check_trade_causality(all_trades)
        checks.append({
            "name": "成交因果时序核查 (signal <= entry <= exit)",
            "passed": bool(causal_res["passed"]),
            "detail": str(causal_res["detail"]),
        })

        # 2x 成本压测
        stress = self._run_backtest(
            df, self._get_signals(df.copy(), strategy_type, params), initial_capital,
            commission_rate=commission_rate * 2, stamp_duty_rate=stamp_duty_rate,
            slippage=slippage * 2, fill_mode=fill_mode,
        )
        checks.append({
            "name": "翻倍佣金滑点压力测试",
            "passed": stress["total_return"] > 0,
            "detail": f"2x成本净收益 {stress['total_return']:.2f}% (夏普 {stress['sharpe_ratio']:.2f})",
        })

        # 样本内/外切分
        oos_sharpe = None
        clamped_oos = max(0.05, min(0.5, float(oos_ratio)))
        if len(df) >= 60:
            split = int(len(df) * (1.0 - clamped_oos))
            df_is = df.iloc[:split].copy()
            df_oos = df.iloc[split:].copy()
            m_is = self._run_backtest(
                df_is, self._get_signals(df_is.copy(), strategy_type, params), initial_capital,
                commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate,
                slippage=slippage, fill_mode=fill_mode,
            )
            m_oos = self._run_backtest(
                df_oos, self._get_signals(df_oos.copy(), strategy_type, params), initial_capital,
                commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate,
                slippage=slippage, fill_mode=fill_mode,
            )
            oos_sharpe = m_oos["sharpe_ratio"]
            oos_ok = m_oos["sharpe_ratio"] > 0 and (m_is["sharpe_ratio"] <= 0 or m_oos["sharpe_ratio"] >= 0.5 * m_is["sharpe_ratio"])
            checks.append({
                "name": f"样本外表现未明显衰减 ({round(clamped_oos * 100)}% OOS)",
                "passed": oos_ok,
                "detail": f"样本内夏普 {m_is['sharpe_ratio']:.2f} → 样本外 {oos_sharpe:.2f}",
            })

        # 随机置乱信号安慰剂检测
        rng = np.random.default_rng(42)
        orig_sig = self._get_signals(df.copy(), strategy_type, params)
        perm_sig = pd.Series(rng.permutation(orig_sig.to_numpy()), index=df.index)
        m_rand = self._run_backtest(
            df, perm_sig, initial_capital,
            commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate,
            slippage=slippage, fill_mode=fill_mode,
        )
        checks.append({
            "name": "跑赢随机信号安慰剂基线",
            "passed": base_metrics["sharpe_ratio"] > m_rand["sharpe_ratio"],
            "detail": f"策略夏普 {base_metrics['sharpe_ratio']:.2f} vs 随机 {m_rand['sharpe_ratio']:.2f}",
        })

        passed_all = all(c["passed"] for c in checks)
        failed_names = [c["name"] for c in checks if not c["passed"]]
        summary = "质量检查全部通过" if passed_all else ("未通过项：" + "；".join(failed_names))
        adj_mode = str(df.attrs.get("adjusted_mode") or "unknown")
        warnings: list[str] = []
        if adj_mode == "unadjusted_warning":
            warnings.append("缺少复权因子（adj_factor），当前回测按未复权价格运行，除权日可能存在跳空失真")
        return {
            "passed": passed_all,
            "adjusted_mode": adj_mode,
            "warnings": warnings,
            "skipped_chase_cap": int(base_metrics.get("skipped_chase_cap") or 0),
            "ambiguous_intraday_order_count": int(base_metrics.get("ambiguous_intraday_order_count") or 0),
            "newey_west_t_stat": nw_t_val,
            "deflated_sharpe": dsr,
            "num_trials": num_trials,
            "lookahead_passed": bool(trunc_res["passed"]) and bool(gone_res["passed"]) and bool(causal_res["passed"]),
            "gone_count": int(gone_res.get("gone_count") or 0),
            "gone_traded": int(gone_res.get("gone_traded") or 0),
            "oos_sharpe": oos_sharpe,
            "stress_return": stress["total_return"],
            "random_sharpe": m_rand["sharpe_ratio"],
            "summary": summary,
            "checks": checks,
        }

    # ------------------------------------------------------------------ #
    # 多标的组合回测核心（最大持仓 / 总敞口上限 / 仓位模式 / BH 校正）
    # ------------------------------------------------------------------ #

    @staticmethod
    def _calc_adv_slice(
        *,
        desired_notional: float,
        adv_yuan: float,
        max_adv_pct: float | None,
    ) -> tuple[float, float, float | None, float]:
        """计算 ADV 容量约束下当日可执行比例、额外冲击滑点(比例)与参与率(%)。"""
        if max_adv_pct is None or max_adv_pct <= 0 or adv_yuan <= 0 or desired_notional <= 0:
            part_pct = (desired_notional / adv_yuan * 100.0) if adv_yuan > 0 and desired_notional > 0 else None
            return 1.0, 0.0, part_pct, 0.0
        cap_yuan = max(adv_yuan * float(max_adv_pct), 1.0)
        frac = min(1.0, cap_yuan / desired_notional)
        exec_notional = desired_notional * frac
        part_pct = exec_notional / adv_yuan * 100.0
        ratio = desired_notional / adv_yuan
        impact_slip = min(0.005, 0.0005 * ratio) if frac < 1.0 - 1e-6 or ratio > 0.25 * float(max_adv_pct) else 0.0
        return frac, impact_slip, part_pct, impact_slip * 10000.0

    def _simulate_portfolio(
        self,
        dfs_by_code: dict[str, pd.DataFrame],
        signals_by_code: dict[str, pd.Series],
        initial_capital: float,
        *,
        max_positions: int = 10,
        max_total_exposure: float = 0.95,
        sizing_mode: str = "equal",
        hold_days: int | None = None,
        fill_mode: str = "next_open",
        stop_loss_pct: float | None = None,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage: float = 0.001,
        max_adv_pct: float | None = None,
        adv_lookback: int = 20,
    ) -> dict:
        """多标的组合向量化日频撮合（T+1，次日开盘/当日收盘，含涨跌停、停牌与可选 ADV 容量递延）。"""
        all_dates = sorted({d for df in dfs_by_code.values() if not df.empty for d in df.index})
        empty_cap = {
            "adv_enabled": bool(max_adv_pct is not None and max_adv_pct > 0),
            "max_adv_pct": max_adv_pct,
            "adv_lookback": adv_lookback,
            "deferred_order_count": 0,
            "deferred_buy_slices": 0,
            "deferred_sell_slices": 0,
            "avg_participation_pct": 0.0,
            "max_participation_pct": 0.0,
            "estimated_impact_cost_bps": 0.0,
        }
        if not all_dates:
            return self._summarize_metrics(pd.Series(dtype=np.float64), [], initial_capital) | {
                "avg_positions": 0.0,
                "avg_exposure_pct": 0.0,
                "per_stock_summary": [],
                "capacity_summary": empty_cap,
            }

        codes = [c for c, df in dfs_by_code.items() if not df.empty]
        n = len(all_dates)
        date_to_idx = {d: idx for idx, d in enumerate(all_dates)}
        lookback = max(5, int(adv_lookback or 20))

        # 对齐到统一交易日历矩阵，非交易/缺失日沿用前收盘维持估值
        aligned: dict[str, dict[str, np.ndarray]] = {}
        for code in codes:
            df = dfs_by_code[code]
            sig = signals_by_code.get(code, pd.Series(0.0, index=df.index)).reindex(df.index).fillna(0.0)
            has_bar = np.zeros(n, dtype=bool)
            opens = np.zeros(n, dtype=np.float64)
            highs = np.zeros(n, dtype=np.float64)
            lows = np.zeros(n, dtype=np.float64)
            closes = np.zeros(n, dtype=np.float64)
            vols = np.zeros(n, dtype=np.float64)
            turnover_yuan = np.zeros(n, dtype=np.float64)
            pcts = np.full(n, np.nan, dtype=np.float64)
            ups = np.full(n, np.nan, dtype=np.float64)
            downs = np.full(n, np.nan, dtype=np.float64)
            sigs = np.zeros(n, dtype=np.float64)

            for d, row in df.iterrows():
                k = date_to_idx[d]
                has_bar[k] = True
                opens[k] = float(row["open"] or row["close"] or 0.0)
                highs[k] = float(row["high"] or row["close"] or 0.0)
                lows[k] = float(row["low"] or row["close"] or 0.0)
                closes[k] = float(row["close"] or 0.0)
                vols[k] = float(row["vol"] or 0.0)
                amt_k = float(row["amount"] or 0.0) if "amount" in df.columns and pd.notna(row["amount"]) else 0.0
                turnover_yuan[k] = amt_k * 1000.0 if amt_k > 0 else closes[k] * vols[k] * 100.0
                pcts[k] = float(row["pct_chg"]) if "pct_chg" in df.columns and pd.notna(row["pct_chg"]) else np.nan
                ups[k] = float(row["up_limit"]) if "up_limit" in df.columns and pd.notna(row["up_limit"]) else np.nan
                downs[k] = float(row["down_limit"]) if "down_limit" in df.columns and pd.notna(row["down_limit"]) else np.nan
                sigs[k] = float(sig.loc[d])

            last_c = 0.0
            for k in range(n):
                if has_bar[k] and closes[k] > 0:
                    last_c = closes[k]
                elif last_c > 0:
                    closes[k] = last_c

            # 严格因果滞后波动率与滞后 ADV：第 i 日决策仅使用 <= i-1 历史窗口
            ret_series = np.zeros(n, dtype=np.float64)
            for k in range(1, n):
                if closes[k - 1] > 0 and closes[k] > 0:
                    ret_series[k] = closes[k] / closes[k - 1] - 1.0
            trailing_vol = np.full(n, 0.02, dtype=np.float64)
            adv_arr = np.zeros(n, dtype=np.float64)
            for k in range(1, n):
                hist_t = [turnover_yuan[j] for j in range(max(0, k - lookback), k) if has_bar[j] and turnover_yuan[j] > 0]
                if hist_t:
                    adv_arr[k] = float(np.mean(hist_t))
                elif has_bar[k] and turnover_yuan[k] > 0:
                    adv_arr[k] = turnover_yuan[k]
                if k >= 12:
                    win = ret_series[max(1, k - 60):k]
                    v = float(np.std(win, ddof=0))
                    if np.isfinite(v) and v > 0:
                        trailing_vol[k] = max(v, 0.004)

            aligned[code] = {
                "has_bar": has_bar, "open": opens, "high": highs, "low": lows,
                "close": closes, "vol": vols, "adv_yuan": adv_arr,
                "pct": pcts, "up": ups, "down": downs,
                "sig": sigs, "tvol": trailing_vol,
            }

        slot_cap = max(1, int(max_positions))
        max_exp = min(1.0, max(0.05, float(max_total_exposure)))
        base_slot_weight = max_exp / slot_cap

        # holdings[code] = {"weight": float, "entry_idx": int, "entry_px": float, "signal_date": str}
        holdings: dict[str, dict] = {}
        pending_buys: dict[str, dict] = {}
        pending_sells: set[str] = set()
        port_returns = np.zeros(n, dtype=np.float64)
        daily_pos_counts: list[int] = []
        daily_exposures: list[float] = []
        trades: list[dict] = []
        stock_contrib: dict[str, float] = {c: 0.0 for c in codes}
        stock_daily_ret: dict[str, list[float]] = {c: [] for c in codes}
        deferred_buy_slices = 0
        deferred_sell_slices = 0
        participation_pcts: list[float] = []
        impact_bps_list: list[float] = []
        cur_equity = float(initial_capital)

        for i in range(1, n):
            day_ret = 0.0
            exited_today: set[str] = set()
            entered_today: set[str] = set()

            # 1) 检查已有持仓是否平仓/到期/止损
            for code in list(holdings.keys()):
                st = aligned[code]
                h = holdings[code]
                if not st["has_bar"][i] or st["vol"][i] <= 0:
                    continue
                sig_prev = st["sig"][i - 1]
                prev_close = st["close"][i - 1] if st["close"][i - 1] > 0 else st["close"][i]
                exec_px = (st["open"][i] if fill_mode == "next_open" and st["open"][i] > 0 else st["close"][i])

                want_exit = (
                    code in pending_sells
                    or sig_prev < 0
                    or (hold_days is not None and hold_days > 0 and (i - h["entry_idx"]) >= hold_days)
                    or (stop_loss_pct is not None and h["entry_px"] > 0 and prev_close <= h["entry_px"] * (1.0 - stop_loss_pct))
                )
                if not want_exit:
                    continue

                blocked_dn = self._is_limit_blocked(
                    is_buy=False,
                    open_px=st["open"][i],
                    high_px=st["high"][i],
                    low_px=st["low"][i],
                    close_px=st["close"][i],
                    pct_chg=None if np.isnan(st["pct"][i]) else st["pct"][i],
                    up_limit=None if np.isnan(st["up"][i]) else st["up"][i],
                    down_limit=None if np.isnan(st["down"][i]) else st["down"][i],
                    slippage=slippage,
                    pre_close=prev_close,
                )
                if blocked_dn or exec_px <= 0:
                    continue

                desired_notional = max(cur_equity * h["weight"], 1.0)
                frac, impact_slip, part_pct, impact_bps = self._calc_adv_slice(
                    desired_notional=desired_notional,
                    adv_yuan=float(st["adv_yuan"][i]),
                    max_adv_pct=max_adv_pct,
                )
                if part_pct is not None:
                    participation_pcts.append(part_pct)
                if impact_bps > 0:
                    impact_bps_list.append(impact_bps)

                w = h["weight"] * frac
                notional = max(cur_equity * w, 1.0)
                sell_fee = calc_fee_rate(
                    notional, is_sell=True, commission_rate=commission_rate,
                    stamp_duty_rate=stamp_duty_rate, slippage=slippage + impact_slip,
                )
                buy_fee = calc_fee_rate(
                    notional, is_sell=False, commission_rate=commission_rate,
                    stamp_duty_rate=stamp_duty_rate, slippage=slippage,
                )
                seg_ret = (exec_px / prev_close - 1.0) - sell_fee if prev_close > 0 else -sell_fee
                day_ret += w * seg_ret
                stock_daily_ret[code].append(seg_ret)

                pnl_pct = ((exec_px - h["entry_px"]) / h["entry_px"] - (buy_fee + sell_fee)) * 100.0
                stock_contrib[code] += w * pnl_pct
                trade_rec = {
                    "ts_code": code,
                    "signal_date": h["signal_date"],
                    "entry": str(all_dates[h["entry_idx"]]),
                    "exit": str(all_dates[i]),
                    "entry_price": round(float(h["entry_px"]), 4),
                    "exit_price": round(float(exec_px), 4),
                    "weight_pct": round(w * 100.0, 2),
                    "pnl_pct": round(float(pnl_pct), 4),
                }
                if frac < 1.0 - 1e-6:
                    trade_rec["adv_deferred"] = True
                    deferred_sell_slices += 1
                    h["weight"] -= w
                    pending_sells.add(code)
                else:
                    del holdings[code]
                    pending_sells.discard(code)
                    exited_today.add(code)
                trades.append(trade_rec)

            # 2) 继续持有仓位的当日收益（必须在开仓前累加，避免误计新仓位）
            for code, h in holdings.items():
                st = aligned[code]
                w = h["weight"]
                prev_close = st["close"][i - 1]
                if st["has_bar"][i] and prev_close > 0 and st["close"][i] > 0:
                    r_seg = st["close"][i] / prev_close - 1.0
                    day_ret += w * r_seg
                    stock_daily_ret[code].append(r_seg)

            def _execute_buy_slice(code: str, target_w: float, sig_date_str: str, *, ttl_left: int = 5) -> float:
                nonlocal day_ret, deferred_buy_slices
                if target_w <= 1e-5:
                    return 0.0
                st = aligned[code]
                if not st["has_bar"][i] or st["vol"][i] <= 0:
                    return 0.0
                blocked_up = self._is_limit_blocked(
                    is_buy=True,
                    open_px=st["open"][i],
                    high_px=st["high"][i],
                    low_px=st["low"][i],
                    close_px=st["close"][i],
                    pct_chg=None if np.isnan(st["pct"][i]) else st["pct"][i],
                    up_limit=None if np.isnan(st["up"][i]) else st["up"][i],
                    down_limit=None if np.isnan(st["down"][i]) else st["down"][i],
                    slippage=slippage,
                    pre_close=st["close"][i - 1] if st["close"][i - 1] > 0 else None,
                )
                exec_px = st["open"][i] if fill_mode == "next_open" and st["open"][i] > 0 else st["close"][i]
                if blocked_up or exec_px <= 0:
                    return 0.0

                desired_notional = max(cur_equity * target_w, 1.0)
                frac, impact_slip, part_pct, impact_bps = self._calc_adv_slice(
                    desired_notional=desired_notional,
                    adv_yuan=float(st["adv_yuan"][i]),
                    max_adv_pct=max_adv_pct,
                )
                if part_pct is not None:
                    participation_pcts.append(part_pct)
                if impact_bps > 0:
                    impact_bps_list.append(impact_bps)

                exec_w = target_w * frac
                if exec_w <= 1e-5:
                    return 0.0
                notional = max(cur_equity * exec_w, 1.0)
                buy_fee = calc_fee_rate(
                    notional, is_sell=False, commission_rate=commission_rate,
                    stamp_duty_rate=stamp_duty_rate, slippage=slippage + impact_slip,
                )
                intra_ret = (st["close"][i] / exec_px - 1.0) - buy_fee if fill_mode == "next_open" else -buy_fee
                day_ret += exec_w * intra_ret
                stock_daily_ret[code].append(intra_ret)
                if code in holdings:
                    old = holdings[code]
                    tot_w = old["weight"] + exec_w
                    old["entry_px"] = (old["entry_px"] * old["weight"] + exec_px * exec_w) / tot_w
                    old["weight"] = tot_w
                else:
                    holdings[code] = {
                        "weight": exec_w,
                        "entry_idx": i,
                        "entry_px": exec_px,
                        "signal_date": sig_date_str,
                    }
                entered_today.add(code)
                rem_w = target_w - exec_w
                if rem_w > 1e-4 and ttl_left > 0:
                    pending_buys[code] = {"rem_weight": rem_w, "signal_date": sig_date_str, "ttl": ttl_left}
                    deferred_buy_slices += 1
                else:
                    pending_buys.pop(code, None)
                return exec_w

            # 2.5) 优先执行前日因 ADV 容量递延的买单分片（信号翻空则撤销）
            if max_adv_pct is not None and max_adv_pct > 0 and pending_buys:
                for p_code in list(pending_buys.keys()):
                    pb = pending_buys[p_code]
                    if p_code in exited_today or aligned[p_code]["sig"][i - 1] < 0 or pb["ttl"] <= 0:
                        pending_buys.pop(p_code, None)
                        continue
                    used_now = sum(h["weight"] for h in holdings.values())
                    avail_now = max(0.0, max_exp - used_now)
                    if avail_now <= 1e-4:
                        break
                    if p_code not in holdings and len(holdings) >= slot_cap:
                        continue
                    req_w = min(pb["rem_weight"], avail_now)
                    _execute_buy_slice(p_code, req_w, pb["signal_date"], ttl_left=pb["ttl"] - 1)

            # 3) 检查可用槽位与敞口，择优买入新标的
            used_exp = sum(h["weight"] for h in holdings.values())
            avail_slots = max(0, slot_cap - len(holdings))
            avail_exp = max(0.0, max_exp - used_exp)

            if avail_slots > 0 and avail_exp > 1e-4:
                candidates: list[tuple[str, float, float]] = []
                for code in codes:
                    if code in holdings or code in exited_today:
                        continue
                    st = aligned[code]
                    if not st["has_bar"][i] or st["vol"][i] <= 0:
                        continue
                    sig_prev = st["sig"][i - 1]
                    if sig_prev <= 0:
                        continue
                    blocked_up = self._is_limit_blocked(
                        is_buy=True,
                        open_px=st["open"][i],
                        high_px=st["high"][i],
                        low_px=st["low"][i],
                        close_px=st["close"][i],
                        pct_chg=None if np.isnan(st["pct"][i]) else st["pct"][i],
                        up_limit=None if np.isnan(st["up"][i]) else st["up"][i],
                        down_limit=None if np.isnan(st["down"][i]) else st["down"][i],
                        slippage=slippage,
                        pre_close=st["close"][i - 1] if st["close"][i - 1] > 0 else None,
                    )
                    if blocked_up:
                        continue
                    exec_px = st["open"][i] if fill_mode == "next_open" and st["open"][i] > 0 else st["close"][i]
                    if exec_px > 0:
                        candidates.append((code, float(sig_prev), float(exec_px)))

                if candidates:
                    # score 按信号强弱倒序；inv_vol 按因果波动率由低到高；equal 按代码排序
                    if sizing_mode == "score":
                        candidates.sort(key=lambda x: (-x[1], x[0]))
                    elif sizing_mode == "inv_vol":
                        candidates.sort(key=lambda x: (aligned[x[0]]["tvol"][i], x[0]))
                    else:
                        candidates.sort(key=lambda x: (0, x[0]))
                    chosen = candidates[:avail_slots]
                    if sizing_mode == "score":
                        score_sum = sum(max(c[1], 1e-6) for c in chosen)
                        raw_weights = [avail_exp * max(c[1], 1e-6) / score_sum for c in chosen]
                        # 单标的权重不超过 2 倍等权上限，防极端集中
                        cap_w = min(avail_exp, max(base_slot_weight * 1.8, max_exp / max(1, min(slot_cap, 3))))
                        weights = [min(w, cap_w) for w in raw_weights]
                    elif sizing_mode == "inv_vol":
                        inv_vols = [1.0 / max(float(aligned[c[0]]["tvol"][i]), 0.004) for c in chosen]
                        iv_sum = sum(inv_vols) or 1.0
                        ips_cap = 0.20 if slot_cap >= 5 else min(avail_exp, max(0.20, max_exp / max(1, slot_cap)))
                        raw_weights = [avail_exp * iv / iv_sum for iv in inv_vols]
                        weights = [min(w, ips_cap) for w in raw_weights]
                    else:
                        each_w = min(base_slot_weight, avail_exp / len(chosen))
                        weights = [each_w] * len(chosen)

                    for (code, _sc, _px), w in zip(chosen, weights):
                        _execute_buy_slice(code, w, str(all_dates[i - 1]), ttl_left=5)

            port_returns[i] = day_ret
            cur_equity *= (1.0 + day_ret)
            daily_pos_counts.append(len(holdings))
            daily_exposures.append(sum(h["weight"] for h in holdings.values()) * 100.0)

        # 期末仍持仓按最后一日收盘价记结算明细
        for code, h in holdings.items():
            last_px = aligned[code]["close"][-1]
            if last_px > 0 and h["entry_px"] > 0:
                w = h["weight"]
                notional = max(cur_equity * w, 1.0)
                rt_fee = calc_fee_rate(
                    notional, is_sell=False, commission_rate=commission_rate,
                    stamp_duty_rate=stamp_duty_rate, slippage=slippage,
                ) + calc_fee_rate(
                    notional, is_sell=True, commission_rate=commission_rate,
                    stamp_duty_rate=stamp_duty_rate, slippage=slippage,
                )
                pnl_pct = ((last_px - h["entry_px"]) / h["entry_px"] - rt_fee) * 100.0
                stock_contrib[code] += w * pnl_pct
                trades.append({
                    "ts_code": code,
                    "signal_date": h["signal_date"],
                    "entry": str(all_dates[h["entry_idx"]]),
                    "exit": str(all_dates[-1]),
                    "entry_price": round(float(h["entry_px"]), 4),
                    "exit_price": round(float(last_px), 4),
                    "weight_pct": round(w * 100.0, 2),
                    "pnl_pct": round(float(pnl_pct), 4),
                })

        strat_ret_s = pd.Series(port_returns, index=all_dates)
        summary = self._summarize_metrics(strat_ret_s, trades, initial_capital)

        # 每只成分股归因 + BH FDR 校正
        raw_p_vals: list[float] = []
        per_stock_rows: list[dict] = []
        for code in codes:
            c_trades = [t for t in trades if t.get("ts_code") == code]
            wins = sum(1 for t in c_trades if t["pnl_pct"] > 0)
            wr = (wins / len(c_trades) * 100.0) if c_trades else 0.0
            r_arr = np.asarray(stock_daily_ret[code], dtype=np.float64)
            nw_c = newey_west_t_stat(r_arr) if len(r_arr) >= 5 else 0.0
            p_val = two_sided_p_from_t(nw_c) if len(r_arr) >= 5 else 1.0
            raw_p_vals.append(p_val)
            per_stock_rows.append({
                "ts_code": code,
                "trade_count": len(c_trades),
                "win_rate": round(wr, 2),
                "contribution_pct": round(float(stock_contrib[code]), 2),
                "nw_t_stat": nw_c,
                "p_value": round(p_val, 4),
            })
        bh = benjamini_hochberg(raw_p_vals, alpha=0.05)
        for row, q_val, passed_bh in zip(per_stock_rows, bh["q_values"], bh["rejected"]):
            row["q_value"] = q_val
            row["bh_significant"] = passed_bh
        per_stock_rows.sort(key=lambda r: r["contribution_pct"], reverse=True)

        summary["avg_positions"] = round(float(np.mean(daily_pos_counts)), 2) if daily_pos_counts else 0.0
        summary["avg_exposure_pct"] = round(float(np.mean(daily_exposures)), 2) if daily_exposures else 0.0
        summary["per_stock_summary"] = per_stock_rows
        summary["bh_summary"] = bh
        summary["capacity_summary"] = {
            "adv_enabled": bool(max_adv_pct is not None and max_adv_pct > 0),
            "max_adv_pct": max_adv_pct,
            "adv_lookback": lookback,
            "deferred_order_count": deferred_buy_slices + deferred_sell_slices,
            "deferred_buy_slices": deferred_buy_slices,
            "deferred_sell_slices": deferred_sell_slices,
            "avg_participation_pct": round(float(np.mean(participation_pcts)), 4) if participation_pcts else 0.0,
            "max_participation_pct": round(float(np.max(participation_pcts)), 4) if participation_pcts else 0.0,
            "estimated_impact_cost_bps": round(float(np.mean(impact_bps_list)), 2) if impact_bps_list else 0.0,
        }
        return summary

    @staticmethod
    def _build_multi_factor_signals(
        dfs_by_code: dict[str, pd.DataFrame],
        factors: list[dict],
        *,
        rebalance_days: int = 5,
        top_n: int = 3,
    ) -> dict[str, pd.Series]:
        """基于纯本地开源因子生成横截面打分 Top-N 定期调仓信号（严格因果零前视）。"""
        from app.services.alpha_factors import ALPHA_FACTOR_MAP, compute_alpha_factors_df, winsorize_mad_zscore

        codes = [c for c, df in dfs_by_code.items() if not df.empty]
        signals_by_code: dict[str, pd.Series] = {
            c: pd.Series(0.0, index=dfs_by_code[c].index, dtype=np.float64)
            for c in codes
        }
        valid_factors = [
            (str(f["factor_key"]), float(f.get("weight", 1.0)))
            for f in factors
            if str(f.get("factor_key") or "") in ALPHA_FACTOR_MAP and abs(float(f.get("weight", 0.0))) > 1e-9
        ]
        if len(codes) < 2 or not valid_factors:
            return signals_by_code

        alpha_by_code = {c: compute_alpha_factors_df(dfs_by_code[c]) for c in codes}
        all_dates = sorted({d for df in dfs_by_code.values() if not df.empty for d in df.index})
        if len(all_dates) < 12:
            return signals_by_code

        warmup = min(20, max(5, len(all_dates) // 5))
        step = max(1, int(rebalance_days))
        k_top = max(1, min(int(top_n), len(codes)))

        for idx in range(warmup, len(all_dates), step):
            d = all_dates[idx]
            tradable: list[str] = []
            for c in codes:
                df_c = dfs_by_code[c]
                if d in df_c.index and float(df_c.loc[d, "vol"] or 0.0) > 0 and float(df_c.loc[d, "close"] or 0.0) > 0:
                    tradable.append(c)
            if len(tradable) < 2:
                continue

            comp = pd.Series(0.0, index=tradable, dtype=np.float64)
            weight_sum = pd.Series(0.0, index=tradable, dtype=np.float64)
            for fkey, fw in valid_factors:
                raw_vals = pd.Series(
                    {
                        c: float(alpha_by_code[c].loc[d, fkey])
                        if d in alpha_by_code[c].index and fkey in alpha_by_code[c].columns
                        else np.nan
                        for c in tradable
                    },
                    dtype=np.float64,
                )
                z = winsorize_mad_zscore(raw_vals)
                ok_mask = z.notna()
                if ok_mask.any():
                    comp.loc[ok_mask] += fw * z.loc[ok_mask]
                    weight_sum.loc[ok_mask] += abs(fw)

            scored = comp[weight_sum > 0] / weight_sum[weight_sum > 0]
            if scored.empty:
                continue

            ranked = sorted(scored.items(), key=lambda item: (-float(item[1]), item[0]))
            target_set = {c for c, _ in ranked[:k_top]}
            for c, sc in ranked:
                if c in target_set:
                    signals_by_code[c].loc[d] = max(float(sc) + 10.0, 1.0)
                else:
                    signals_by_code[c].loc[d] = -1.0

        return signals_by_code

    def evaluate_portfolio_quality(
        self,
        dfs_by_code: dict[str, pd.DataFrame],
        strategy_type: str,
        params: dict,
        initial_capital: float,
        base_metrics: dict,
        *,
        max_positions: int = 10,
        max_total_exposure: float = 0.95,
        sizing_mode: str = "equal",
        hold_days: int | None = None,
        fill_mode: str = "next_open",
        stop_loss_pct: float | None = None,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage: float = 0.001,
        num_trials: int = 1,
        min_trades: int = 10,
        min_t_stat: float = 2.0,
        min_sharpe: float | None = None,
        max_drawdown_limit: float | None = None,
        oos_ratio: float = 0.30,
    ) -> dict:
        """组合回测质量检查：Newey-West t / DSR / 抽样截断重算 / 2x成本 / OOS / 安慰剂。"""
        return self._evaluate_portfolio_quality_with_builder(
            dfs_by_code,
            build_signals_fn=lambda subset: {c: self._get_signals(df.copy(), strategy_type, params) for c, df in subset.items()},
            per_stock_trunc_fn=lambda sub_df: self._get_signals(sub_df, strategy_type, params),
            initial_capital=initial_capital,
            base_metrics=base_metrics,
            max_positions=max_positions,
            max_total_exposure=max_total_exposure,
            sizing_mode=sizing_mode,
            hold_days=hold_days,
            fill_mode=fill_mode,
            stop_loss_pct=stop_loss_pct,
            commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate,
            slippage=slippage,
            num_trials=num_trials,
            min_trades=min_trades,
            min_t_stat=min_t_stat,
            min_sharpe=min_sharpe,
            max_drawdown_limit=max_drawdown_limit,
            oos_ratio=oos_ratio,
        )

    def _evaluate_portfolio_quality_with_builder(
        self,
        dfs_by_code: dict[str, pd.DataFrame],
        *,
        build_signals_fn,
        per_stock_trunc_fn,
        initial_capital: float,
        base_metrics: dict,
        max_positions: int = 10,
        max_total_exposure: float = 0.95,
        sizing_mode: str = "equal",
        hold_days: int | None = None,
        fill_mode: str = "next_open",
        stop_loss_pct: float | None = None,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage: float = 0.001,
        num_trials: int = 1,
        min_trades: int = 10,
        min_t_stat: float = 2.0,
        min_sharpe: float | None = None,
        max_drawdown_limit: float | None = None,
        oos_ratio: float = 0.30,
    ) -> dict:
        checks: list[dict] = []
        nw_t = float(base_metrics.get("newey_west_t_stat") or 0.0)
        t_val = float(base_metrics.get("t_stat") or 0.0)
        raw_ret = base_metrics.get("_returns")
        dsr = (
            deflated_sharpe_ratio(
                float(base_metrics.get("sharpe_ratio") or 0.0),
                raw_ret - RISK_FREE_RATE / 252.0,
                num_trials=num_trials,
            )
            if raw_ret is not None and len(raw_ret) >= 10
            else 0.0
        )

        checks.append({
            "name": f"Newey-West HAC 稳健统计检验 (t >= {min_t_stat:.2f})",
            "passed": nw_t >= min_t_stat,
            "detail": f"NW t = {nw_t:.2f}（常规 t = {t_val:.2f}）",
        })
        checks.append({
            "name": f"Deflated Sharpe 防多次试错校正 (trials={num_trials})",
            "passed": dsr >= 0.5,
            "detail": f"DSR = {dsr:.3f}",
        })
        tc = int(base_metrics.get("trade_count") or 0)
        checks.append({
            "name": f"组合总成交样本充足 (>= {min_trades} 笔)",
            "passed": tc >= min_trades,
            "detail": f"共 {tc} 笔",
        })
        if min_sharpe is not None:
            sr = float(base_metrics.get("sharpe_ratio") or 0.0)
            checks.append({
                "name": f"组合夏普比率达标 (>= {min_sharpe:.2f})",
                "passed": sr >= min_sharpe,
                "detail": f"夏普 {sr:.2f}",
            })
        if max_drawdown_limit is not None:
            dd_pct = abs(float(base_metrics.get("max_drawdown") or 0.0))
            lim_pct = float(max_drawdown_limit) * 100.0
            checks.append({
                "name": f"组合最大回撤受控 (<= {lim_pct:.1f}%)",
                "passed": dd_pct <= lim_pct,
                "detail": f"最大回撤 {dd_pct:.2f}%",
            })

        # 抽样代表性成分股（最多前 3 只）做截断重算未来函数核查
        sample_codes = [c for c, df in dfs_by_code.items() if len(df) >= 30][:3]
        trunc_passed = True
        trunc_details: list[str] = []
        for c in sample_codes:
            tr = check_truncation_no_lookahead(dfs_by_code[c], per_stock_trunc_fn)
            if not tr["passed"]:
                trunc_passed = False
                trunc_details.append(f"{c}: {tr['detail']}")
        checks.append({
            "name": "组合抽样截断重算未来函数核查",
            "passed": trunc_passed,
            "detail": (
                f"已核查 {len(sample_codes)} 只成分股历史截点，无信号漂移"
                if trunc_passed else "；".join(trunc_details[:2])
            ),
        })

        all_trades = list(base_metrics.get("_all_trades") or base_metrics.get("trades") or [])
        gone_total = 0
        gone_traded_total = 0
        gone_details: list[str] = []
        for c in sample_codes:
            c_trades = [t for t in all_trades if t.get("ts_code") == c]
            gr = check_signal_redraw_gone(dfs_by_code[c], per_stock_trunc_fn, trades=c_trades)
            gone_total += int(gr.get("gone_count") or 0)
            gone_traded_total += int(gr.get("gone_traded") or 0)
            if not gr["passed"]:
                gone_details.append(f"{c}: {gr['detail']}")
        gone_passed = gone_total == 0 and gone_traded_total == 0
        checks.append({
            "name": "组合信号重绘统计核查 (gone=0)",
            "passed": gone_passed,
            "detail": (
                f"已核查 {len(sample_codes)} 只成分股因果重放，gone=0"
                if gone_passed else "；".join(gone_details[:2])
            ),
        })

        causal_res = check_trade_causality(all_trades)
        checks.append({
            "name": "成交因果时序核查 (signal <= entry <= exit)",
            "passed": bool(causal_res["passed"]),
            "detail": str(causal_res["detail"]),
        })

        # 2x 成本压测
        signals_by_code = build_signals_fn(dfs_by_code)
        stress = self._simulate_portfolio(
            dfs_by_code,
            signals_by_code,
            initial_capital,
            max_positions=max_positions,
            max_total_exposure=max_total_exposure,
            sizing_mode=sizing_mode,
            hold_days=hold_days,
            fill_mode=fill_mode,
            stop_loss_pct=stop_loss_pct,
            commission_rate=commission_rate * 2,
            stamp_duty_rate=stamp_duty_rate,
            slippage=slippage * 2,
        )
        checks.append({
            "name": "翻倍佣金滑点压力测试",
            "passed": stress["total_return"] > 0,
            "detail": f"2x成本净收益 {stress['total_return']:.2f}% (夏普 {stress['sharpe_ratio']:.2f})",
        })

        # 样本外切分（按公共时间轴切分）
        all_dates = sorted({d for df in dfs_by_code.values() if not df.empty for d in df.index})
        oos_sharpe = None
        clamped_oos = max(0.05, min(0.5, float(oos_ratio)))
        if len(all_dates) >= 60:
            cut_date = all_dates[int(len(all_dates) * (1.0 - clamped_oos))]
            dfs_is = {c: df[df.index < cut_date].copy() for c, df in dfs_by_code.items() if not df[df.index < cut_date].empty}
            dfs_oos = {c: df[df.index >= cut_date].copy() for c, df in dfs_by_code.items() if not df[df.index >= cut_date].empty}
            sig_is = build_signals_fn(dfs_is) if dfs_is else {}
            sig_oos = build_signals_fn(dfs_oos) if dfs_oos else {}
            m_is = self._simulate_portfolio(
                dfs_is, sig_is, initial_capital,
                max_positions=max_positions, max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode, hold_days=hold_days, fill_mode=fill_mode, stop_loss_pct=stop_loss_pct,
                commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate, slippage=slippage,
            )
            m_oos = self._simulate_portfolio(
                dfs_oos, sig_oos, initial_capital,
                max_positions=max_positions, max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode, hold_days=hold_days, fill_mode=fill_mode, stop_loss_pct=stop_loss_pct,
                commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate, slippage=slippage,
            )
            oos_sharpe = m_oos["sharpe_ratio"]
            oos_ok = oos_sharpe > 0 and (m_is["sharpe_ratio"] <= 0 or oos_sharpe >= 0.5 * m_is["sharpe_ratio"])
            checks.append({
                "name": f"样本外表现未明显衰减 ({round(clamped_oos * 100)}% OOS)",
                "passed": oos_ok,
                "detail": f"样本内夏普 {m_is['sharpe_ratio']:.2f} → 样本外 {oos_sharpe:.2f}",
            })

        # 随机置乱安慰剂基线
        rng = np.random.default_rng(42)
        perm_signals = {
            c: pd.Series(rng.permutation(s.to_numpy()), index=s.index)
            for c, s in signals_by_code.items()
        }
        m_rand = self._simulate_portfolio(
            dfs_by_code, perm_signals, initial_capital,
            max_positions=max_positions, max_total_exposure=max_total_exposure,
            sizing_mode=sizing_mode, hold_days=hold_days, fill_mode=fill_mode, stop_loss_pct=stop_loss_pct,
            commission_rate=commission_rate, stamp_duty_rate=stamp_duty_rate, slippage=slippage,
        )
        checks.append({
            "name": "跑赢随机信号安慰剂基线",
            "passed": base_metrics["sharpe_ratio"] > m_rand["sharpe_ratio"],
            "detail": f"组合夏普 {base_metrics['sharpe_ratio']:.2f} vs 随机 {m_rand['sharpe_ratio']:.2f}",
        })

        bh_info = base_metrics.get("bh_summary") or {}
        max_single_w = max((float(t.get("weight_pct") or 0.0) for t in (base_metrics.get("_all_trades") or base_metrics.get("trades") or [])), default=0.0)
        dd_abs = abs(float(base_metrics.get("max_drawdown") or 0.0))
        ips_summary = {
            "sizing_mode": sizing_mode,
            "max_single_weight_pct": round(max_single_w, 2),
            "single_cap_within_20pct": max_single_w <= 20.05,
            "max_drawdown_pct": round(dd_abs, 2),
            "drawdown_within_15pct": dd_abs <= 15.0,
            "avg_positions": base_metrics.get("avg_positions", 0.0),
            "avg_exposure_pct": base_metrics.get("avg_exposure_pct", 0.0),
        }
        passed_all = all(c["passed"] for c in checks)
        failed_names = [c["name"] for c in checks if not c["passed"]]
        summary = "质量检查全部通过" if passed_all else ("未通过项：" + "；".join(failed_names))
        return {
            "passed": passed_all,
            "newey_west_t_stat": nw_t,
            "deflated_sharpe": dsr,
            "num_trials": num_trials,
            "bh_passed_count": int(bh_info.get("passed_count", 0)),
            "bh_total": int(bh_info.get("m", len(dfs_by_code))),
            "lookahead_passed": trunc_passed and gone_passed and bool(causal_res["passed"]),
            "gone_count": gone_total,
            "gone_traded": gone_traded_total,
            "oos_sharpe": oos_sharpe,
            "stress_return": stress["total_return"],
            "random_sharpe": m_rand["sharpe_ratio"],
            "ips_summary": ips_summary,
            "summary": summary,
            "checks": checks,
        }

    # ------------------------------------------------------------------ #
    # 公共入口
    # ------------------------------------------------------------------ #

    @staticmethod
    async def _resolve_strategy_params(db: AsyncSession, strategy: Strategy) -> dict:
        params = dict(strategy.params or {})
        if strategy.strategy_type == "custom" and params.get("custom_signal_id") and not params.get("conditions"):
            from app.models.strategy import CustomSignal

            cs_row = (
                await db.execute(select(CustomSignal).where(CustomSignal.id == int(params["custom_signal_id"])))
            ).scalar_one_or_none()
            if not cs_row:
                raise ValueError(f"绑定的自定义信号 #{params['custom_signal_id']} 已删除或不存在，请重新编辑绑定")
            params["conditions"] = cs_row.conditions or []
            params["logic"] = cs_row.logic or "AND"
            if cs_row.sell_conditions and not params.get("sell_conditions"):
                params["sell_conditions"] = cs_row.sell_conditions
        return params

    async def run(self, db: AsyncSession, task_id: int) -> BacktestResult:
        stmt = select(BacktestTask).where(BacktestTask.id == task_id)
        task = (await db.execute(stmt)).scalar_one_or_none()
        if not task:
            raise ValueError(f"BacktestTask {task_id} not found")

        strategy = (await db.execute(
            select(Strategy).where(Strategy.id == task.strategy_id)
        )).scalar_one_or_none()
        if not strategy:
            raise ValueError(f"Strategy {task.strategy_id} not found")

        task.status = "running"
        await db.commit()

        try:
            from app.services.system_rules import load_risk_config, load_strategy_config

            scfg = await load_strategy_config(db)
            rcfg = await load_risk_config(db)
            adj_mode = str(scfg.get("adjust_mode", "qfq"))
            df = await self._load_price(db, task.ts_code, task.start_date, task.end_date, adjust_mode=adj_mode)
            if df.empty:
                raise ValueError(f"{task.ts_code} 无价格数据，请先同步日线")

            params = await self._resolve_strategy_params(db, strategy)
            prev_cnt = (
                await db.execute(select(func.count(ResearchLog.id)).where(ResearchLog.strategy_id == strategy.id))
            ).scalar() or 0
            num_trials = int(prev_cnt) + 1

            fill_mode = str(params.get("fill_mode") or scfg.get("fill_mode") or "next_open")
            comm_rate = float(params.get("commission_rate", scfg.get("commission_rate", 0.00025)))
            duty_rate = float(params.get("stamp_duty_rate", scfg.get("stamp_duty_rate", 0.0005)))
            slip_rate = float(params.get("slippage", scfg.get("slippage", 0.001)))
            min_comm = float(scfg.get("min_commission", MIN_COMMISSION_YUAN))
            stop_loss_pct = (
                float(params["stop_loss_pct"])
                if params.get("stop_loss_pct") is not None
                else (float(rcfg["default_stop_loss_pct"]) if params.get("use_global_risk_cap") else None)
            )
            chase_cap_sr = (
                float(params["chase_cap_space_risk"])
                if params.get("chase_cap_space_risk") is not None
                else float(rcfg["min_space_risk_ratio"]) if params.get("use_global_risk_cap") else None
            )
            risk_budget_pct = (
                float(params["risk_budget_pct"])
                if params.get("risk_budget_pct") is not None
                else (float(rcfg["risk_budget_pct"]) if params.get("use_global_risk_cap") else None)
            )
            signals = self._get_signals(df, strategy.strategy_type, params)
            metrics = self._run_backtest(
                df,
                signals,
                float(task.initial_capital),
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                fill_mode=fill_mode,
                stop_loss_pct=stop_loss_pct,
                chase_cap_space_risk=chase_cap_sr,
                risk_budget_pct=risk_budget_pct,
            )
            quality = self.evaluate_quality(
                df,
                strategy.strategy_type,
                params,
                float(task.initial_capital),
                metrics,
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                fill_mode=fill_mode,
                num_trials=num_trials,
                min_trades=int(scfg.get("min_trades", 30)),
                min_t_stat=float(scfg.get("min_t_stat", 2.0)),
                min_sharpe=float(scfg.get("min_sharpe", 0.8)),
                max_drawdown_limit=float(scfg.get("max_drawdown_limit", 0.25)),
                oos_ratio=float(scfg.get("oos_ratio", 0.20)),
            )
            snapshot = {
                "mode": "single",
                "strategy_type": strategy.strategy_type,
                "params": params,
                "fill_mode": fill_mode,
                "commission_rate": comm_rate,
                "min_commission_yuan": min_comm,
                "stamp_duty_rate": duty_rate,
                "transfer_fee_rate": float(scfg.get("transfer_fee_rate", TRANSFER_FEE_RATE)),
                "slippage": slip_rate,
                "risk_free_rate": RISK_FREE_RATE,
                "annual_days": 252,
                "adjust": scfg.get("adjust_mode", "qfq"),
                "stop_loss_pct": stop_loss_pct,
                "chase_cap_space_risk": chase_cap_sr,
                "risk_budget_pct": risk_budget_pct,
            }
            snapshot = await self._attach_frozen_snapshot(
                db,
                task_id=task_id,
                mode="single",
                dfs_by_code={task.ts_code: df},
                signals_by_code={task.ts_code: signals},
                snapshot=snapshot,
                metrics=metrics,
                initial_capital=float(task.initial_capital),
            )

            result = BacktestResult(
                task_id=task_id,
                total_return=Decimal(str(metrics["total_return"])),
                annual_return=Decimal(str(metrics["annual_return"])),
                sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                max_drawdown=Decimal(str(metrics["max_drawdown"])),
                win_rate=Decimal(str(metrics["win_rate"])),
                trade_count=metrics["trade_count"],
                profit_factor=Decimal(str(metrics["profit_factor"])),
                calmar_ratio=Decimal(str(metrics["calmar_ratio"])),
                t_stat=Decimal(str(metrics["t_stat"])),
                max_underwater_days=metrics["max_underwater_days"],
                equity_curve=metrics["equity_curve"],
                trades=metrics["trades"],
                config_snapshot=snapshot,
                quality_report=quality,
            )
            db.add(result)
            db.add(
                ResearchLog(
                    strategy_id=strategy.id,
                    task_id=task_id,
                    strategy_type=strategy.strategy_type,
                    ts_code=task.ts_code,
                    variant_index=num_trials,
                    params=params,
                    start_date=task.start_date,
                    end_date=task.end_date,
                    total_return=Decimal(str(metrics["total_return"])),
                    sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                    t_stat=Decimal(str(metrics["newey_west_t_stat"])),
                    oos_sharpe=Decimal(str(quality["oos_sharpe"])) if quality["oos_sharpe"] is not None else None,
                    passed_quality=bool(quality["passed"]),
                    conclusion=quality["summary"],
                )
            )
            task.status = "done"
            task.finished_at = datetime.utcnow()
            await db.commit()
            await db.refresh(result)
            logger.info("[backtest] task %d done: return=%.2f%% sharpe=%.2f",
                        task_id, metrics["total_return"], metrics["sharpe_ratio"])
            return result

        except Exception as exc:
            task.status = "failed"
            task.error_msg = str(exc)
            task.finished_at = datetime.utcnow()
            await db.commit()
            raise

    @staticmethod
    async def _attach_frozen_snapshot(
        db: AsyncSession,
        *,
        task_id: int,
        mode: str,
        dfs_by_code: dict[str, pd.DataFrame],
        signals_by_code: dict[str, pd.Series],
        snapshot: dict,
        metrics: dict,
        initial_capital: float,
    ) -> dict:
        from app.services.backtest_snapshot import build_frozen_snapshot, persist_task_snapshot

        snap_cfg = {**snapshot, "initial_capital": float(initial_capital)}
        snap_hash, snap_payload = build_frozen_snapshot(
            mode=mode,
            dfs_by_code=dfs_by_code,
            signals_by_code=signals_by_code,
            config=snap_cfg,
            expected_metrics=metrics,
        )
        out_snap = {**snapshot, "snapshot_hash": snap_hash}
        try:
            await persist_task_snapshot(
                db, task_id=task_id, mode=mode, snapshot_hash=snap_hash, payload=snap_payload
            )
        except Exception as exc:
            logger.debug("[backtest] persist snapshot skipped: %s", exc)
        return out_snap

    async def run_portfolio(
        self,
        db: AsyncSession,
        *,
        strategy_id: int,
        ts_codes: list[str],
        start_date: date,
        end_date: date,
        initial_capital: float = 1_000_000.0,
        max_positions: int = 10,
        max_total_exposure: float = 0.95,
        sizing_mode: str = "equal",
        hold_days: int | None = None,
        max_adv_pct: float | None = None,
        adv_lookback: int = 20,
    ) -> tuple[BacktestTask, BacktestResult]:
        """执行多标的组合回测并持久化任务、结果、归因与研究日志。"""
        from app.services.stock_analysis.research_tools import normalize_ts_code

        clean_codes: list[str] = []
        for raw in ts_codes:
            c = normalize_ts_code(raw)
            if c and c not in clean_codes:
                clean_codes.append(c)
        if len(clean_codes) < 2:
            raise ValueError("组合回测至少需要 2 只标的")
        clean_codes = clean_codes[:20]

        strategy = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
        if not strategy:
            raise ValueError(f"策略 {strategy_id} 不存在")

        task = BacktestTask(
            strategy_id=strategy_id,
            ts_code=f"PORTFOLIO:{len(clean_codes)}",
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal(str(initial_capital)),
            status="running",
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)

        try:
            from app.services.system_rules import load_risk_config, load_strategy_config

            scfg = await load_strategy_config(db)
            rcfg = await load_risk_config(db)
            adj_mode = str(scfg.get("adjust_mode", "qfq"))

            dfs_by_code: dict[str, pd.DataFrame] = {}
            missing_codes: list[str] = []
            for code in clean_codes:
                df = await self._load_price(db, code, start_date, end_date, adjust_mode=adj_mode)
                if df.empty:
                    missing_codes.append(code)
                else:
                    dfs_by_code[code] = df

            if len(dfs_by_code) < 2:
                raise ValueError(f"可用标的行情不足 2 只（缺失：{', '.join(missing_codes)}）")

            params = await self._resolve_strategy_params(db, strategy)
            prev_cnt = (
                await db.execute(select(func.count(ResearchLog.id)).where(ResearchLog.strategy_id == strategy.id))
            ).scalar() or 0
            num_trials = int(prev_cnt) + 1

            fill_mode = str(params.get("fill_mode") or scfg.get("fill_mode") or "next_open")
            comm_rate = float(params.get("commission_rate", scfg.get("commission_rate", 0.00025)))
            duty_rate = float(params.get("stamp_duty_rate", scfg.get("stamp_duty_rate", 0.0005)))
            slip_rate = float(params.get("slippage", scfg.get("slippage", 0.001)))
            min_comm = float(scfg.get("min_commission", MIN_COMMISSION_YUAN))
            stop_loss_pct = (
                float(params["stop_loss_pct"])
                if params.get("stop_loss_pct") is not None
                else (float(rcfg["default_stop_loss_pct"]) if params.get("use_global_risk_cap") else None)
            )
            signals_by_code = {
                c: self._get_signals(df.copy(), strategy.strategy_type, params)
                for c, df in dfs_by_code.items()
            }
            metrics = self._simulate_portfolio(
                dfs_by_code,
                signals_by_code,
                initial_capital,
                max_positions=max_positions,
                max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode,
                hold_days=hold_days,
                fill_mode=fill_mode,
                stop_loss_pct=stop_loss_pct,
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                max_adv_pct=max_adv_pct,
                adv_lookback=adv_lookback,
            )
            quality = self.evaluate_portfolio_quality(
                dfs_by_code,
                strategy.strategy_type,
                params,
                initial_capital,
                metrics,
                max_positions=max_positions,
                max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode,
                hold_days=hold_days,
                fill_mode=fill_mode,
                stop_loss_pct=stop_loss_pct,
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                num_trials=num_trials,
                min_trades=int(scfg.get("min_trades", 30)),
                min_t_stat=float(scfg.get("min_t_stat", 2.0)),
                min_sharpe=float(scfg.get("min_sharpe", 0.8)),
                max_drawdown_limit=float(scfg.get("max_drawdown_limit", 0.25)),
                oos_ratio=float(scfg.get("oos_ratio", 0.20)),
            )
            quality["avg_positions"] = metrics["avg_positions"]
            quality["avg_exposure_pct"] = metrics["avg_exposure_pct"]
            quality["per_stock_summary"] = metrics["per_stock_summary"]
            quality["missing_codes"] = missing_codes
            quality["capacity_summary"] = metrics.get("capacity_summary")

            snapshot = {
                "mode": "portfolio",
                "universe": list(dfs_by_code.keys()),
                "missing_codes": missing_codes,
                "max_positions": max_positions,
                "max_total_exposure": max_total_exposure,
                "sizing_mode": sizing_mode,
                "hold_days": hold_days,
                "max_adv_pct": max_adv_pct,
                "adv_lookback": adv_lookback,
                "capacity_summary": metrics.get("capacity_summary"),
                "strategy_type": strategy.strategy_type,
                "params": params,
                "fill_mode": fill_mode,
                "commission_rate": comm_rate,
                "min_commission_yuan": min_comm,
                "stamp_duty_rate": duty_rate,
                "transfer_fee_rate": float(scfg.get("transfer_fee_rate", TRANSFER_FEE_RATE)),
                "slippage": slip_rate,
                "risk_free_rate": RISK_FREE_RATE,
                "annual_days": 252,
                "adjust": adj_mode,
                "stop_loss_pct": stop_loss_pct,
            }
            snapshot = await self._attach_frozen_snapshot(
                db,
                task_id=task.id,
                mode="portfolio",
                dfs_by_code=dfs_by_code,
                signals_by_code=signals_by_code,
                snapshot=snapshot,
                metrics=metrics,
                initial_capital=initial_capital,
            )

            result = BacktestResult(
                task_id=task.id,
                total_return=Decimal(str(metrics["total_return"])),
                annual_return=Decimal(str(metrics["annual_return"])),
                sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                max_drawdown=Decimal(str(metrics["max_drawdown"])),
                win_rate=Decimal(str(metrics["win_rate"])),
                trade_count=metrics["trade_count"],
                profit_factor=Decimal(str(metrics["profit_factor"])),
                calmar_ratio=Decimal(str(metrics["calmar_ratio"])),
                t_stat=Decimal(str(metrics["newey_west_t_stat"])),
                max_underwater_days=metrics["max_underwater_days"],
                equity_curve=metrics["equity_curve"],
                trades=metrics["trades"],
                config_snapshot=snapshot,
                quality_report=quality,
            )
            db.add(result)
            db.add(
                ResearchLog(
                    strategy_id=strategy.id,
                    task_id=task.id,
                    strategy_type=strategy.strategy_type,
                    ts_code=task.ts_code,
                    variant_index=num_trials,
                    params={**params, "universe": list(dfs_by_code.keys()), "sizing_mode": sizing_mode},
                    start_date=start_date,
                    end_date=end_date,
                    total_return=Decimal(str(metrics["total_return"])),
                    sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                    t_stat=Decimal(str(metrics["newey_west_t_stat"])),
                    oos_sharpe=Decimal(str(quality["oos_sharpe"])) if quality["oos_sharpe"] is not None else None,
                    passed_quality=bool(quality["passed"]),
                    conclusion=quality["summary"],
                )
            )
            task.status = "done"
            task.finished_at = datetime.utcnow()
            await db.commit()
            await db.refresh(task)
            await db.refresh(result)
            return task, result
        except Exception as exc:
            task.status = "failed"
            task.error_msg = str(exc)
            task.finished_at = datetime.utcnow()
            await db.commit()
            raise

    async def run_factor_portfolio(
        self,
        db: AsyncSession,
        *,
        ts_codes: list[str],
        factors: list[dict],
        start_date: date,
        end_date: date,
        strategy_id: int | None = None,
        initial_capital: float = 1_000_000.0,
        rebalance_days: int = 5,
        top_n: int = 3,
        max_total_exposure: float = 0.95,
        sizing_mode: str = "equal",
        max_adv_pct: float | None = None,
        adv_lookback: int = 20,
    ) -> tuple[BacktestTask, BacktestResult]:
        """执行纯本地开源多因子横截面打分 Top-N 定期调仓回测（含 ADV 容量递延与 SHA-256 冻结快照）。"""
        from app.services.alpha_factors import ALPHA_FACTOR_MAP, compute_alpha_factors_df
        from app.services.stock_analysis.research_tools import normalize_ts_code
        from app.services.system_rules import load_risk_config, load_strategy_config

        clean_codes: list[str] = []
        for raw in ts_codes:
            c = normalize_ts_code(raw)
            if c and c not in clean_codes:
                clean_codes.append(c)
        if len(clean_codes) < 3:
            raise ValueError("多因子轮动至少需要 3 只候选标的")
        clean_codes = clean_codes[:50]

        clean_factors = [
            {"factor_key": str(f["factor_key"]), "weight": float(f.get("weight", 1.0))}
            for f in factors
            if str(f.get("factor_key") or "") in ALPHA_FACTOR_MAP and abs(float(f.get("weight", 0.0))) > 1e-9
        ]
        if not clean_factors:
            raise ValueError("请至少选择 1 个有效开源因子且权重不为 0")

        if strategy_id is not None:
            strategy = (await db.execute(select(Strategy).where(Strategy.id == strategy_id))).scalar_one_or_none()
            if not strategy:
                raise ValueError(f"策略 {strategy_id} 不存在")
        else:
            strategy = (await db.execute(
                select(Strategy).where(Strategy.name == "开源多因子轮动研究")
            )).scalar_one_or_none()
            if not strategy:
                strategy = Strategy(
                    name="开源多因子轮动研究",
                    strategy_type="multi_factor",
                    description="纯本地 Alpha101 & 开源风格因子 MAD 去极值标准化 Top-N 定期轮动",
                    params={"factors": clean_factors, "rebalance_days": rebalance_days, "top_n": top_n},
                )
                db.add(strategy)
                await db.commit()
                await db.refresh(strategy)

        task = BacktestTask(
            strategy_id=strategy.id,
            ts_code=f"MF:{len(clean_codes)}->{top_n}",
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal(str(initial_capital)),
            status="running",
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)

        try:
            scfg = await load_strategy_config(db)
            rcfg = await load_risk_config(db)
            adj_mode = str(scfg.get("adjust_mode", "qfq"))

            dfs_by_code: dict[str, pd.DataFrame] = {}
            missing_codes: list[str] = []
            for code in clean_codes:
                df = await self._load_price(db, code, start_date, end_date, adjust_mode=adj_mode)
                if df.empty:
                    missing_codes.append(code)
                else:
                    dfs_by_code[code] = df

            if len(dfs_by_code) < 3:
                raise ValueError(f"可用标的行情不足 3 只（缺失：{', '.join(missing_codes)}）")

            prev_cnt = (
                await db.execute(select(func.count(ResearchLog.id)).where(ResearchLog.strategy_id == strategy.id))
            ).scalar() or 0
            num_trials = int(prev_cnt) + 1

            fill_mode = str(scfg.get("fill_mode") or "next_open")
            comm_rate = float(scfg.get("commission_rate", 0.00025))
            duty_rate = float(scfg.get("stamp_duty_rate", 0.0005))
            slip_rate = float(scfg.get("slippage", 0.001))
            min_comm = float(scfg.get("min_commission", MIN_COMMISSION_YUAN))
            stop_loss_pct = float(rcfg["default_stop_loss_pct"]) if rcfg.get("default_stop_loss_pct") is not None else None

            eff_top_n = max(1, min(int(top_n), len(dfs_by_code)))
            signals_by_code = self._build_multi_factor_signals(
                dfs_by_code,
                clean_factors,
                rebalance_days=rebalance_days,
                top_n=eff_top_n,
            )
            metrics = self._simulate_portfolio(
                dfs_by_code,
                signals_by_code,
                initial_capital,
                max_positions=eff_top_n,
                max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode,
                hold_days=None,
                fill_mode=fill_mode,
                stop_loss_pct=stop_loss_pct,
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                max_adv_pct=max_adv_pct,
                adv_lookback=adv_lookback,
            )

            fkeys = [f["factor_key"] for f in clean_factors]
            quality = self._evaluate_portfolio_quality_with_builder(
                dfs_by_code,
                build_signals_fn=lambda subset: self._build_multi_factor_signals(
                    subset, clean_factors, rebalance_days=rebalance_days, top_n=min(eff_top_n, len(subset)),
                ),
                per_stock_trunc_fn=lambda sub_df: compute_alpha_factors_df(sub_df)[fkeys].fillna(0.0).sum(axis=1),
                initial_capital=initial_capital,
                base_metrics=metrics,
                max_positions=eff_top_n,
                max_total_exposure=max_total_exposure,
                sizing_mode=sizing_mode,
                hold_days=None,
                fill_mode=fill_mode,
                stop_loss_pct=stop_loss_pct,
                commission_rate=comm_rate,
                stamp_duty_rate=duty_rate,
                slippage=slip_rate,
                num_trials=num_trials,
                min_trades=int(scfg.get("min_trades", 15)),
                min_t_stat=float(scfg.get("min_t_stat", 2.0)),
                min_sharpe=float(scfg.get("min_sharpe", 0.8)),
                max_drawdown_limit=float(scfg.get("max_drawdown_limit", 0.25)),
                oos_ratio=float(scfg.get("oos_ratio", 0.20)),
            )
            quality["avg_positions"] = metrics["avg_positions"]
            quality["avg_exposure_pct"] = metrics["avg_exposure_pct"]
            quality["per_stock_summary"] = metrics["per_stock_summary"]
            quality["missing_codes"] = missing_codes
            quality["capacity_summary"] = metrics.get("capacity_summary")

            params_snap = {
                "factors": clean_factors,
                "rebalance_days": rebalance_days,
                "top_n": eff_top_n,
                "sizing_mode": sizing_mode,
                "max_total_exposure": max_total_exposure,
            }
            snapshot = {
                "mode": "multi_factor",
                "universe": list(dfs_by_code.keys()),
                "missing_codes": missing_codes,
                "max_positions": eff_top_n,
                "max_total_exposure": max_total_exposure,
                "sizing_mode": sizing_mode,
                "max_adv_pct": max_adv_pct,
                "adv_lookback": adv_lookback,
                "capacity_summary": metrics.get("capacity_summary"),
                "strategy_type": "multi_factor",
                "params": params_snap,
                "fill_mode": fill_mode,
                "commission_rate": comm_rate,
                "min_commission_yuan": min_comm,
                "stamp_duty_rate": duty_rate,
                "transfer_fee_rate": float(scfg.get("transfer_fee_rate", TRANSFER_FEE_RATE)),
                "slippage": slip_rate,
                "risk_free_rate": RISK_FREE_RATE,
                "annual_days": 252,
                "adjust": adj_mode,
                "stop_loss_pct": stop_loss_pct,
            }
            snapshot = await self._attach_frozen_snapshot(
                db,
                task_id=task.id,
                mode="multi_factor",
                dfs_by_code=dfs_by_code,
                signals_by_code=signals_by_code,
                snapshot=snapshot,
                metrics=metrics,
                initial_capital=initial_capital,
            )

            result = BacktestResult(
                task_id=task.id,
                total_return=Decimal(str(metrics["total_return"])),
                annual_return=Decimal(str(metrics["annual_return"])),
                sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                max_drawdown=Decimal(str(metrics["max_drawdown"])),
                win_rate=Decimal(str(metrics["win_rate"])),
                trade_count=metrics["trade_count"],
                profit_factor=Decimal(str(metrics["profit_factor"])),
                calmar_ratio=Decimal(str(metrics["calmar_ratio"])),
                t_stat=Decimal(str(metrics["newey_west_t_stat"])),
                max_underwater_days=metrics["max_underwater_days"],
                equity_curve=metrics["equity_curve"],
                trades=metrics["trades"],
                config_snapshot=snapshot,
                quality_report=quality,
            )
            db.add(result)
            db.add(
                ResearchLog(
                    strategy_id=strategy.id,
                    task_id=task.id,
                    strategy_type="multi_factor",
                    ts_code=task.ts_code,
                    variant_index=num_trials,
                    params={**params_snap, "universe": list(dfs_by_code.keys())},
                    start_date=start_date,
                    end_date=end_date,
                    total_return=Decimal(str(metrics["total_return"])),
                    sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
                    t_stat=Decimal(str(metrics["newey_west_t_stat"])),
                    oos_sharpe=Decimal(str(quality["oos_sharpe"])) if quality["oos_sharpe"] is not None else None,
                    passed_quality=bool(quality["passed"]),
                    conclusion=quality["summary"],
                )
            )
            task.status = "done"
            task.finished_at = datetime.utcnow()
            await db.commit()
            await db.refresh(task)
            await db.refresh(result)
            return task, result
        except Exception as exc:
            task.status = "failed"
            task.error_msg = str(exc)
            task.finished_at = datetime.utcnow()
            await db.commit()
            raise
