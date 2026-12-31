"""组合回测、Newey-West t 值、BH 校正、DSR 与截断重算未来函数核查测试。"""
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.services import backtest_stats as bs
from app.services.backtest_service import BacktestEngine


def _make_ohlcv(n: int = 120, seed: int = 7, drift: float = 0.0012) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
    rets = drift + rng.normal(0.0, 0.015, size=n)
    closes = 100.0 * np.cumprod(1.0 + rets)
    opens = closes * (1.0 + rng.normal(0.0, 0.003, size=n))
    highs = np.maximum(opens, closes) * 1.01
    lows = np.minimum(opens, closes) * 0.99
    vols = np.full(n, 100000.0)
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "vol": vols, "pct_chg": rets * 100.0},
        index=dates,
    )


class BacktestStatsTest(unittest.TestCase):
    def test_newey_west_penalizes_autocorrelated_series(self):
        rng = np.random.default_rng(1)
        iid = 0.002 + rng.normal(0, 0.01, size=250)
        nw_iid = bs.newey_west_t_stat(iid)
        naive_iid = float(np.mean(iid) / (np.std(iid, ddof=1) / np.sqrt(len(iid))))
        self.assertGreater(nw_iid, 0)
        self.assertLess(abs(nw_iid - naive_iid), 1.0)

        # 构造强正自相关收益序列（AR(1) rho=0.8），NW t 应明显低于普通 t
        ar = np.zeros(250)
        for i in range(1, 250):
            ar[i] = 0.8 * ar[i - 1] + rng.normal(0, 0.01)
        ar += 0.003
        naive_ar = float(np.mean(ar) / (np.std(ar, ddof=1) / np.sqrt(len(ar))))
        nw_ar = bs.newey_west_t_stat(ar)
        self.assertLess(nw_ar, naive_ar)

    def test_benjamini_hochberg_exact(self):
        res = bs.benjamini_hochberg([0.01, 0.04, 0.03, 0.20], alpha=0.05)
        self.assertEqual(res["q_values"], [0.04, 0.053333, 0.053333, 0.2])
        self.assertEqual(res["rejected"], [True, False, False, False])
        self.assertEqual(res["passed_count"], 1)

    def test_deflated_sharpe_decreases_with_trials(self):
        rng = np.random.default_rng(3)
        r = 0.001 + rng.normal(0, 0.015, size=252)
        dsr1 = bs.deflated_sharpe_ratio(1.5, r, num_trials=1)
        dsr20 = bs.deflated_sharpe_ratio(1.5, r, num_trials=20)
        dsr100 = bs.deflated_sharpe_ratio(1.5, r, num_trials=100)
        self.assertGreater(dsr1, dsr20)
        self.assertGreater(dsr20, dsr100)
        self.assertTrue(0.0 <= dsr100 <= dsr1 <= 1.0)

    def test_truncation_check_catches_lookahead_and_passes_causal(self):
        df = _make_ohlcv(100)
        eng = BacktestEngine()
        ok_res = bs.check_truncation_no_lookahead(
            df, lambda sub: eng._signals_ma_cross(sub, {"fast": 5, "slow": 20})
        )
        self.assertTrue(ok_res["passed"])

        # 未来函数示例：使用全序列收盘均值判定买入，截断后均值改变导致历史信号漂移
        leaky_res = bs.check_truncation_no_lookahead(
            df,
            lambda sub: pd.Series((sub["close"] > sub["close"].mean()).astype(int), index=sub.index),
        )
        self.assertFalse(leaky_res["passed"])

    def test_trade_causality_guard(self):
        ok_c = bs.check_trade_causality([{"signal_date": "2026-01-01", "entry": "2026-01-02", "exit": "2026-01-05"}])
        self.assertTrue(ok_c["passed"])
        bad_c = bs.check_trade_causality([{"signal_date": "2026-01-06", "entry": "2026-01-02", "exit": "2026-01-05"}])
        self.assertFalse(bad_c["passed"])


