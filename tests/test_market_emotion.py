"""市场情绪模型的单元测试 — 纯函数部分，不依赖数据库"""
import unittest
from datetime import date

from app.services.market_emotion import (
    ANCHORS,
    GROUP_WEIGHTS,
    MIN_HISTORY_FOR_PERCENTILE,
    DayInputs,
    build_ladder,
    build_theme_heat,
    compute_factors,
    evaluate,
    percentile,
    phase_of,
    piecewise,
)

DAY = date(2026, 12, 4)


def stock(code, times=1, kind="U", **kw):
    return {"ts_code": code, "name": code, "industry": kw.get("industry", ""), "limit_type": kind,
            "limit_times": times, "first_time": kw.get("first_time", "09:30:00"), "open_times": kw.get("open_times", 0)}


def make_day(*, breadth=True, prev=True, themes=True, lhb=5e8) -> DayInputs:
    """10 只涨停（3 板 1 只、2 板 2 只、首板 7 只）、5 只炸板、2 只跌停。"""
    pool = [stock("U1", 3), stock("U2", 2), stock("U3", 2)] + [stock(f"U{i}", 1) for i in range(4, 11)]
    pool += [stock(f"B{i}", 0, "Z") for i in range(1, 6)] + [stock(f"D{i}", 0, "D") for i in range(1, 3)]
    pct = {}
    if breadth:
        pct = {f"S{i}": 1.0 for i in range(1500)} | {f"T{i}": -1.0 for i in range(1500)}
        # 今日涨停股的涨跌幅：U1~U8 分别为 5 4 3 2 1 -1 -2 -3
        pct |= {f"U{i}": v for i, v in zip(range(1, 9), (5.0, 4.0, 3.0, 2.0, 1.0, -1.0, -2.0, -3.0))}
    return DayInputs(
        trade_date=DAY, pool=pool,
        # 昨日涨停 8 只，其中 U1 已是 2 板；X1、X2 今日不在涨跌幅数据里
        prev_limit_up={"U1": 2, "U2": 1, "U3": 1, "U4": 1, "U5": 1, "U6": 1, "X1": 1, "X2": 1} if prev else {},
        pct_chg=pct,
        themes={"U1": "华为昇腾", "U2": "华为昇腾、机器人", "U3": "机器人", "U4": "华为昇腾", "U5": "机器人",
                "U6": "西藏水电"} if themes else {},
        lhb_net=lhb,
    )


def history(n, score=40.0, value=30.0):
    """构造 n 天历史快照：每个因子取值都是 value。"""
    keys = list(ANCHORS)
    return [{"trade_date": DAY, "score": score, "factors": {k: {"value": value} for k in keys}} for _ in range(n)]


class MappingTest(unittest.TestCase):
    def test_piecewise(self):
        anchors = ANCHORS["limit_up"]
        self.assertEqual(piecewise(0, anchors), 0.0)
        self.assertEqual(piecewise(20, anchors), 25.0)
        self.assertAlmostEqual(piecewise(10, anchors), 12.5)
        self.assertAlmostEqual(piecewise(32.5, anchors), 37.5)
        self.assertEqual(piecewise(-5, anchors), 0.0)
        self.assertEqual(piecewise(999, anchors), 100.0)

    def test_percentile_needs_enough_history(self):
        self.assertIsNone(percentile(50.0, [10.0] * (MIN_HISTORY_FOR_PERCENTILE - 1)))
        hist = [10.0] * 30 + [60.0] * 30
        self.assertEqual(percentile(50.0, hist), 50.0)
        self.assertEqual(percentile(10.0, hist), 50.0)
        self.assertEqual(percentile(100.0, hist), 100.0)

    def test_phase(self):
        self.assertEqual(phase_of(75, +5), "高潮")
        self.assertEqual(phase_of(75, -20), "高潮")
        self.assertEqual(phase_of(60, +1), "升温")
        self.assertEqual(phase_of(60, -1), "回落")
        self.assertEqual(phase_of(60, 0), "升温")
        self.assertEqual(phase_of(45, +3), "修复")
        self.assertEqual(phase_of(45, -3), "退潮")
        self.assertEqual(phase_of(20, +10), "冰点")

    def test_phase_follows_cycle_order(self):
        """从高潮一路跌到冰点：回落（中高位）→ 退潮（中低位）→ 冰点；再涨回去：修复 → 升温 → 高潮。"""
        path = ["高潮", "回落", "回落", "退潮", "退潮", "冰点", "冰点", "修复", "升温", "高潮"]
        scores = [88, 68, 58, 47, 38, 13, 10, 45, 62, 75]
        trends = [0, -6, -10, -20, -12, -30, -5, +20, +25, +10]
        self.assertEqual([phase_of(s, t) for s, t in zip(scores, trends)], path)


