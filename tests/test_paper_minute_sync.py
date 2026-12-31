"""StockMinute 5m 免费数据源抓取、入库、模拟盘同步推演及 Celery 调度测试"""
from __future__ import annotations

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.services.datasource.free_ashare_feeds import (
    _parse_em_minute_klines,
    _parse_tencent_mkline_rows,
    fetch_stock_minute_bars,
)
from app.services.paper_trading import (
    collect_paper_target_codes,
    create_paper_account,
    place_paper_order,
    sync_and_step_active_paper_accounts,
    sync_minute_bars_for_codes,
)
from app.tasks.celery_app import celery_app
from tests.test_wave_c3_capacity_snapshot_paper_mcp import _WaveC3FakeDb


class StockMinuteParsersAndFetchTest(unittest.IsolatedAsyncioTestCase):
    def test_parse_eastmoney_and_tencent_minute_rows(self):
        em_bars = _parse_em_minute_klines([
            "2026-12-25 14:50,1530.0,1531.5,1532.0,1529.0,120,18378000",
            "2026-12-25 14:55,1531.5,1533.0,1534.0,1531.0,150,22995000",
        ])
        self.assertEqual(len(em_bars), 2)
        self.assertEqual(em_bars[0]["trade_time"], "2026-12-25T14:50")
        self.assertEqual(em_bars[1]["close"], 1533.0)
        self.assertAlmostEqual(em_bars[0]["amount"], 18378.0, places=2)

        qq_bars = _parse_tencent_mkline_rows([
            ["20261225145000", "1530.0", "1531.5", "1532.0", "1529.0", "120"],
            ["202612251455", "1531.5", "1533.0", "1534.0", "1531.0", "150"],
        ])
        self.assertEqual(len(qq_bars), 2)
        self.assertEqual(qq_bars[0]["trade_time"], "2026-12-25T14:50")
        self.assertEqual(qq_bars[1]["high"], 1534.0)

    async def test_fetch_stock_minute_bars_fallback_to_tencent(self):
        class _MemCache:
            async def cached(self, _k, _ttl, fn):
                return await fn()

        qq_payload = {
            "data": {
                "sh600519": {
                    "m5": [
                        ["202612251455", "1531.0", "1532.5", "1533.0", "1530.5", "88"],
                    ]
                }
            }
        }
        with (
            patch("app.services.datasource.free_ashare_feeds.get_cache", return_value=_MemCache()),
            patch("app.services.datasource.free_ashare_feeds._em_get_json", new=AsyncMock(side_effect=RuntimeError("em down"))),
            patch("app.services.datasource.free_ashare_feeds._get_json", new=AsyncMock(return_value=qq_payload)),
        ):
            res = await fetch_stock_minute_bars("600519.SH", freq="5m", limit=10)
        self.assertEqual(res["source"], "tencent_m5")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["bars"][0]["close"], 1532.5)


class PaperMinuteSyncPipelineTest(unittest.IsolatedAsyncioTestCase):
    async def test_sync_and_step_switches_source_to_stock_minute_5m(self):
        db = _WaveC3FakeDb()
        acc = await create_paper_account(
            db,
            name="5m同步闭环账户",
            bar_freq="5m",
            initial_capital=500_000.0,
            universe=["600519.SH"],
        )
        await place_paper_order(
            db,
            acc.id,
            ts_code="600519.SH",
            side="buy",
            shares=100,
            fill_price=1530.0,
            bar_time=datetime(2026, 12, 24, 14, 55),
        )

        codes = await collect_paper_target_codes(db, account_id=acc.id)
        self.assertEqual(codes, ["600519.SH"])

        fake_feed = {
            "ts_code": "600519.SH",
            "freq": "5m",
            "source": "eastmoney_5m",
            "count": 2,
            "bars": [
                {
                    "trade_time": "2026-12-25T14:50",
                    "open": 1532.0, "high": 1536.0, "low": 1531.0, "close": 1535.0, "vol": 100, "amount": 15350,
                },
                {
                    "trade_time": "2026-12-25T14:55",
                    "open": 1535.0, "high": 1542.0, "low": 1534.0, "close": 1540.0, "vol": 140, "amount": 21560,
                },
            ],
        }
        with patch("app.services.datasource.free_ashare_feeds.fetch_stock_minute_bars", new=AsyncMock(return_value=fake_feed)):
            res = await sync_and_step_active_paper_accounts(db, account_id=acc.id, limit=20)

        self.assertEqual(res["sync_summary"]["codes_synced"], 1)
        self.assertEqual(res["sync_summary"]["total_inserted"], 2)
        self.assertEqual(res["accounts_stepped"], 1)
        self.assertEqual(res["steps"][0]["data_source"], "stock_minute_5m")
        self.assertEqual(len(db.minutes), 2)

        # 幂等再次同步同样时间点，新增应为 0
        with patch("app.services.datasource.free_ashare_feeds.fetch_stock_minute_bars", new=AsyncMock(return_value=fake_feed)):
            dup_res = await sync_minute_bars_for_codes(db, ["600519.SH"], freq="5m", limit=20)
        self.assertEqual(dup_res["total_inserted"], 0)

    def test_celery_schedule_and_router_endpoints(self):
        self.assertIn("sync-paper-minute-bars-intraday", celery_app.conf.beat_schedule)

        db = _WaveC3FakeDb()

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_superuser=True
        )
        fake_feed = {
            "ts_code": "600519.SH",
            "freq": "5m",
            "source": "eastmoney_5m",
            "count": 1,
            "bars": [
                {
                    "trade_time": "2026-12-25T14:55",
                    "open": 1535.0, "high": 1542.0, "low": 1534.0, "close": 1540.0, "vol": 140, "amount": 21560,
                }
            ],
        }
        try:
            client = TestClient(app)
            with patch(
                "app.services.datasource.free_ashare_feeds.fetch_stock_minute_bars",
                new=AsyncMock(return_value=fake_feed),
            ):
                r1 = client.post(
                    "/api/v1/backtest/paper/sync-minutes",
                    json={"ts_codes": ["600519.SH"], "freq": "5m", "limit": 20},
                )
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.json()["data"]["total_inserted"], 1)

                r2 = client.post(
                    "/api/v1/backtest/paper/accounts",
                    json={"name": "接口5m测试", "bar_freq": "5m", "initial_capital": 200000, "universe": ["600519.SH"]},
                )
                aid = r2.json()["data"]["id"]
                client.post(
                    f"/api/v1/backtest/paper/accounts/{aid}/orders",
                    json={"ts_code": "600519.SH", "side": "buy", "shares": 100},
                )
                r3 = client.post(
                    f"/api/v1/backtest/paper/accounts/{aid}/sync-and-step",
                    json={"auto_signal": False, "limit": 20},
                )
                self.assertEqual(r3.status_code, 200)
                self.assertEqual(r3.json()["data"]["steps"][0]["data_source"], "stock_minute_5m")
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
