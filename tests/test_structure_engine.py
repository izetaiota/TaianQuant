"""因果价格结构引擎与自定义信号扩展字段测试（含零未来函数截断核查）。"""
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.services.backtest_stats import check_truncation_no_lookahead
from app.services.custom_signal_service import (
    SIGNAL_FIELDS,
    enrich_bars_dataframe,
    evaluate_signal_series,
    validate_conditions,
)
from app.services.structure_engine import (
    analyze_stock_structure,
    compute_peer_norm_series,
    compute_structure_series,
)


def _make_box_and_breakout_df(n: int = 80) -> pd.DataFrame:
    """构造带双测试箱体（~18..20）、向上突破、跳空缺口与前期更远阻力（~22）的日线序列。"""
    rng = np.random.default_rng(7)
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
    close = np.full(n, 19.0, dtype=np.float64)
    # 先构造 22.0 前高区（bar 4..10），再落入 18.0..20.0 平台两次测试（bar 14..55），随后突破（bar 60..79）
    wave = [
        19.2, 20.1, 21.3, 21.9, 22.4, 21.8, 20.9, 19.8, 18.9, 18.4,
        18.2, 18.8, 19.4, 19.9, 20.05, 19.5, 18.6, 18.1, 18.0, 18.7,
        19.3, 19.8, 20.12, 19.6, 18.7, 18.2, 18.05, 18.6, 19.2, 19.7,
        19.95, 19.4, 18.9, 18.5, 18.8, 19.3, 19.7, 20.08, 19.6, 19.1,
    ]
    for idx, val in enumerate(wave):
        close[idx] = val
    for idx in range(len(wave), 60):
        close[idx] = 19.0 + 0.5 * np.sin((idx - 40) * 0.6)
    for idx in range(60, n):
        close[idx] = 20.2 + (idx - 60) * 0.08 + rng.uniform(-0.05, 0.05)

    open_ = np.roll(close, 1)
    open_[0] = close[0] - 0.1
    high = np.maximum(open_, close) + 0.15
    low = np.minimum(open_, close) - 0.15
    vol = np.full(n, 40000.0)
    vol[60:] = 95000.0
    return pd.DataFrame({
        "date": dates,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "vol": vol,
        "amount": vol * close * 0.1,
    })


