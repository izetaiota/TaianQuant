"""监控评估引擎的单元测试 — 信号、分级、规则命中与通知摘要（纯函数，不依赖数据库）"""
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd
import talib

from app.services import monitor_engine as me


def bars(closes, vols=None, highs=None, lows=None):
    n = len(closes)
    start = date(2026, 1, 1)
    return pd.DataFrame({
        "ts_code": ["T.SZ"] * n,
        "trade_date": [start + timedelta(days=i) for i in range(n)],
        "high": highs or list(closes),
        "low": lows or list(closes),
        "close": [float(c) for c in closes],
        "vol": [float(v) for v in (vols or [1000.0] * n)],
        "amount": [1000.0] * n,
        "pct_chg": [0.0] * n,
    })


def last_signals(frame):
    return {key for key, hit in me.frame_signals(frame).items() if hit[-1]}


class SignalTest(unittest.TestCase):
    def test_cross_up_ma(self):
        frame = bars([100.0] * 79 + [150.0])        # 平稳后最后一根跳涨：MA5（110）刚超过 MA20（102.5）
        signals = last_signals(frame)
        self.assertIn("ma5_cross_up_ma20", signals)
        self.assertNotIn("ma5_cross_down_ma20", signals)

    def test_cross_down_ma(self):
        frame = bars([100.0] * 79 + [50.0])         # 最后一根跳跌：MA5（90）刚跌破 MA20（97.5）
        signals = last_signals(frame)
        self.assertIn("ma5_cross_down_ma20", signals)
        self.assertNotIn("ma5_cross_up_ma20", signals)

    def test_macd_cross_happens_exactly_when_lines_cross(self):
        closes = [100 - i * 0.4 for i in range(50)] + [80 + i * 1.5 for i in range(40)]
        frame = bars(closes)
        sig = me.frame_signals(frame)
        golden = np.flatnonzero(sig["macd_golden"]).tolist()
        self.assertEqual(len(golden), 1, "这段走势里 MACD 应该只金叉一次")
        row = golden[0]
        dif, dea = talib.MACD(frame["close"].to_numpy(float), fastperiod=12, slowperiod=26, signalperiod=9)[:2]
        self.assertLessEqual(dif[row - 1], dea[row - 1])
        self.assertGreater(dif[row], dea[row])
        self.assertFalse(sig["macd_dead"].any())
        self.assertEqual(sig["macd_golden"].dtype, bool)

    def test_boll_break(self):
        swing = [98.0 if i % 2 == 0 else 102.0 for i in range(59)]   # 布林上下轨约在 104.1 / 95.9
        self.assertIn("boll_break_upper", last_signals(bars(swing + [130.0])))
        self.assertIn("boll_break_lower", last_signals(bars(swing + [70.0])))
        neither = last_signals(bars(swing + [101.0]))
        self.assertNotIn("boll_break_upper", neither)
        self.assertNotIn("boll_break_lower", neither)

    def test_volume_signals_use_previous_five_days(self):
        flat = [100.0] * 59
        self.assertIn("vol_double", last_signals(bars(flat + [101.0], vols=[1000.0] * 59 + [2500.0])))
        self.assertIn("vol_shrink", last_signals(bars(flat + [101.0], vols=[1000.0] * 59 + [300.0])))
        neither = last_signals(bars(flat + [101.0], vols=[1000.0] * 59 + [1500.0]))
        self.assertNotIn("vol_double", neither)
        self.assertNotIn("vol_shrink", neither)

    def test_new_high_and_low(self):
        closes = [100 + (i % 7) for i in range(59)]
        self.assertIn("new_high_60", last_signals(bars(closes + [200.0])))
        self.assertIn("new_low_60", last_signals(bars(closes + [10.0])))
        neither = last_signals(bars(closes + [102.0]))
        self.assertNotIn("new_high_60", neither)
        self.assertNotIn("new_low_60", neither)

    def test_no_signals_on_quiet_series(self):
        rng = np.random.default_rng(42)
        closes = list(100 + np.cumsum(rng.normal(0, 0.8, 80)))
        closes[-1] = closes[-2]                                            # 最后一根平盘、量能平常，什么信号都不该有
        self.assertEqual(last_signals(bars(closes)), set())

    def test_flat_series_has_no_new_high_or_low(self):
        self.assertEqual(last_signals(bars([100.0] * 80)), set())            # 长期一个价（如停牌），不算新高也不算新低


