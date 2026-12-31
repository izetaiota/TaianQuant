"""tushare_service 中纯函数的行为测试（不访问网络与数据库）

运行：python -m unittest discover -s tests -t .
"""
import math
import unittest
from datetime import date

import numpy as np
import pandas as pd

from app.services.tushare_service import _norm_clock, latest_disclosed_period, to_records


class NormClockTest(unittest.TestCase):
    """Tushare 的时间字段写法不统一，必须归一成 HH:MM:SS 才能排序"""

    def test_pads_missing_leading_zero(self):
        self.assertEqual(_norm_clock("94209"), "09:42:09")

    def test_keeps_colon_format(self):
        self.assertEqual(_norm_clock("14:21:42"), "14:21:42")

    def test_numeric_input(self):
        self.assertEqual(_norm_clock(144530.0), "14:45:30")

    def test_missing_values(self):
        self.assertIsNone(_norm_clock(None))
        self.assertIsNone(_norm_clock(float("nan")))
        self.assertIsNone(_norm_clock(np.nan))


class ToRecordsTest(unittest.TestCase):
    """DataFrame → asyncpg 可绑定的 record 列表"""

    def setUp(self):
        self.df = pd.DataFrame({
            "trade_date": ["20261204", "20261204"],
            "ts_code": ["000001.SZ", "000002.SZ"],
            "limit_times": [3.0, np.nan],      # 含空值的整数列会被 pandas 变成 float64
            "open_times": [0, 2],
            "first_time": ["94209", None],
            "close": [10.5, np.nan],
            "extra": ["x", "y"],
        })

    def test_missing_values_become_none_not_nan(self):
        recs = to_records(
            self.df, None,
            date_cols=("trade_date",), int_cols=("limit_times", "open_times"),
            clock_cols=("first_time",),
        )
        self.assertEqual(recs[0]["limit_times"], 3)
        self.assertIs(type(recs[0]["limit_times"]), int)
        self.assertIs(type(recs[0]["open_times"]), int)
        self.assertEqual(recs[0]["first_time"], "09:42:09")
        self.assertEqual(recs[0]["trade_date"], date(2026, 12, 4))

        # asyncpg 既不接受写入整数列的 NaN，也不接受 numpy 标量
        for row in recs:
            for value in row.values():
                self.assertNotIsInstance(value, np.generic)
                self.assertFalse(isinstance(value, float) and math.isnan(value))
        self.assertIsNone(recs[1]["limit_times"])
        self.assertIsNone(recs[1]["close"])
        self.assertIsNone(recs[1]["first_time"])

    def test_columns_align_to_target_list(self):
        recs = to_records(self.df, ["trade_date", "ts_code", "not_in_df"], date_cols=("trade_date",))
        self.assertEqual(list(recs[0].keys()), ["trade_date", "ts_code", "not_in_df"])
        self.assertIsNone(recs[0]["not_in_df"])       # 上游少给的字段补 None，而不是整批失败

    def test_rename(self):
        recs = to_records(self.df, ["limit_type", "ts_code"], rename={"extra": "limit_type"})
        self.assertEqual(recs[0]["limit_type"], "x")

    def test_empty_input(self):
        self.assertEqual(to_records(None), [])
        self.assertEqual(to_records(pd.DataFrame()), [])


class LatestDisclosedPeriodTest(unittest.TestCase):
    """默认报告期必须是「法定披露截止日已过」的最近一个季末"""

    def test_each_point_of_disclosure_season(self):
        cases = {
            date(2026, 1, 1): "20250930",   # 年报要到 4/30 才截止，三季报是最近一个已披露完整的
            date(2026, 4, 1): "20250930",   # 年报季进行中
            date(2026, 5, 1): "20260331",   # 一季报季结束
            date(2026, 9, 1): "20260630",   # 半年报季结束
            date(2026, 11, 1): "20260930",  # 三季报季结束
            date(2026, 12, 31): "20260930",
        }
        for today, expected in cases.items():
            with self.subTest(today=today):
                self.assertEqual(latest_disclosed_period(today), expected)

    def test_every_result_is_a_quarter_end(self):
        for day in range(1, 366):
            today = date(2026, 1, 1) + __import__("datetime").timedelta(days=day - 1)
            period = latest_disclosed_period(today)
            self.assertIn(period[4:], ("0331", "0630", "0930", "1231"))


class DailyAndFinancialVipTest(unittest.IsolatedAsyncioTestCase):
    async def test_sync_daily_all_stocks_resolves_latest_trading_day(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from app.services.tushare_service import TushareService

        svc = TushareService()
        db = MagicMock()
        with (
            patch.object(svc, "resolve_trade_date", new=AsyncMock(return_value=date(2026, 12, 18))) as m_res,
            patch.object(svc, "sync_daily", new=AsyncMock(return_value=5578)) as m_sync,
        ):
            cnt = await svc.sync_daily_all_stocks(db, trade_date=None)
            self.assertEqual(cnt, 5578)
            m_res.assert_awaited_once_with(db, None)
            m_sync.assert_awaited_once_with(db, trade_date="20261218")

    async def test_sync_financial_period_vip_paginates_and_deduplicates(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from app.services.tushare_service import TushareService

        svc = TushareService()
        db = MagicMock()
        fake_df = pd.DataFrame([
            {"ts_code": "000001.SZ", "end_date": "20260930", "report_type": None, "n_income": 100.0},
            {"ts_code": "000001.SZ", "end_date": "20260930", "report_type": "1", "n_income": 120.0},
        ])
        with (
            patch.object(svc, "_fetch_vip_period_all", new=AsyncMock(return_value=fake_df)),
            patch("app.services.tushare_service.upsert_model", new=AsyncMock(side_effect=lambda _d, _m, df, *_a, **_kw: len(df))) as m_up,
        ):
            counts = await svc.sync_financial_period_vip(db, "20260930")
            self.assertEqual(counts["income_records"], 1)
            self.assertEqual(counts["balance_records"], 1)
            self.assertEqual(counts["fina_indicator_records"], 1)
            self.assertEqual(counts["cashflow_records"], 1)
            self.assertEqual(m_up.await_count, 4)

    def test_to_records_drops_numeric_overflow(self):
        df = pd.DataFrame([
            {"ts_code": "600072.SH", "q_sales_yoy": 2629162859.43, "roe": 12.34567},
            {"ts_code": "000001.SZ", "q_sales_yoy": 99999999.99999, "roe": -15.5},
        ])
        recs = to_records(
            df,
            ["ts_code", "q_sales_yoy", "roe"],
            numeric_limits={"q_sales_yoy": (10**8, 4), "roe": (10**6, 4)},
        )
        self.assertIsNone(recs[0]["q_sales_yoy"])
        self.assertEqual(recs[0]["roe"], 12.3457)
        self.assertIsNone(recs[1]["q_sales_yoy"])  # rounds to 1e8 -> out of range
        self.assertEqual(recs[1]["roe"], -15.5)


if __name__ == "__main__":
    unittest.main()