class PortfolioBacktestEngineTest(unittest.TestCase):
    def test_portfolio_simulation_respects_exposure_and_caps(self):
        eng = BacktestEngine()
        dfs = {
            "600519.SH": _make_ohlcv(120, seed=11, drift=0.002),
            "000858.SZ": _make_ohlcv(120, seed=22, drift=0.0015),
            "300750.SZ": _make_ohlcv(120, seed=33, drift=0.001),
        }
        sigs = {c: eng._get_signals(df.copy(), "ma_cross", {"fast": 5, "slow": 15}) for c, df in dfs.items()}

        res = eng._simulate_portfolio(
            dfs,
            sigs,
            1_000_000.0,
            max_positions=2,
            max_total_exposure=0.80,
            sizing_mode="equal",
            hold_days=5,
            fill_mode="next_open",
        )
        self.assertGreater(res["trade_count"], 0)
        self.assertLessEqual(res["avg_positions"], 2.0)
        self.assertLessEqual(res["avg_exposure_pct"], 80.01)
        self.assertEqual(len(res["per_stock_summary"]), 3)
        self.assertTrue(all("q_value" in row for row in res["per_stock_summary"]))

        qual = eng.evaluate_portfolio_quality(
            dfs,
            "ma_cross",
            {"fast": 5, "slow": 15},
            1_000_000.0,
            res,
            max_positions=2,
            max_total_exposure=0.80,
            hold_days=5,
            num_trials=3,
        )
        self.assertTrue(qual["lookahead_passed"])
        self.assertIn("bh_passed_count", qual)
        self.assertIn("deflated_sharpe", qual)

    def test_portfolio_blocks_suspended_bars(self):
        eng = BacktestEngine()
        df1 = _make_ohlcv(40, seed=5)
        df2 = _make_ohlcv(40, seed=6)
        df1["vol"] = 0.0  # 全程停牌
        sig1 = pd.Series(1.0, index=df1.index)
        sig2 = pd.Series(1.0, index=df2.index)
        res = eng._simulate_portfolio(
            {"600519.SH": df1, "000858.SZ": df2},
            {"600519.SH": sig1, "000858.SZ": sig2},
            1_000_000.0,
        )
        traded_codes = {t["ts_code"] for t in res["_all_trades"]}
        self.assertNotIn("600519.SH", traded_codes)
        self.assertIn("000858.SZ", traded_codes)


class PortfolioRouterTest(unittest.TestCase):
    def setUp(self):
        async def _dummy_db():
            yield MagicMock()

        app.dependency_overrides[get_db] = _dummy_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_active=True, is_superuser=True
        )
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_portfolio_endpoint_validation_and_success(self):
        bad = self.client.post(
            "/api/v1/backtest/portfolio",
            json={
                "strategy_id": 1,
                "ts_codes": ["600519.SH"],
                "start_date": "2025-01-01",
                "end_date": "2026-12-18",
            },
        )
        self.assertEqual(bad.json()["code"], 422)

        fake_task = SimpleNamespace(
            id=77,
            strategy_id=1,
            ts_code="PORTFOLIO:2",
            start_date=date(2025, 1, 1),
            end_date=date(2026, 12, 18),
            initial_capital=1_000_000.0,
            status="done",
            error_msg=None,
            created_at=pd.Timestamp("2026-12-20 20:00:00").to_pydatetime(),
            finished_at=pd.Timestamp("2026-12-20 20:00:01").to_pydatetime(),
        )
        with patch("app.routers.backtest._engine.run_portfolio", new=AsyncMock(return_value=(fake_task, None))):
            ok_resp = self.client.post(
                "/api/v1/backtest/portfolio",
                json={
                    "strategy_id": 1,
                    "ts_codes": ["600519.SH", "000858.SZ"],
                    "start_date": "2025-01-01",
                    "end_date": "2026-12-18",
                    "max_positions": 10,
                    "max_total_exposure": 0.95,
                    "sizing_mode": "equal",
                },
            )
        self.assertEqual(ok_resp.json()["code"], 200)
        self.assertEqual(ok_resp.json()["data"]["ts_code"], "PORTFOLIO:2")

    def test_inv_vol_sizing_and_new_trend_signals_no_lookahead(self):
        from app.services.custom_signal_service import evaluate_backtest_custom_signals

        df = _make_ohlcv(220, seed=19, drift=0.002)
        eng = BacktestEngine()
        conds = [
            {"field": "close", "op": "gt", "right_field": "donchian_high_20"},
            {"field": "adx14", "op": "gt", "value": 15},
            {"field": "boll_width_120_pctile", "op": "lte", "value": 100},
        ]
        trunc = bs.check_truncation_no_lookahead(
            df, lambda sub: evaluate_backtest_custom_signals(sub, {"conditions": conds})
        )
        self.assertTrue(trunc["passed"], trunc["detail"])

        dfs = {
            "600519.SH": _make_ohlcv(120, seed=11, drift=0.002),
            "000858.SZ": _make_ohlcv(120, seed=22, drift=0.0015),
            "300750.SZ": _make_ohlcv(120, seed=33, drift=0.001),
            "002594.SZ": _make_ohlcv(120, seed=44, drift=0.0012),
            "601318.SH": _make_ohlcv(120, seed=55, drift=0.0008),
        }
        sigs = {c: pd.Series(1.0, index=d.index) for c, d in dfs.items()}
        res = eng._simulate_portfolio(
            dfs, sigs, 1_000_000.0,
            max_positions=5, max_total_exposure=0.90, sizing_mode="inv_vol", hold_days=5,
        )
        self.assertGreater(res["trade_count"], 0)
        self.assertTrue(all(float(t["weight_pct"]) <= 20.05 for t in res["_all_trades"]))
        qual = eng.evaluate_portfolio_quality(
            dfs, "ma_cross", {"fast": 5, "slow": 15}, 1_000_000.0, res,
            max_positions=5, sizing_mode="inv_vol", hold_days=5,
        )
        self.assertTrue(qual["ips_summary"]["single_cap_within_20pct"])


if __name__ == "__main__":
    unittest.main()