class GradeTest(unittest.TestCase):
    def test_grades(self):
        self.assertEqual(me.grade({}, None), ("无信号", 0))
        self.assertEqual(me.grade({"ma5_cross_up_ma20": 1, "macd_golden": 1}, 1.0), ("机会", 3.0))
        self.assertEqual(me.grade({"limit_down": 1, "ma5_cross_down_ma20": 1}, -10.0), ("风险", -4.0))
        self.assertEqual(me.grade({"vol_shrink": 1}, None), ("观察", -0.5))
        self.assertEqual(me.grade({"vol_double": 1}, 3.0), ("观察", 0.5))      # 放量上涨算偏多
        self.assertEqual(me.grade({"vol_double": 1}, -3.0), ("观察", -0.5))     # 放量下跌算偏空
        self.assertEqual(me.grade({"top_list": 1}, None), ("观察", 0.0))         # 只提供背景的信号不改变净分

    def test_every_signal_is_gradable(self):
        for key in me.SIGNALS:
            grade, net = me.grade({key: "x"}, 1.0)
            self.assertIn(grade, me.GRADES)
            self.assertIsInstance(net, float)


class PlanSignalTest(unittest.TestCase):
    PLAN = {"has_plan": True, "status": "conditional", "stop": 9.0, "entry": 10.0, "target": 12.0}

    def test_plan_signals(self):
        self.assertEqual(me.plan_signals(8.9, self.PLAN), ["plan_stop_break"])
        self.assertEqual(me.plan_signals(10.1, self.PLAN), ["plan_entry_near"])
        self.assertEqual(me.plan_signals(10.3, self.PLAN), [])                 # 离入场价超过 2%
        self.assertEqual(me.plan_signals(12.5, self.PLAN), ["plan_target_hit"])
        self.assertEqual(me.plan_signals(9.5, self.PLAN), [])                  # 止损与入场之间，没有新信息

    def test_plan_must_be_conditional_and_present(self):
        self.assertEqual(me.plan_signals(8.0, None), [])
        self.assertEqual(me.plan_signals(8.0, {**self.PLAN, "status": "observe"}), [])
        self.assertEqual(me.plan_signals(8.0, {**self.PLAN, "has_plan": False}), [])


class SupportTest(unittest.TestCase):
    """本地历史对信号方向的支持情况，以及分级时如何处理被否定的信号。"""

    def test_support_of(self):
        def stats(samples, excess, direction=1):
            return {"samples": samples, "excess_win": excess, "direction": direction}

        self.assertEqual(me.support_of(stats(500, 5.0)), "support")
        self.assertEqual(me.support_of(stats(500, -5.0)), "contradict")
        self.assertEqual(me.support_of(stats(500, 5.0, direction=-1)), "contradict")
        self.assertEqual(me.support_of(stats(500, 5.0, direction=0)), "none")       # 不带方向的信号谈不上支持
        self.assertEqual(me.support_of(stats(99, 9.0)), "none")                     # 样本不够
        self.assertEqual(me.support_of(stats(500, 1.5)), "none")                    # 偏离太小
        self.assertEqual(me.support_of({"samples": 500, "excess_win": None}), "none")

    def test_grade_ignores_contradicted_signals(self):
        signals = {"macd_golden": "触发", "limit_down": "1 天", "vol_double": "触发"}
        self.assertEqual(me.grade(signals, 3.0), ("观察", -0.5))                    # 1.5 − 2.5 + 0.5
        support = {"macd_golden": "contradict", "vol_double_up": "support", "limit_down": "support"}
        self.assertEqual(me.grade(signals, 3.0, support), ("风险", -2.0))            # MACD 金叉不计分
        self.assertEqual(me.excluded_signals(signals, 3.0, support), ["macd_golden"])
        self.assertEqual(me.excluded_signals(signals, 3.0, None), [])                # 没有统计数据时全部按通用权重
        down = me.support_key("vol_double", -3.0)                                   # 放量下跌看另一项统计
        self.assertEqual(me.grade(signals, -3.0, {"vol_double_down": "contradict", **support}), ("风险", -2.5))

    def test_support_map(self):
        mapping = me.support_map([
            {"key": "macd_golden", "direction": 1, "samples": 900, "excess_win": -6.0},
            {"key": "lianban", "direction": 1, "samples": 40, "excess_win": -10.0},
        ])
        self.assertEqual(mapping, {"macd_golden": "contradict", "lianban": "none"})

    def test_reasons_mention_excluded_signals(self):
        finding = {"signals": {"macd_golden": "触发", "limit_down": "1 天"}, "excluded": ["macd_golden"],
                   "close": 10.0, "pct_chg": -10.0, "position_60": 5.0}
        text = " ".join(me.finding_reasons(finding))
        self.assertIn("MACD 金叉", text)                    # 仍然如实列出触发了什么
        self.assertIn("方向与本地历史不一致、未计入分级：MACD 金叉", text)


