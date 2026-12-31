"""持仓巡检的单元测试 — 四维评分、程序复算总分、相关性与正文（纯函数，不依赖数据库）"""
import unittest

from app.services import inspection_service as ins

DAY = None


def holding(code, name, *, close=10.0, shares=1000, vol=30.0, drawdown=-5.0, stop=None, signals=None, grade="无信号",
            rating=None, rating_date="2026-12-01", theme="银行", returns=None, short_term=False, cost=10.0):
    h = {"ts_code": code, "name": name, "close": close, "shares": shares, "cost_price": cost, "vol_pct": vol,
         "drawdown_pct": drawdown, "signals": signals or {}, "grade": grade, "rating": rating, "rating_date": rating_date,
         "theme": theme,
         "returns": returns if returns is not None else [(i, float((i * 13 + ord(code[-1])) % 17 - 8) / 100) for i in range(30)],
         "short_term": short_term}
    if stop is not None:
        h["stop_pct"] = (close - stop) / close * 100
    return h


class DiminishingTest(unittest.TestCase):
    def test_discount_and_limit(self):
        self.assertEqual(ins.diminishing([], 100), 0.0)
        self.assertEqual(ins.diminishing([30], 100), 30.0)
        self.assertEqual(ins.diminishing([10, 20], 100), 25.0)        # 最重的全算，第二项减半
        self.assertEqual(ins.diminishing([10, 20, 40, 8], 100), 40 + 10 + 2.5 + 2)
        self.assertEqual(ins.diminishing([60, 60], 55), 55)           # 不超过上限


class WeightsTest(unittest.TestCase):
    def test_weights_and_position_metrics(self):
        result = ins.score([holding("A.SZ", "甲", shares=6000), holding("B.SZ", "乙", shares=4000)], "balanced", cash_amount=40000)
        metrics = result["metrics"]
        self.assertEqual(metrics["total_assets"], 140000.0)
        self.assertEqual([h["weight_pct"] for h in result["holdings"]], [42.86, 28.57])
        self.assertAlmostEqual(metrics["position_pct"], 71.43, places=2)
        self.assertAlmostEqual(metrics["cash_pct"], 28.57, places=2)
        self.assertEqual(metrics["max_single_pct"], 42.86)
        self.assertAlmostEqual(metrics["top3_pct"], 71.43, places=2)
        self.assertAlmostEqual(metrics["hhi"], (0.6 ** 2 + 0.4 ** 2) * 10000, delta=0.5)
        self.assertEqual(result["skipped"], [])

    def test_pnl_and_stop_budget(self):
        result = ins.score([holding("A.SZ", "甲", close=11.0, cost=10.0, stop=9.9), holding("B.SZ", "乙", stop=None)], "balanced")
        a = result["holdings"][0]
        self.assertEqual(a["pnl_pct"], 10.0)
        self.assertAlmostEqual(a["stop_pct"], 10.0)
        self.assertAlmostEqual(result["metrics"]["stop_risk_pct"], a["weight_pct"] * 10 / 100, places=2)   # 仓位 52.38% × 止损距离 10%
        self.assertEqual(result["metrics"]["stop_coverage_pct"], round(a["weight_pct"], 1))   # 有止损参考价的仓位占比
        self.assertTrue(any("没有可用的止损参考价" in n for n in result["notes"]))

    def test_holding_below_stop_counts_as_zero_budget_but_high_risk(self):
        result = ins.score([holding("A.SZ", "甲", signals={"plan_stop_break": "x"})], "balanced")
        self.assertEqual(result["metrics"]["stop_risk_pct"], 0.0)
        self.assertTrue(result["holdings"][0]["high_risk"])
        self.assertIn("跌破止损参考价", result["holdings"][0]["risk_reasons"])

    def test_high_risk_flags(self):
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲", vol=75.0)), ["年化波动率 75%"])
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲", drawdown=-30.0)), ["距 60 日高点回撤 -30%"])
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲", signals={"limit_down": "1 天"})), ["当日跌停"])
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲")), [])
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲", cost=15.0)), ["浮动亏损 -33.3%"])   # 收盘 10、成本 15
        self.assertEqual(ins.risk_reasons(holding("A.SZ", "甲", cost=11.0)), [])                     # 浮亏 9% 不算


