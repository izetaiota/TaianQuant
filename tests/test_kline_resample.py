"""K 线多周期聚合（W / M）与 5m 分钟线查询接口回归测试。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.routers.market import _resample_daily_bars


class KlineResampleAndMinuteApiTest(unittest.TestCase):
    def setUp(self):
        self.user = SimpleNamespace(
            id=1, username="admin", is_active=True, is_superuser=True, roles=[]
        )
        app.dependency_overrides[current_user] = lambda: self.user
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_resample_weekly_and_monthly_ohlcv(self):
        # 2026-12-28 (周一) ~ 2026-12-30 (周三)，以及 2027-01-04 (下一周、下个月)
        rows = [
            {
                "ts_code": "600519.SH", "trade_date": "2027-01-04",
                "open": 105.0, "high": 112.0, "low": 104.0, "close": 110.0,
                "pre_close": 106.0, "vol": 300.0, "amount": 32000.0,
            },
            {
                "ts_code": "600519.SH", "trade_date": "2026-12-30",
                "open": 102.0, "high": 108.0, "low": 101.0, "close": 106.0,
                "pre_close": 103.0, "vol": 200.0, "amount": 21000.0,
            },
            {
                "ts_code": "600519.SH", "trade_date": "2026-12-28",
                "open": 100.0, "high": 104.0, "low": 99.0, "close": 103.0,
                "pre_close": 98.0, "vol": 150.0, "amount": 15200.0,
            },
        ]
        weekly = _resample_daily_bars(rows, "W")
        self.assertEqual(len(weekly), 2)
        # 2026-W53 为第 1 组（倒序在 index=1）
        self.assertEqual(weekly[1]["trade_date"], "2026-12-30")
        self.assertEqual(weekly[1]["open"], 100.0)
        self.assertEqual(weekly[1]["high"], 108.0)
        self.assertEqual(weekly[1]["low"], 99.0)
        self.assertEqual(weekly[1]["close"], 106.0)
        self.assertEqual(weekly[1]["vol"], 350.0)
        # 2027-01-04 为第 2 组（倒序在 index=0），pre_close 衔接上周 close 106.0
        self.assertEqual(weekly[0]["trade_date"], "2027-01-04")
        self.assertEqual(weekly[0]["pre_close"], 106.0)
        self.assertEqual(weekly[0]["change"], 4.0)

        monthly = _resample_daily_bars(rows, "M")
        self.assertEqual(len(monthly), 2)
        self.assertEqual(monthly[0]["trade_date"], "2027-01-04")
        self.assertEqual(monthly[1]["trade_date"], "2026-12-30")

    def test_daily_freq_and_minute_endpoints(self):
        fake_daily = [
            SimpleNamespace(
                ts_code="600519.SH", trade_date=datetime(2026, 12, 30).date(),
                open=102.0, high=108.0, low=101.0, close=106.0,
                pre_close=103.0, change=3.0, pct_chg=2.91, vol=200.0, amount=21000.0,
            ),
            SimpleNamespace(
                ts_code="600519.SH", trade_date=datetime(2026, 12, 28).date(),
                open=100.0, high=104.0, low=99.0, close=103.0,
                pre_close=98.0, change=5.0, pct_chg=5.10, vol=150.0, amount=15200.0,
            ),
        ]

        fake_minute = [
            SimpleNamespace(
                ts_code="600519.SH", trade_time=datetime(2026, 12, 30, 14, 55),
                open=105.5, high=106.2, low=105.2, close=106.0, vol=50.0, amount=5300.0,
            ),
        ]

        class _MinuteDb:
            async def execute(self, *args, **kwargs):
                return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: fake_minute))

        async def _override_db():
            yield _MinuteDb()

        app.dependency_overrides[get_db] = _override_db

        with patch("app.routers.market._svc.get_daily", new=AsyncMock(return_value=fake_daily)):
            r_w = self.client.get("/api/v1/market/daily/600519.SH?freq=W&limit=10")
        self.assertEqual(r_w.status_code, 200)
        w_items = r_w.json()["data"]["items"]
        self.assertEqual(len(w_items), 1)
        self.assertEqual(w_items[0]["high"], 108.0)

        r_m = self.client.get("/api/v1/market/minute/600519?limit=10")
        self.assertEqual(r_m.status_code, 200)
        m_items = r_m.json()["data"]["items"]
        self.assertEqual(len(m_items), 1)
        self.assertEqual(m_items[0]["ts_code"], "600519.SH")
        self.assertEqual(m_items[0]["close"], 106.0)