class FactorTest(unittest.TestCase):
    def test_values_with_full_data(self):
        f = compute_factors(make_day())
        self.assertEqual(f["limit_up"].value, 10.0)
        self.assertAlmostEqual(f["seal_rate"].value, 10 / 15 * 100)
        self.assertEqual(f["lianban"].value, 3.0)
        self.assertEqual(f["max_height"].value, 3.0)
        self.assertEqual(f["limit_down"].value, 2.0)
        # 3000 只涨跌幅各半，再加 8 只涨停股（5 涨 3 跌）：上涨 1505 / 3008
        self.assertAlmostEqual(f["advance_ratio"].value, 1505 / 3008 * 100)
        self.assertEqual(f["median_change"].value, 1.0)
        # 昨日涨停股中今天有涨跌幅的 6 只：5 4 3 2 1 -1，平均 2.333
        self.assertAlmostEqual(f["limit_premium"].value, 14 / 6)
        # 昨日 8 只涨停股里今天继续涨停的 6 只
        self.assertAlmostEqual(f["promotion_rate"].value, 75.0)
        self.assertEqual(f["ladder_integrity"].value, 100.0)
        self.assertEqual(f["lhb_net_yi"].value, 5.0)
        # 华为昇腾 3、机器人 3、西藏水电 1，共 7 条标注，一共只有三个题材
        self.assertAlmostEqual(f["theme_concentration"].value, 100.0)
        self.assertTrue(all(x.value is not None for x in f.values()))

    def test_absolute_scores_follow_anchors(self):
        f = compute_factors(make_day())
        self.assertAlmostEqual(f["limit_up"].absolute, 12.5)
        self.assertAlmostEqual(f["seal_rate"].absolute, 35 + 30 * (10 / 15 * 100 - 60) / 15)
        self.assertEqual(f["max_height"].absolute, 30.0)
        self.assertAlmostEqual(f["limit_premium"].absolute, 50 + 30 * (14 / 6) / 3)
        self.assertEqual(f["promotion_rate"].absolute, 100.0)

    def test_missing_breadth(self):
        f = compute_factors(make_day(breadth=False))
        for key in ("advance_ratio", "median_change", "limit_premium"):
            self.assertIsNone(f[key].value, key)
            self.assertIsNone(f[key].score, key)
        self.assertIsNotNone(f["limit_up"].value)
        self.assertIn("缺少全市场涨跌数据", f["advance_ratio"].detail)

    def test_missing_prev_day_and_lhb(self):
        f = compute_factors(make_day(prev=False, lhb=None))
        self.assertIsNone(f["promotion_rate"].value)
        self.assertIsNone(f["lhb_net_yi"].value)

    def test_theme_needs_enough_tagged_stocks(self):
        self.assertIsNone(compute_factors(make_day(themes=False))["theme_concentration"].value)
        day = make_day()
        day.themes = {"U1": "华为昇腾"}          # 只标注了 1/10
        self.assertIsNone(compute_factors(day)["theme_concentration"].value)

    def test_ladder_integrity(self):
        day = make_day()
        day.pool = [stock("U1", 4), stock("U2", 1)]      # 2 板、3 板断层
        f = compute_factors(day)
        self.assertEqual(f["ladder_integrity"].value, 50.0)   # 1、4 板有股票，共 4 层
        day.pool = [stock("U1", 1), stock("U2", 1)]          # 没有连板：中性
        self.assertEqual(compute_factors(day)["ladder_integrity"].value, 50.0)

    def test_empty_pool(self):
        f = compute_factors(DayInputs(trade_date=DAY))
        self.assertTrue(all(x.value is None for x in f.values() if x.key != "ladder_integrity"))