class ScoreTest(unittest.TestCase):
    def test_state_score_prefers_fresh_ai_rating(self):
        h = holding("A.SZ", "甲", grade="风险", rating="买入", rating_date="2026-12-01")
        score, basis = ins.holding_state_score(h)
        self.assertEqual(score, 85.0)
        self.assertIn("买入", basis)

    def test_state_score_falls_back_to_technicals(self):
        score, basis = ins.holding_state_score(holding("A.SZ", "甲", grade="风险", drawdown=-25.0, cost=12.0))
        self.assertEqual(score, 5.0)                                    # 30 − 15（回撤）− 10（浮亏）
        self.assertIn("无近期 AI 分析", basis)
        self.assertEqual(ins.holding_state_score(holding("A.SZ", "甲", grade="机会"))[0], 75.0)

    def test_total_is_recomputed_from_four_dimensions(self):
        holdings = [holding("A.SZ", "甲", shares=3000), holding("B.SZ", "乙", shares=3000, theme="地产"),
                    holding("C.SZ", "丙", shares=2000, theme="医药"), holding("D.SZ", "丁", shares=2000, theme="白酒")]
        result = ins.score(holdings, "balanced", cash_amount=20000)
        scores = result["scores"]
        for key in ins.SCORE_WEIGHTS:
            self.assertTrue(0 <= scores[key] <= 100)
        expected = round(scores["state"] * 0.45 + scores["resilience"] * 0.25 + scores["diversification"] * 0.20 + scores["style"] * 0.10)
        self.assertEqual(scores["total"], expected)
        self.assertFalse(scores["capped"])

    def test_single_holding_is_penalised_on_diversification(self):
        result = ins.score([holding("A.SZ", "甲", shares=10000)], "steady")
        self.assertIn("只有一只持仓，没有分散可言", result["warnings"])
        self.assertEqual(result["scores"]["diversification"], 50)      # 100% 在一只上：扣 min(50, (100−20−5)×0.8)，不重复扣「只有一只」

    def test_style_breach(self):
        # 满仓且全是短线仓位，对照「保守」风格：现金不足、短线超限
        holdings = [holding("A.SZ", "甲", shares=2500, short_term=True, theme="a"),
                    holding("B.SZ", "乙", shares=2500, short_term=True, theme="b"),
                    holding("C.SZ", "丙", shares=2500, short_term=True, theme="c"),
                    holding("D.SZ", "丁", shares=2500, short_term=True, theme="d")]
        result = ins.score(holdings, "steady")
        self.assertEqual(result["metrics"]["short_term_pct"], 100.0)
        self.assertIn("现金缓冲低于该风格的参考值", result["warnings"])
        self.assertIn("短线 / 题材仓位超过该风格的偏好", result["warnings"])
        self.assertEqual(result["scores"]["style"], 71)                # 100 − [20 + 18.75×0.5] = 70.6 → 71（第二项减半）

    def test_extreme_risk_caps_total_at_50(self):
        result = ins.score([holding("A.SZ", "甲", shares=10000, vol=120.0, stop=5.0, signals={"limit_down": "1 天"})], "steady")
        self.assertTrue(result["scores"]["capped"])
        self.assertLessEqual(result["scores"]["total"], 50)
        self.assertIn("组合风险处于极端水平，总分被封顶在 50", result["warnings"])

    def test_holdings_without_quote_are_skipped(self):
        broken = {"ts_code": "X.SZ", "name": "坏数据", "shares": 1000, "close": None, "error": "本地没有该标的的日线数据"}
        result = ins.score([holding("A.SZ", "甲"), broken], "balanced")
        self.assertEqual(len(result["holdings"]), 1)
        self.assertEqual([s["ts_code"] for s in result["skipped"]], ["X.SZ"])
        self.assertTrue(any("坏数据" in n for n in result["notes"]))


