"""方案二单元测试：固定风险仓位测算、Sequoia-X 六大量价形态、Tushare 报错分类"""
from datetime import date, timedelta
import unittest

import numpy as np
import pandas as pd

from app.services import monitor_engine as me
from app.services.stock_analysis.validation import compute_position_sizing
from app.services.tushare_service import TushareNonRetriableError, classify_tushare_error
from app.tasks.sync_tasks import _retry_or_abort


def _make_df(
    closes: list[float],
    *,
    opens: list[float] | None = None,
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    vols: list[float] | None = None,
    amounts: list[float] | None = None,
    ts_code: str = "600519.SH",
) -> pd.DataFrame:
    n = len(closes)
    start = date(2026, 1, 1)
    return pd.DataFrame(
        {
            "ts_code": [ts_code] * n,
            "trade_date": [start + timedelta(days=i) for i in range(n)],
            "open": [float(x) for x in (opens or closes)],
            "high": [float(x) for x in (highs or closes)],
            "low": [float(x) for x in (lows or closes)],
            "close": [float(x) for x in closes],
            "vol": [float(x) for x in (vols or [1000.0] * n)],
            "amount": [float(x) for x in (amounts or [1000.0] * n)],
            "pct_chg": [0.0] * n,
        }
    )


class TestPositionSizing(unittest.TestCase):
    def test_risk_based_and_capped_sizing(self):
        # 10 万资金，1% 风险预算=1000，入场 10 止损 9 => 1000 股（占 10%，未触及 20% 上限）
        s1 = compute_position_sizing(10.0, 9.0, capital=100_000.0, risk_pct=0.01)
        self.assertEqual(s1["suggested_shares"], 1000)
        self.assertFalse(s1["capped_by_limit"])
        self.assertEqual(s1["max_loss_amount"], 1000.0)

        # 极窄止损（10 -> 9.8）风险可买 5000 股，但受 20% 单标的上限约束只能买 2000 股
        s2 = compute_position_sizing(10.0, 9.8, capital=100_000.0, risk_pct=0.01, max_position_pct=0.20)
        self.assertEqual(s2["suggested_shares"], 2000)
        self.assertTrue(s2["capped_by_limit"])
        self.assertEqual(s2["position_pct"], 20.0)

        # 高价茅台 1500 元，10 万资金 20% 上限仅 2 万，不足 1 手（100 股）=> 0 股
        s3 = compute_position_sizing(1500.0, 1400.0, capital=100_000.0)
        self.assertEqual(s3["suggested_shares"], 0)


class TestSequoiaPatterns(unittest.TestCase):
    def test_turtle_breakout_requires_amount_100m(self):
        closes = [10.0] * 79 + [12.0]
        opens = [10.0] * 79 + [11.2]
        # 成交额仅 5000 万（50_000 千元）不触发
        df_low_amt = _make_df(closes, opens=opens, amounts=[50_000.0] * 80)
        self.assertNotIn("turtle_breakout", me.fired_on_last_bar(df_low_amt))
        # 成交额 1.5 亿（150_000 千元）触发
        df_hi_amt = _make_df(closes, opens=opens, amounts=[50_000.0] * 79 + [150_000.0])
        self.assertIn("turtle_breakout", me.fired_on_last_bar(df_hi_amt))

    def test_ma_vol_surge(self):
        closes = [100.0] * 79 + [150.0]
        vols = [1000.0] * 79 + [2000.0]
        self.assertIn("ma_vol_surge", me.fired_on_last_bar(_make_df(closes, vols=vols)))

    def test_high_tight_flag(self):
        # 前30天从 10 拉升到 20，后10天在 18~19.5 窄幅极度缩量整理
        pre = [10.0] * 30
        rally = [10.0 + i * 0.5 for i in range(20)]  # 到 19.5，high 20
        cons = [18.5 if i % 2 == 0 else 19.0 for i in range(15)]
        closes = pre + rally + cons
        highs = closes[:-10] + [19.4] * 10
        lows = closes[:-10] + [18.2] * 10
        highs[-15] = 20.5  # 40 日内最高 20.5，low 10.0 -> 比值 > 1.6；10 日最高/最低 19.4/18.2 < 1.15
        lows[-39] = 10.0
        vols = [2000.0] * (len(closes) - 1) + [500.0]
        df = _make_df(closes, highs=highs, lows=lows, vols=vols)
        self.assertIn("high_tight_flag", me.fired_on_last_bar(df))

    def test_limit_up_washout_board_aware(self):
        base = [10.0] * 60
        # 创业板 300750.SZ：昨涨仅 10% 不算涨停，不应误触发涨停洗盘
        closes_cyb = base + [11.0, 10.8]
        opens_cyb = base + [10.1, 11.2]
        lows_cyb = base + [10.0, 11.0]
        vols = [1000.0] * 61 + [3000.0]
        df_cyb = _make_df(closes_cyb, opens=opens_cyb, lows=lows_cyb, vols=vols, ts_code="300750.SZ")
        self.assertNotIn("limit_up_washout", me.fired_on_last_bar(df_cyb))

        # 主板 600519.SH：昨涨 10% 涨停，今日冲高收阴放 2 倍量且低点守住昨收 => 触发
        df_main = _make_df(closes_cyb, opens=opens_cyb, lows=lows_cyb, vols=vols, ts_code="600519.SH")
        self.assertIn("limit_up_washout", me.fired_on_last_bar(df_main))

    def test_uptrend_limit_down_and_rps(self):
        # 上升趋势：60 日匀速上涨使昨 MA20 > MA60，最后一日跌停+2倍量
        closes = [10.0 + i * 0.2 for i in range(125)]
        closes[-1] = round(closes[-2] * 0.895, 2)
        vols = [1000.0] * 124 + [2500.0]
        df = _make_df(closes, vols=vols, ts_code="600519.SH")
        self.assertIn("uptrend_limit_down", me.fired_on_last_bar(df))

        closes2 = [10.0 + i * 0.2 for i in range(125)]
        df2 = _make_df(closes2, ts_code="600519.SH")
        self.assertIn("rps_breakout", me.fired_on_last_bar(df2, rps_hit_last=True))


class TestTushareErrorClassification(unittest.TestCase):
    def test_classify_errors(self):
        self.assertEqual(classify_tushare_error(TushareNonRetriableError("bad")), "auth")
        self.assertEqual(classify_tushare_error(RuntimeError("抱歉，您没有访问该接口的权限")), "auth")
        self.assertEqual(classify_tushare_error(RuntimeError("抱歉，您每分钟最多访问该接口200次")), "rate_limit")
        self.assertEqual(classify_tushare_error(TimeoutError("read timed out")), "transient")

    def test_retry_or_abort_stops_on_auth(self):
        class _DummyReq:
            retries = 0

        class _DummyTask:
            request = _DummyReq()
            retried = False

            def retry(self, **kwargs):
                self.retried = True
                raise RuntimeError("should not retry auth")

        t = _DummyTask()
        res = _retry_or_abort(t, RuntimeError("您的 token 无效或积分不足"), context="test")
        self.assertEqual(res["reason"], "non_retriable:auth")
        self.assertFalse(t.retried)


if __name__ == "__main__":
    unittest.main()
