"""回测防偷看 4 项变异探针、开盘滑点涨跌停口径与 gone 信号重绘统计回归测试"""
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.services.backtest_service import BacktestEngine
from app.services.backtest_stats import check_signal_redraw_gone, check_truncation_no_lookahead


def _make_probe_df(n: int = 120) -> pd.DataFrame:
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
    x = np.arange(n, dtype=np.float64)
    close = 10.0 + 0.04 * x + np.sin(x * 0.25) * 1.1
    open_ = close * (1.0 - 0.002 * np.cos(x * 0.4))
    high = np.maximum(open_, close) + 0.25
    low = np.minimum(open_, close) - 0.25
    vol = np.full(n, 20000.0)
    pct_chg = np.r_[0.0, np.diff(close) / close[:-1] * 100.0]
    return pd.DataFrame({
        "date": dates,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "pct_chg": pct_chg,
        "vol": vol,
    }).set_index("date")


class BacktestMutationProbesTest(unittest.TestCase):
    def test_probe_1_future_peek_extreme_caught_by_truncation_and_gone(self):
        """探针1：故意偷看未来极值收盘的变异信号必须被截断重算与 gone 重绘同时拦截。"""
        df = _make_probe_df(120)
        engine = BacktestEngine()

        def leaky_future_peak_signal(sub: pd.DataFrame) -> pd.Series:
            # 变异探针：偷看全样本未来分位数极值（早中期行情在截断时看似高位买点，后期新高出现后历史信号全部翻空）
            thresh = float(sub["close"].quantile(0.45))
            sig = pd.Series(-1, index=sub.index)
            sig[sub["close"] >= thresh] = 1
            return sig

        sig_partial = leaky_future_peak_signal(df.iloc[:60])
        metrics = engine._run_backtest(df.iloc[:60], sig_partial, 1_000_000.0, fill_mode="next_open")
        trunc = check_truncation_no_lookahead(df, leaky_future_peak_signal)
        gone = check_signal_redraw_gone(df, leaky_future_peak_signal, trades=metrics["_all_trades"])

        self.assertFalse(trunc["passed"])
        self.assertFalse(gone["passed"])
        self.assertGreater(gone["gone_count"], 0)
        self.assertGreater(gone["gone_traded"], 0)

    def test_probe_2_causal_vs_rewriting_next_open_signals(self):
        """探针2：正常因果策略 gone=0；终版重绘变异信号在次根开盘成交明细发生实质改变且 gone_traded>0。"""
        df = _make_probe_df(120)
        engine = BacktestEngine()

        causal_sig = engine._get_signals(df.copy(), "ma_cross", {"fast": 5, "slow": 20})
        m_causal = engine._run_backtest(df, causal_sig, 1_000_000.0, fill_mode="next_open")
        g_causal = check_signal_redraw_gone(
            df,
            lambda sub: engine._get_signals(sub, "ma_cross", {"fast": 5, "slow": 20}),
            trades=m_causal["_all_trades"],
        )
        self.assertTrue(g_causal["passed"], g_causal["detail"])
        self.assertEqual(g_causal["gone_count"], 0)
        self.assertEqual(g_causal["gone_traded"], 0)

        # 变异探针：早期截断 (<90 根) 时在第 25~35 根发出买入(1)，后期 (>=90 根) 改写撤销为卖出(-1)
        def rewriting_signal(sub: pd.DataFrame) -> pd.Series:
            base = pd.Series(-1, index=sub.index)
            if len(sub) < 90:
                base.iloc[25:35] = 1
            elif len(sub) >= 90:
                base.iloc[45:60] = 1
            return base

        m_partial = engine._run_backtest(df.iloc[:60], rewriting_signal(df.iloc[:60]), 1_000_000.0, fill_mode="next_open")
        m_rewritten = engine._run_backtest(df, rewriting_signal(df), 1_000_000.0, fill_mode="next_open")
        g_rewritten = check_signal_redraw_gone(df, rewriting_signal, trades=m_partial["_all_trades"])
        self.assertFalse(g_rewritten["passed"])
        self.assertGreater(g_rewritten["gone_count"], 0)
        self.assertGreater(g_rewritten["gone_traded"], 0)
        self.assertNotEqual(m_causal["total_return"], m_rewritten["total_return"])

    def test_probe_3_zero_fee_slippage_must_change_backtest_result(self):
        """探针3：零费率零滑点变异与 A 股真实费率滑点结果必须实质不同。"""
        df = _make_probe_df(120)
        engine = BacktestEngine()
        sig = engine._get_signals(df.copy(), "ma_cross", {"fast": 5, "slow": 20})

        m_real = engine._run_backtest(
            df, sig, 1_000_000.0,
            commission_rate=0.00025, stamp_duty_rate=0.0005, slippage=0.001, fill_mode="next_open",
        )
        m_zero = engine._run_backtest(
            df, sig, 1_000_000.0,
            commission_rate=0.0, stamp_duty_rate=0.0, slippage=0.0, fill_mode="next_open",
        )
        self.assertGreater(m_real["trade_count"], 0)
        self.assertGreater(m_zero["total_return"], m_real["total_return"])
        self.assertNotEqual(m_zero["trades"][0]["pnl_pct"], m_real["trades"][0]["pnl_pct"])

    def test_probe_4_same_bar_close_vs_next_open_and_open_slippage_limit_block(self):
        """探针4：确认当根收盘成交 vs 次根开盘成交明细必变；且开盘滑点触及涨跌停带准确挡单不依赖收盘。"""
        df = _make_probe_df(120)
        engine = BacktestEngine()
        sig = engine._get_signals(df.copy(), "ma_cross", {"fast": 5, "slow": 20})

        m_close = engine._run_backtest(df, sig, 1_000_000.0, fill_mode="close")
        m_open = engine._run_backtest(df, sig, 1_000_000.0, fill_mode="next_open")
        self.assertGreater(m_close["trade_count"], 0)
        self.assertGreater(m_open["trade_count"], 0)
        self.assertNotEqual(m_close["total_return"], m_open["total_return"])
        self.assertNotEqual(m_close["trades"][0]["entry_price"], m_open["trades"][0]["entry_price"])

        # 开盘滑点涨跌停口径验证：昨收 10.00（估算涨停 10.98），开盘 10.97 + 0.2% 滑点 >= 10.98 应挡单，即便当根低点曾打开
        blocked = BacktestEngine._is_limit_blocked(
            is_buy=True,
            open_px=10.97,
            high_px=10.98,
            low_px=10.50,
            close_px=10.60,
            pct_chg=None,
            up_limit=None,
            down_limit=None,
            slippage=0.002,
            pre_close=10.00,
        )
        self.assertTrue(blocked)

        # 正常低开（9.80）不挡单
        not_blocked = BacktestEngine._is_limit_blocked(
            is_buy=True,
            open_px=9.80,
            high_px=10.50,
            low_px=9.70,
            close_px=10.20,
            pct_chg=None,
            up_limit=None,
            down_limit=None,
            slippage=0.001,
            pre_close=10.00,
        )
        self.assertFalse(not_blocked)

        # 卖出：昨收 10.00（估算跌停 9.02），开盘 9.03 - 0.2% 滑点 <= 9.02 应挡单
        blocked_sell = BacktestEngine._is_limit_blocked(
            is_buy=False,
            open_px=9.03,
            high_px=9.40,
            low_px=9.02,
            close_px=9.10,
            pct_chg=None,
            up_limit=None,
            down_limit=None,
            slippage=0.002,
            pre_close=10.00,
        )
        self.assertTrue(blocked_sell)