class CorrelationTest(unittest.TestCase):
    def test_identical_returns_are_flagged(self):
        same = [(i, float(i % 5 - 2) / 100) for i in range(30)]
        result = ins.score([holding("A.SZ", "甲", returns=same), holding("B.SZ", "乙", returns=same)], "balanced")
        pairs = result["metrics"]["high_correlations"]
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["correlation"], 1.0)
        self.assertTrue(any("高相关，合计仓位偏高" in w for w in result["warnings"]))

    def test_uncorrelated_or_short_history_is_ignored(self):
        up = [(i, 0.01) for i in range(30)]
        noisy = [(i, float((i * 7) % 3 - 1) / 100) for i in range(30)]
        result = ins.score([holding("A.SZ", "甲", returns=up), holding("B.SZ", "乙", returns=noisy)], "balanced")
        self.assertEqual(result["metrics"]["high_correlations"], [])
        short = [(i, 0.01) for i in range(10)]
        result = ins.score([holding("A.SZ", "甲", returns=short), holding("B.SZ", "乙", returns=short)], "balanced")
        self.assertEqual(result["metrics"]["high_correlations"], [])

    def test_risk_contribution_share(self):
        result = ins.score([holding("A.SZ", "甲", vol=40.0), holding("B.SZ", "乙", vol=10.0)], "balanced")
        shares = {c["name"]: c["share_pct"] for c in result["metrics"]["risk_contributions"]}
        self.assertAlmostEqual(shares["甲"], 80.0, places=1)           # 仓位相同，波动是 4 倍 → 风险贡献 4 倍
        self.assertAlmostEqual(sum(shares.values()), 100.0, places=1)


class TextTest(unittest.TestCase):
    def test_text_contains_scores_and_warnings(self):
        result = ins.score([holding("A.SZ", "甲", shares=10000, signals={"limit_down": "1 天"})], "balanced")
        text = ins.result_text(result)
        self.assertIn("【持仓巡检】", text)
        self.assertIn("风格「稳健」", text)
        self.assertIn("总分由程序复算", text)
        self.assertIn("高风险持仓：甲（当日跌停）", text)
        self.assertIn("只有一只持仓", text)
        self.assertIn("不构成投资建议", text)

    def test_fingerprint_changes_with_positions(self):
        a = ins.fingerprint("balanced", [{"ts_code": "A.SZ", "shares": 100, "cost_price": 10.0}], 0.0)
        self.assertEqual(a, ins.fingerprint("balanced", [{"ts_code": "A.SZ", "shares": 100, "cost_price": 10.0}], 0.0))
        self.assertNotEqual(a, ins.fingerprint("steady", [{"ts_code": "A.SZ", "shares": 100, "cost_price": 10.0}], 0.0))
        self.assertNotEqual(a, ins.fingerprint("balanced", [{"ts_code": "A.SZ", "shares": 200, "cost_price": 10.0}], 0.0))

    def test_drawdown_pause_alert_and_reverse_repo_window(self):
        from datetime import date
        res = ins.score([holding("A.SZ", "甲", close=8.0, cost=10.0, shares=1000)], "balanced")
        self.assertTrue(res["metrics"]["drawdown_pause_alert"]["triggered"])
        self.assertEqual(res["metrics"]["weighted_pnl_pct"], -20.0)

        t2 = ins.a_share_reverse_repo_window(
            date(2026, 9, 29),
            upcoming_open_dates=[date(2026, 9, 30), date(2026, 10, 8)],
        )
        self.assertTrue(t2["holiday_t2"])
        self.assertTrue(t2["active"])
        self.assertEqual(t2["level"], "hot")


if __name__ == "__main__":
    unittest.main()