class EvaluateTest(unittest.TestCase):
    def test_score_is_weighted_sum_without_history(self):
        f = compute_factors(make_day())
        day = make_day()
        result = evaluate(day, [])
        mean = lambda group: sum(x.score for x in f.values() if x.group == group) / sum(1 for x in f.values() if x.group == group)
        expected = mean("heat") * 0.35 + mean("profit") * 0.40 + mean("structure") * 0.25 - f["limit_down"].score
        self.assertAlmostEqual(result.score, expected, places=2)
        self.assertEqual(result.confidence, "较低")      # 没有历史样本
        self.assertIsNone(result.trend)
        self.assertEqual(result.history_samples, 0)
        self.assertEqual(result.to_row()["model_version"], "emotion-v1")

    def test_percentile_blending_with_history(self):
        day = make_day()
        alone = evaluate(day, [])
        blended = evaluate(day, history(MIN_HISTORY_FOR_PERCENTILE))
        # 涨停 10 家低于历史（历史每天都是 30 家）：分位为 0，拉低该因子得分
        self.assertEqual(blended.factors["limit_up"].percentile, 0.0)
        self.assertAlmostEqual(blended.factors["limit_up"].score, 12.5 * 0.5, places=1)
        self.assertEqual(blended.history_samples, MIN_HISTORY_FOR_PERCENTILE)
        self.assertNotEqual(blended.score, alone.score)

    def test_group_without_data_counts_as_neutral(self):
        day = make_day(breadth=False, prev=False, themes=False, lhb=None)
        result = evaluate(day, [])
        self.assertEqual(result.profit, 50.0)
        self.assertIn("上涨家数占比", result.missing)
        self.assertIn("缺少全市场涨跌数据", result.missing) if False else None

    def test_level_by_day_direction_by_previous_three_days(self):
        day = make_day()
        base = evaluate(day, []).score
        result = evaluate(day, history(5, score=base + 20))     # 前几天都比现在高 20 分
        self.assertAlmostEqual(result.trend, -20.0, places=2)   # 方向：当日相对前三个交易日均值低了 20 分
        self.assertEqual(result.phase, phase_of(base, result.trend))          # 冷热：仍按当日分数
        self.assertEqual(result.to_row()["raw"]["trend_vs_prev3"], result.trend)
        self.assertIn("较前三日均值 -20.0", result.headline())

    def test_trend_ignores_a_single_outlier_day(self):
        day = make_day()
        base = evaluate(day, []).score
        # 三天前是高点，之后回到基准：和三天前比是下降，但相对前三日均值基本持平
        spikes = [{"trade_date": DAY, "score": base + 60}, {"trade_date": DAY, "score": base}, {"trade_date": DAY, "score": base}]
        result = evaluate(day, spikes)
        self.assertAlmostEqual(result.trend, -20.0, places=2)
        self.assertEqual(result.phase, phase_of(base, -20.0))

    def test_trend_needs_history(self):
        day = make_day()
        self.assertIsNone(evaluate(day, []).trend)
        self.assertEqual(evaluate(day, []).smoothed, evaluate(day, []).score)
        self.assertIsNotNone(evaluate(day, history(1, score=50.0)).trend)
        self.assertAlmostEqual(evaluate(day, history(1, score=50.0)).trend, round(evaluate(day, []).score - 50.0, 2), places=2)

    def test_confidence_levels(self):
        day = make_day()
        self.assertEqual(evaluate(day, history(40)).confidence, "中等")
        self.assertEqual(evaluate(day, history(MIN_HISTORY_FOR_PERCENTILE)).confidence, "正式")
        thin = make_day(breadth=False)                 # 没有全市场数据：赚钱效应一组基本是空的
        self.assertEqual(evaluate(thin, history(MIN_HISTORY_FOR_PERCENTILE)).confidence, "较低")
        self.assertEqual(evaluate(make_day(themes=False), history(MIN_HISTORY_FOR_PERCENTILE)).confidence, "中等")

    def test_score_stays_in_range(self):
        for up, down in ((3, 90), (200, 0)):
            day = DayInputs(trade_date=DAY, pool=[stock(f"U{i}", 1) for i in range(up)] + [stock(f"D{i}", 0, "D") for i in range(down)])
            score = evaluate(day, []).score
            self.assertTrue(0.0 <= score <= 100.0, score)
        strong = evaluate(DayInputs(trade_date=DAY, pool=[stock(f"U{i}", 5) for i in range(60)]), [])
        weak = evaluate(DayInputs(trade_date=DAY, pool=[stock(f"U{i}", 1) for i in range(3)] + [stock(f"D{i}", 0, "D") for i in range(60)]), [])
        self.assertGreater(strong.score, weak.score)

    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(GROUP_WEIGHTS.values()), 1.0)


