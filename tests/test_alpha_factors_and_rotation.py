"""纯本地开源 Alpha101/风格因子引擎与多因子 Top-N 轮动回测单元测试"""
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.main import app
from app.services.alpha_factors import (
    ALPHA_FACTOR_META,
    compute_alpha_factors_df,
    compute_alpha_panel_dates,
    compute_alpha_panel_snapshot,
    winsorize_mad_zscore,
)
from app.services.backtest_service import BacktestEngine
from app.services.backtest_stats import check_trade_causality, check_truncation_no_lookahead
from app.services.custom_signal_service import SIGNAL_FIELDS, enrich_bars_dataframe
from app.services.factor_research_service import _eval_period_ic_and_spread


def _make_stock_df(seed: int, n: int = 120, scale: float = 10.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
    rets = rng.normal(0.001, 0.02, size=n)
    close = scale * np.cumprod(1.0 + rets)
    open_ = close * (1.0 + rng.normal(0.0, 0.006, size=n))
    high = np.maximum(open_, close) * (1.0 + np.abs(rng.normal(0.005, 0.004, size=n)))
    low = np.minimum(open_, close) * (1.0 - np.abs(rng.normal(0.005, 0.004, size=n)))
    vol = rng.uniform(5000.0, 30000.0, size=n)
    # Tushare 口径：vol 为手(100股)，amount 为千元 -> vwap = amount*10/vol
    amount = vol * close * 0.1
    return pd.DataFrame({
        "date": dates,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "pct_chg": np.r_[0.0, np.diff(close) / close[:-1] * 100.0],
        "vol": vol,
        "amount": amount,
    }).set_index("date")


class AlphaFactorsAndRotationTest(unittest.TestCase):
    def test_alpha_factors_registered_and_no_lookahead(self):
        for meta in ALPHA_FACTOR_META:
            self.assertIn(meta["key"], SIGNAL_FIELDS)

        df = _make_stock_df(7, n=120, scale=18.0)
        af = compute_alpha_factors_df(df)
        self.assertEqual(len(af), len(df))
        for meta in ALPHA_FACTOR_META:
            k = meta["key"]
            self.assertIn(k, af.columns)
            self.assertTrue(np.isfinite(af[k].iloc[-1]), f"{k} 末行不应为 NaN")

        enriched = enrich_bars_dataframe(df)
        self.assertAlmostEqual(float(enriched["mom_20"].iloc[-1]), float(af["mom_20"].iloc[-1]), places=6)

        trunc = check_truncation_no_lookahead(
            df,
            lambda sub: compute_alpha_factors_df(sub)[[m["key"] for m in ALPHA_FACTOR_META]].fillna(0.0).sum(axis=1),
        )
        self.assertTrue(trunc["passed"], trunc["detail"])

    def test_panel_snapshot_matches_single_stock_computation(self):
        frames = []
        singles = {}
        codes = ["000001.SZ", "600519.SH", "300750.SZ"]
        for i, c in enumerate(codes):
            df_c = _make_stock_df(100 + i, n=100, scale=15.0 * (i + 1))
            singles[c] = compute_alpha_factors_df(df_c)
            tmp = df_c.reset_index().rename(columns={"date": "trade_date"})
            tmp["ts_code"] = c
            frames.append(tmp)

        hist_df = pd.concat(frames, ignore_index=True)
        eval_d = hist_df["trade_date"].max()
        snap = compute_alpha_panel_snapshot(hist_df, eval_d).set_index("ts_code")
        self.assertEqual(len(snap), 3)
        for c in codes:
            for k in ("alpha_006", "alpha_012", "alpha_024", "alpha_033", "alpha_041", "alpha_053", "mom_20", "mom_60_10", "rev_5", "vol_20", "illiq_20", "turn_bias_20"):
                self.assertAlmostEqual(float(snap.loc[c, k]), float(singles[c].loc[eval_d, k]), places=6, msg=f"{c}.{k}")

    def test_winsorize_mad_zscore_handles_outliers_and_constants(self):
        s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 1000.0, np.nan])
        z = winsorize_mad_zscore(s)
        self.assertTrue(pd.isna(z.iloc[-1]))
        self.assertLess(float(z.iloc[5]), 3.5)
        self.assertAlmostEqual(float(z.dropna().mean()), 0.0, places=6)

        const_z = winsorize_mad_zscore(pd.Series([5.0, 5.0, 5.0, np.nan]))
        self.assertEqual(list(const_z.dropna()), [0.0, 0.0, 0.0])

    def test_multi_factor_rotation_signals_and_portfolio_simulation(self):
        universe = {f"60000{i}.SH": _make_stock_df(20 + i, n=120, scale=12.0 + i * 5) for i in range(5)}
        engine = BacktestEngine()
        factors = [
            {"factor_key": "alpha_006", "weight": 1.0},
            {"factor_key": "mom_60_10", "weight": 1.0},
            {"factor_key": "vol_20", "weight": -0.5},
        ]
        sigs = engine._build_multi_factor_signals(universe, factors, rebalance_days=5, top_n=2)
        self.assertEqual(set(sigs.keys()), set(universe.keys()))
        self.assertTrue(any((s > 0).any() for s in sigs.values()))

        metrics = engine._simulate_portfolio(
            universe,
            sigs,
            1_000_000.0,
            max_positions=2,
            max_total_exposure=0.95,
            sizing_mode="equal",
        )
        self.assertGreater(metrics["trade_count"], 0)
        self.assertGreater(len(metrics["equity_curve"]), 50)
        causality = check_trade_causality(metrics["_all_trades"])
        self.assertTrue(causality["passed"], causality["detail"])

    def test_multi_period_panel_and_quintile_spread(self):
        frames = []
        singles = {}
        codes = ["000001.SZ", "600519.SH", "300750.SZ"]
        for i, c in enumerate(codes):
            df_c = _make_stock_df(30 + i, n=100, scale=12.0 + i * 3)
            singles[c] = compute_alpha_factors_df(df_c)
            tmp = df_c.reset_index().rename(columns={"date": "trade_date"})
            tmp["ts_code"] = c
            frames.append(tmp)

        hist_df = pd.concat(frames, ignore_index=True)
        dates_all = sorted(hist_df["trade_date"].unique())
        eval_dates = [dates_all[-10], dates_all[-5], dates_all[-1]]
        panel = compute_alpha_panel_dates(hist_df, eval_dates).set_index(["ts_code", "trade_date"])
        self.assertEqual(len(panel), 9)
        for ed in eval_dates:
            self.assertAlmostEqual(
                float(panel.loc[("600519.SH", ed), "mom_20"]),
                float(singles["600519.SH"].loc[ed, "mom_20"]),
                places=6,
            )

        df_p = pd.DataFrame({
            "f_sig": np.arange(1, 51, dtype=float),
            "fwd_ret": np.linspace(-5.0, 10.0, 50),
        })
        ic, spread, cnt = _eval_period_ic_and_spread(df_p, "f_sig")
        self.assertEqual(cnt, 50)
        self.assertGreater(ic, 0.99)
        self.assertGreater(spread, 10.0)

    def test_factor_library_and_rotation_routes_registered(self):
        paths = {getattr(r, "path", "") for r in app.routes}
        self.assertIn("/api/v1/backtest/factor-library", paths)
        self.assertIn("/api/v1/backtest/factor-portfolio", paths)
        self.assertIn("/api/v1/backtest/factor-rank", paths)
