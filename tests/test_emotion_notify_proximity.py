"""情绪 2 日防抖、通知静默时段与异动接近度单元测试"""
from datetime import datetime, timedelta, timezone
import unittest

import numpy as np

from app.services import market_emotion as me
from app.services import monitor_engine as eng
from app.services import notify_service as ns


class TestEmotionDebounce(unittest.TestCase):
    def test_two_day_phase_confirmation(self):
        # 首日出现「回落」，上一日正式阶段为「高潮」：当日暂维持「高潮」
        h1 = [{"phase": "高潮", "raw_phase": "高潮"}]
        phase1, note1 = me.confirm_phase("回落", h1)
        self.assertEqual(phase1, "高潮")
        self.assertIn("需连续 2 日", note1)

        # 次日再次「回落」：正式切换为「回落」
        h2 = [{"phase": "高潮", "raw_phase": "回落"}]
        phase2, note2 = me.confirm_phase("回落", h2)
        self.assertEqual(phase2, "回落")
        self.assertIn("连续 2 个交易日", note2)

        # 若次日回到「高潮」，继续保持「高潮」
        phase3, _ = me.confirm_phase("高潮", h2)
        self.assertEqual(phase3, "高潮")


class TestNotifyQuietHours(unittest.TestCase):
    def test_quiet_hours_wrap_midnight(self):
        tz = timezone(timedelta(hours=8))
        self.assertTrue(ns.in_quiet_hours(datetime(2026, 12, 19, 23, 30, tzinfo=tz)))
        self.assertTrue(ns.in_quiet_hours(datetime(2026, 12, 19, 7, 15, tzinfo=tz)))
        self.assertFalse(ns.in_quiet_hours(datetime(2026, 12, 19, 8, 30, tzinfo=tz)))
        self.assertFalse(ns.in_quiet_hours(datetime(2026, 12, 19, 15, 30, tzinfo=tz)))

    def test_config_roundtrip_quiet_hours(self):
        merged, err = ns.normalize_config(ns.default_config(), {
            "quiet_hours": {"enabled": False, "start": "22:30", "end": "08:00"},
        })
        self.assertIsNone(err)
        self.assertEqual(merged["quiet_hours"], {"enabled": False, "start": "22:30", "end": "08:00"})
        pub = ns.public_config(merged)
        self.assertEqual(pub["quiet_hours"]["start"], "22:30")


class TestAbnormalProximity(unittest.TestCase):
    def test_board_aware_thresholds(self):
        closes = np.array([10.0, 10.5, 11.2, 11.8])  # +18% over 3 bars
        main_p = eng.abnormal_fluctuation_proximity(closes, ts_code="600519.SH")
        self.assertEqual(main_p["threshold_pct"], 20.0)
        self.assertEqual(main_p["proximity_pct"], 90.0)
        self.assertTrue(main_p["near_trigger"])

        gem_p = eng.abnormal_fluctuation_proximity(closes, ts_code="300750.SZ")
        self.assertEqual(gem_p["threshold_pct"], 30.0)
        self.assertEqual(gem_p["proximity_pct"], 60.0)
        self.assertFalse(gem_p["near_trigger"])

        st_p = eng.abnormal_fluctuation_proximity(np.array([10.0, 10.3, 10.7, 11.05]), ts_code="600001.SH", is_st=True)
        self.assertEqual(st_p["threshold_pct"], 12.0)
        self.assertTrue(st_p["near_trigger"])


if __name__ == "__main__":
    unittest.main()