class RuleHitTest(unittest.TestCase):
    def test_signal_rule(self):
        self.assertEqual(me.rule_hit("limit_up", None, {}, {"limit_up": "1 板"}), {"title": "涨停", "value": "1 板"})
        self.assertIsNone(me.rule_hit("limit_up", None, {"close": 10.0}, {}))

    def test_threshold_rule(self):
        facts = {"pct_chg": -7.5, "close": 10.0, "amount_yi": 3.2}
        self.assertEqual(me.rule_hit("pct_chg_lte", {"value": -5}, facts, {}), {"title": "涨跌幅 ≤ -5%", "value": "实际 -7.50%"})
        self.assertIsNone(me.rule_hit("pct_chg_lte", {"value": -9}, facts, {}))
        self.assertEqual(me.rule_hit("close_gte", {"value": 9}, facts, {})["value"], "实际 10.00")
        self.assertEqual(me.rule_hit("amount_gte", {"value": 3}, facts, {})["value"], "实际 3.20 亿元")

    def test_missing_data_or_unknown_rule_does_not_fire(self):
        self.assertIsNone(me.rule_hit("turnover_gte", {"value": 5}, {}, {}))
        self.assertIsNone(me.rule_hit("turnover_gte", {}, {"turnover": 9.0}, {}))
        self.assertIsNone(me.rule_hit("no_such_signal", {"value": 1}, {"close": 1.0}, {}))


class CooldownTest(unittest.TestCase):
    def test_same_day_and_later_firings_do_not_cool_down(self):
        day = date(2026, 12, 4)
        self.assertFalse(me.within_cooldown(None, day, 5))
        self.assertFalse(me.within_cooldown(day, day, 5))                  # 当天已触发过：再次评估照常列出命中
        self.assertFalse(me.within_cooldown(date(2026, 12, 7), day, 5))    # 查更早的交易日，之后的触发不影响
        self.assertTrue(me.within_cooldown(date(2026, 12, 1), day, 5))
        self.assertFalse(me.within_cooldown(date(2026, 12, 1), day, 1))    # 0 或 1：每个交易日都可触发
        self.assertFalse(me.within_cooldown(date(2026, 12, 1), day, 0))


class EventSignalTest(unittest.TestCase):
    DAY = date(2026, 12, 4)
    PLAN = {"has_plan": True, "status": "conditional", "stop": 9.0, "entry": 10.0, "target": 12.0, "date": date(2026, 12, 1)}

    def test_pool_and_top_list(self):
        self.assertEqual(me.event_signals("A", 10.0, ("U", 3), False, None, self.DAY)[0], {"limit_up": "3 板", "lianban": "3 连板"})
        self.assertEqual(me.event_signals("A", 10.0, ("U", None), False, None, self.DAY)[0], {"limit_up": "1 板"})
        self.assertEqual(me.event_signals("A", 10.0, ("D", 2), False, None, self.DAY)[0], {"limit_down": "2 天"})
        self.assertEqual(me.event_signals("A", 10.0, ("Z", None), False, None, self.DAY)[0], {"limit_broken": "触及涨停后回落"})
        self.assertEqual(me.event_signals("A", 10.0, None, True, None, self.DAY)[0], {"top_list": "当日上榜"})

    def test_plan_is_used_only_when_fresh(self):
        signals, plan = me.event_signals("A", 8.5, None, False, self.PLAN, self.DAY)
        self.assertEqual(signals, {"plan_stop_break": "止损参考 9.00"})
        self.assertEqual(plan, self.PLAN)
        stale = {**self.PLAN, "date": self.DAY - timedelta(days=me.PLAN_MAX_AGE_DAYS + 1)}
        signals, plan = me.event_signals("A", 8.5, None, False, stale, self.DAY)
        self.assertEqual((signals, plan), ({}, None))