class StructureEngineTest(unittest.TestCase):
    def test_zero_lookahead_truncation_invariance(self):
        """验证任意截断点下 compute_structure_series 历史输出严格零前视。"""
        df = _make_box_and_breakout_df(80)
        full = compute_structure_series(df)
        check_cols = (
            "close_in_range", "gap_open_fade", "struct_r_upper", "struct_r_lower",
            "struct_s_lower", "thrust_low", "last_rebound_high", "space_risk_ratio",
            "structure_state",
        )
        for cut in (35, 50, 65):
            sub = compute_structure_series(df.iloc[:cut].copy())
            for col in check_cols:
                a = full[col].iloc[:cut].reset_index(drop=True)
                b = sub[col].iloc[:cut].reset_index(drop=True)
                if a.dtype == object:
                    self.assertEqual(list(a), list(b), msg=f"{col} 截断至 {cut} 出现差异")
                else:
                    np.testing.assert_allclose(a.to_numpy(dtype=np.float64), b.to_numpy(dtype=np.float64), equal_nan=True)

        # 同时使用回测框架统一截断检验函数校验自定义结构突破信号
        conds = validate_conditions([
            {"field": "close", "op": "gt", "right_field": "struct_r_upper"},
            {"field": "close_in_range", "op": "gte", "value": 50},
        ])
        trunc = check_truncation_no_lookahead(
            df,
            lambda sub_df: evaluate_signal_series(sub_df, conds).astype(int),
        )
        self.assertTrue(trunc["passed"], msg=trunc["detail"])

    def test_zero_span_and_gap_open_fade_edge_cases(self):
        """H == L 一字涨跌停时 close_in_range 为 NaN（不除零崩溃），假阴线能被精确识别。"""
        dates = [date(2026, 2, 1) + timedelta(days=i) for i in range(6)]
        df = pd.DataFrame({
            "date": dates,
            "open": [10.0, 11.0, 11.0, 12.6, 12.0, 12.0],
            "high": [10.0, 11.0, 11.5, 13.0, 12.4, 12.5],
            "low": [10.0, 11.0, 10.5, 11.95, 11.8, 11.7],
            # bar 1: H == L 一字板；bar 3: 昨收11.2, 高开12.6, 最低11.95, 收12.0 (>11.2但<12.6, CIR=4.76%)
            "close": [10.0, 11.0, 11.2, 12.0, 12.3, 12.4],
            "vol": [1000, 500, 2000, 5000, 3000, 3200],
        })
        res = compute_structure_series(df)
        self.assertTrue(np.isnan(res["close_in_range"].iloc[1]))
        self.assertEqual(float(res["gap_open_fade"].iloc[3]), 1.0)
        self.assertEqual(float(res["gap_open_fade"].iloc[4]), 0.0)

    def test_analyze_snapshot_volume_profile_gaps_and_sizing(self):
        df = _make_box_and_breakout_df(80)
        # 在第 70 根制造一个未回补向上跳空缺口
        df.loc[70, "low"] = float(df.loc[69, "high"]) + 0.35
        df.loc[70:, "low"] = np.maximum(df.loc[70:, "low"], float(df.loc[69, "high"]) + 0.20)
        df.loc[70:, "high"] = np.maximum(df.loc[70:, "high"], df.loc[70:, "low"] + 0.15)

        snap = analyze_stock_structure(df, risk_budget_yuan=5000.0, min_space_risk=2.0)
        self.assertTrue(snap["available"])
        self.assertIsNotNone(snap["resistance_zone"])
        self.assertIsNotNone(snap["support_zone"])
        self.assertGreaterEqual(len(snap["volume_profile_peaks"]), 1)
        self.assertTrue(any(g["direction"] == "up" for g in snap["unfilled_gaps"]))
        self.assertGreater(snap["max_shares_100"], 0)
        self.assertIn(snap["structure_state"], ("breakout_pending_hold", "uptrend_continuation", "pullback_consolidation", "broken_undecided_range", "downtrend_relay_risk"))

    def test_custom_signal_fields_integration_and_peer_norm(self):
        for k in ("close_in_range", "gap_open_fade", "high_120", "high_250", "struct_r_upper", "struct_s_lower", "space_risk_ratio", "cyq_benefit_part", "cyq_conc_90"):
            self.assertIn(k, SIGNAL_FIELDS)
        df = _make_box_and_breakout_df(75)
        enriched = enrich_bars_dataframe(df)
        self.assertIn("struct_r_upper", enriched.columns)
        self.assertIn("close_in_range", enriched.columns)
        self.assertIn("cyq_benefit_part", enriched.columns)
        self.assertIn("cyq_conc_90", enriched.columns)

        norm = compute_peer_norm_series(
            {"A": pd.Series([10.0, 10.5]), "B": pd.Series([20.0, 19.6])},
            pivot_map={"A": 10.2, "B": 20.0},
        )
        self.assertTrue(norm["A"]["above_pivot"])
        self.assertFalse(norm["B"]["above_pivot"])
        self.assertAlmostEqual(norm["A"]["rel_100"], 105.0, places=2)

    def test_cyq_turnover_decay_and_causal_truncation(self):
        from app.services.structure_engine import compute_cyq_distribution

        df = _make_box_and_breakout_df(90)
        df["turnover_rate"] = np.linspace(1.5, 6.0, len(df))
        # 包含一字板边界 (high == low)
        df.loc[40, "open"] = df.loc[40, "close"]
        df.loc[40, "high"] = df.loc[40, "close"]
        df.loc[40, "low"] = df.loc[40, "close"]

        cyq = compute_cyq_distribution(
            df["open"].to_numpy(),
            df["high"].to_numpy(),
            df["low"].to_numpy(),
            df["close"].to_numpy(),
            df["vol"].to_numpy(),
            df["turnover_rate"].to_numpy(),
        )
        self.assertIsNotNone(cyq)
        self.assertTrue(cyq["used_real_turnover"])
        self.assertTrue(0.0 <= cyq["benefit_part"] <= 100.0)
        self.assertLessEqual(cyq["cost_70_low"], cyq["cost_70_high"])
        self.assertLessEqual(cyq["cost_90_low"], cyq["cost_90_high"])
        self.assertLessEqual(cyq["conc_70_pct"], cyq["conc_90_pct"] + 1e-6)
        self.assertGreaterEqual(len(cyq["profile"]), 3)

        trunc = check_truncation_no_lookahead(
            df,
            lambda sub: compute_structure_series(sub)[["cyq_benefit_part", "cyq_conc_90"]].fillna(0.0).sum(axis=1),
        )
        self.assertTrue(trunc["passed"], trunc["detail"])


if __name__ == "__main__":
    unittest.main()