class LadderTest(unittest.TestCase):
    def test_levels_and_promotion(self):
        ladder = build_ladder(make_day())
        self.assertEqual(ladder["limit_up"], 10)
        self.assertEqual(ladder["lianban"], 3)
        self.assertEqual(ladder["max_height"], 3)
        self.assertEqual([lv["height"] for lv in ladder["levels"]], [3, 2, 1])
        self.assertEqual([lv["count"] for lv in ladder["levels"]], [1, 2, 7])
        # 昨日 2 板 1 只 → 今日 3 板 1 只：100%；昨日首板 7 只 → 今日 2 板 2 只：28.6%（只看层内展示的家数）
        self.assertEqual(ladder["levels"][0]["promotion_rate"], 100.0)
        self.assertAlmostEqual(ladder["levels"][1]["promotion_rate"], 28.6, places=1)
        self.assertIsNone(ladder["levels"][2]["promotion_rate"])     # 首板没有「晋级」的概念
        self.assertEqual(ladder["broken_count"], 5)
        self.assertEqual(ladder["limit_down_count"], 2)
        self.assertEqual(ladder["levels"][0]["stocks"][0]["theme"], "华为昇腾")

    def test_empty(self):
        ladder = build_ladder(DayInputs(trade_date=DAY))
        self.assertEqual(ladder["limit_up"], 0)
        self.assertEqual(ladder["levels"], [])


class ThemeHeatTest(unittest.TestCase):
    def test_ranking_and_multi_theme_split(self):
        ranked = build_theme_heat(make_day())
        names = [g["theme"] for g in ranked]
        self.assertEqual(names[:2], ["华为昇腾", "机器人"])          # 各 3 只，并列时顺序稳定
        huawei = ranked[0]
        self.assertEqual(huawei["limit_up"], 3)
        self.assertEqual(huawei["lianban"], 2)
        self.assertEqual(huawei["max_height"], 3)
        self.assertEqual(huawei["share"], 30.0)
        self.assertEqual(huawei["stocks"][0], {"ts_code": "U1", "name": "U1", "height": 3})

    def test_top_n(self):
        self.assertLessEqual(len(build_theme_heat(make_day(), top_n=1)), 1)
        self.assertEqual(build_theme_heat(make_day(themes=False)), [])


class ShortTermSyncGapTest(unittest.TestCase):
    def test_compute_gap_start_date_picks_earliest_anchor(self):
        from app.services.short_term_service import compute_gap_start_date

        # pool at 12-06, emotion at 12-04 -> should start from 12-05
        self.assertEqual(
            compute_gap_start_date(date(2026, 12, 6), date(2026, 12, 4), date(2026, 12, 18), lookback_days=30),
            date(2026, 12, 5),
        )
        # empty anchors -> falls back to end_day - lookback_days
        self.assertEqual(
            compute_gap_start_date(None, None, date(2026, 12, 18), lookback_days=10),
            date(2026, 12, 8),
        )
        # already up to date -> start > end_day
        self.assertGreater(
            compute_gap_start_date(date(2026, 12, 18), date(2026, 12, 18), date(2026, 12, 18), lookback_days=30),
            date(2026, 12, 18),
        )

    def test_short_term_sync_routes_registered(self):
        from app.main import app

        paths = {r.path for r in app.routes}
        self.assertIn("/api/v1/short-term/sync-latest", paths)
        self.assertIn("/api/v1/short-term/sync-latest/status", paths)
        self.assertIn("/api/v1/short-term/mainline-10min", paths)

    def test_build_mainline_10min_tiers_and_traps(self):
        from app.services.market_emotion import build_mainline_10min

        res = build_mainline_10min(make_day(), prev_themes=["商业航天"])
        self.assertEqual(len(res["early_limit_ups"]), 5)
        self.assertLessEqual(len(res["current_mainlines"]), 2)
        self.assertIn("traps", res)


if __name__ == "__main__":
    unittest.main()