class DigestTest(unittest.TestCase):
    def finding(self, grade, net, name="甲", level="warning", hits=True):
        return {"ts_code": "000001.SZ", "name": name, "grade": grade, "net": net, "rule_hits": [
            {"notify": True, "level": level, "title": f"{name}：涨跌幅 ≤ -5%（实际 -6.00%）"}] if hits else [],
            "signals": {"limit_down": "1 天"} if grade == "风险" else {}, "close": 10.0, "pct_chg": -6.0, "position_60": 12.5,
            "reasons": ["触发：跌停。", "收盘 10.00（-6.00%），处于近 60 日区间的 13% 位置。", "持仓浮动盈亏 -3.00%。"]}

    def test_nothing_notable_means_no_message(self):
        self.assertEqual(me.digest_text(date(2026, 12, 4), [self.finding("无信号", 0)], []), "")
        self.assertEqual(me.digest_text(date(2026, 12, 4), [self.finding("观察", 0.5, hits=False)], []), "")   # 弱信号且没触发规则

    def test_sections(self):
        events = [{"notify": True, "level": "warning", "title": "甲：提醒"},
                  {"notify": True, "level": "critical", "title": "乙：重要"},
                  {"notify": False, "level": "warning", "title": "丙：不通知"}]
        text = me.digest_text(date(2026, 12, 4), [self.finding("风险", -4.0), self.finding("机会", 3.0, "乙"),
                                                  self.finding("观察", 1.5, "丙")], events, "市场环境：情绪 13.0（冰点）。")
        for expected in ("【收盘评估 2026-12-04】", "市场环境", "■ 风险（1）", "■ 机会（1）", "■ 观察（1）",
                         "■ 规则触发（2）", "[提醒] 甲：提醒", "[重要] 乙：重要", "不构成投资建议"):
            self.assertIn(expected, text)
        self.assertNotIn("丙：不通知", text)
        self.assertLess(text.index("■ 风险"), text.index("■ 机会"))

    def test_position_pnl_and_stale_note_survive_truncation(self):
        finding = self.finding("风险", -4.0)
        finding["reasons"] = ["触发：跌停、放量下跌。", "其中方向与本地历史不一致、未计入分级：MACD 死叉。", "收盘 10.00（-6.00%）。",
                              "持仓浮动盈亏 -59.68%。", "2026-12-01 的 AI 分析方案（买入）：入场参考 10.00。", "最新日线是 2026-11-20，评估日没有行情。"]
        text = me.digest_text(date(2026, 12, 4), [finding], [])
        self.assertIn("持仓浮动盈亏 -59.68%。", text)        # 持仓的盈亏排在第 4 句，不能被“取前 3 句”截掉
        self.assertIn("最新日线是 2026-11-20", text)
        self.assertNotIn("AI 分析方案", text)                # 其余理由仍按上限截断
        self.assertLess(text.index("收盘 10.00"), text.index("持仓浮动盈亏"))


class ReasonTest(unittest.TestCase):
    def test_reasons(self):
        finding = {"signals": {"limit_up": "2 板"}, "close": 11.0, "pct_chg": 10.0, "position_60": 100.0, "pnl_pct": 12.3,
                   "plan": {"date": date(2026, 12, 1), "rating": "买入", "entry": 10.0, "stop": 9.0, "target": 13.0}}
        reasons = me.finding_reasons(finding)
        self.assertEqual(reasons[0], "触发：涨停。")
        self.assertIn("收盘 11.00（+10.00%）", reasons[1])
        self.assertIn("100% 位置", reasons[1])
        self.assertEqual(reasons[2], "持仓浮动盈亏 +12.30%。")
        self.assertIn("2026-12-01 的 AI 分析方案（买入）", reasons[3])
        stale = {"signals": {}, "close": 10.0, "pct_chg": None, "stale": "2026-11-20"}
        self.assertIn("2026-11-20", me.finding_reasons(stale)[-1])


class CatalogTest(unittest.TestCase):
    def test_catalog_consistency(self):
        for key in (*me.BAR_SIGNALS, *me.PLAN_SIGNALS):
            self.assertIn(key, me.SIGNALS)
        self.assertNotIn("top_list", me.BAR_SIGNALS)       # 龙虎榜来自榜单，不是日线算出来的
        for spec in me.THRESHOLD_RULES.values():
            self.assertIn(spec["op"], ("gte", "lte"))
        for key in me.THRESHOLD_RULES:
            self.assertIn("x", me.THRESHOLD_RULES[key]["name"])          # 名称里的 x 会被替换成阈值


if __name__ == "__main__":
    unittest.main()
