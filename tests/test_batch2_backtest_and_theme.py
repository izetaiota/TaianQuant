"""第二批单元测试：回测 A 股撮合与法定费率、过拟合检查、研究日志路由、题材等权指数"""
import unittest

import numpy as np
import pandas as pd

from app.main import app
from app.services.backtest_service import BacktestEngine, calc_fee_rate
from app.services.short_term_service import compute_theme_equal_weight_series


class TestBacktestUpgrades(unittest.TestCase):
    def setUp(self):
        self.engine = BacktestEngine()

    def test_statutory_min_commission_5_yuan(self):
        # 5000 元成交，按万3 应为 1.5 元，但受最低 5 元佣金约束 => 5 元 + 万0.1 过户费
        small_buy = calc_fee_rate(5000.0, is_sell=False, commission_rate=0.0003, stamp_duty_rate=0.0005, slippage=0.0)
        self.assertGreater(small_buy, 0.001)  # 5 / 5000 = 0.001
        large_sell = calc_fee_rate(1_000_000.0, is_sell=True, commission_rate=0.0003, stamp_duty_rate=0.0005, slippage=0.0)
        self.assertAlmostEqual(large_sell, 0.0003 + 0.0005 + 0.00001, places=6)

    def test_next_open_fill_mode_and_limit_block(self):
        idx = pd.date_range("2026-01-01", periods=5, freq="B")
        df = pd.DataFrame(
            {
                "open": [10.0, 10.0, 11.0, 11.0, 11.0],
                "high": [10.2, 10.6, 11.2, 11.2, 11.2],
                "low": [9.8, 9.9, 10.8, 10.8, 10.8],
                "close": [10.0, 10.5, 11.0, 11.0, 11.0],
                "vol": [1000.0] * 5,
            },
            index=idx,
        )
        # bar 0 收盘触发买信号 -> bar 1 开盘 10.0 买入；bar 1 收盘触发卖信号 -> bar 2 开盘 11.0 卖出
        signals = pd.Series([1, -1, 0, 0, 0], index=idx)
        res = self.engine._run_backtest(
            df, signals, 100000.0,
            commission_rate=0.0, stamp_duty_rate=0.0, slippage=0.0, fill_mode="next_open",
        )
        self.assertEqual(res["trade_count"], 1)
        self.assertAlmostEqual(res["trades"][0]["entry_price"], 10.0, places=4)
        self.assertAlmostEqual(res["trades"][0]["exit_price"], 11.0, places=4)
        self.assertAlmostEqual(res["total_return"], 10.0, places=2)

        # 若 bar 1 一字涨停开盘，买单应被拒绝
        df_limit = df.copy()
        df_limit["open"] = [10.0, 11.0, 11.0, 11.0, 11.0]
        df_limit["low"] = [9.8, 11.0, 10.8, 10.8, 10.8]
        df_limit["up_limit"] = [11.0, 11.0, 12.1, 12.1, 12.1]
        res2 = self.engine._run_backtest(
            df_limit, signals, 100000.0,
            commission_rate=0.0, stamp_duty_rate=0.0, slippage=0.0, fill_mode="next_open",
        )
        self.assertEqual(res2["trade_count"], 0)

    def test_quality_report_includes_oos_stress_and_random(self):
        rng = np.random.default_rng(7)
        n = 100
        idx = pd.date_range("2026-01-01", periods=n, freq="B")
        closes = 20.0 + np.cumsum(rng.normal(0.05, 0.3, n))
        df = pd.DataFrame(
            {
                "open": closes * 0.998,
                "high": closes * 1.01,
                "low": closes * 0.99,
                "close": closes,
                "vol": [1000.0] * n,
            },
            index=idx,
        )
        sig = self.engine._get_signals(df.copy(), "ma_cross", {"fast": 5, "slow": 20})
        metrics = self.engine._run_backtest(df, sig, 500000.0, fill_mode="next_open")
        self.assertIn("calmar_ratio", metrics)
        self.assertIn("t_stat", metrics)
        self.assertIn("max_underwater_days", metrics)

        q = self.engine.evaluate_quality(df, "ma_cross", {"fast": 5, "slow": 20}, 500000.0, metrics, fill_mode="next_open")
        names = [c["name"] for c in q["checks"]]
        self.assertTrue(any("样本外" in x for x in names))
        self.assertTrue(any("翻倍" in x for x in names))
        self.assertTrue(any("随机" in x for x in names))


class TestThemeEqualWeightIndex(unittest.TestCase):
    def test_chain_and_coverage_truncation(self):
        idx = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
        # 5 只成分股：前2天覆盖率 >= 80%，第3天仅 3/5=60% (<80%) 应从此截断（连带第4天也不再拼接）
        mat = pd.DataFrame(
            {
                "A": [0.10, 0.00, 0.05, 0.10],
                "B": [0.00, 0.10, np.nan, 0.10],
                "C": [0.00, 0.00, np.nan, 0.10],
                "D": [0.00, 0.00, 0.05, 0.10],
                "E": [0.00, np.nan, 0.05, 0.10],
            },
            index=idx,
        )
        res = compute_theme_equal_weight_series(mat, base=1000.0, min_coverage=0.80)
        self.assertTrue(res["truncated"])
        self.assertEqual(len(res["series"]), 2)
        # Day1 mean = +2% -> 1020.0; Day2 missing E counted as 0%, mean = +2% -> 1040.4
        self.assertAlmostEqual(res["series"][0]["index"], 1020.0, places=2)
        self.assertAlmostEqual(res["series"][1]["index"], 1040.4, places=2)

    def test_new_routes_registered(self):
        paths = {r.path for r in app.routes}
        self.assertIn("/api/v1/backtest/research-logs", paths)
        self.assertIn("/api/v1/short-term/theme-index", paths)


if __name__ == "__main__":
    unittest.main()
