"""P2 测试：回测追高上限 P_max / 风险定仓 / 单K冲突计数 + 盘前7要素计划与三本账 + 个股结构API。"""
import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.strategy import StockTradePlan, TradeReviewLedger
from app.routers.auth import current_user
from app.services.backtest_service import BacktestEngine


class BacktestChaseCapAndAmbiguityTest(unittest.TestCase):
    def test_chase_cap_skips_high_open_and_tracks_ambiguous_bar(self):
        n = 70
        dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
        # 先构造 bar 5 处的前期阻力峰值(22.4)、bar 10..54 的 18..20 平台及推动低点
        wave = [
            19.0, 19.4, 20.1, 21.0, 21.8, 22.4, 21.5, 20.3, 19.1, 18.4,
            18.1, 18.8, 19.7, 20.0, 19.2, 18.3, 18.0, 18.7, 19.6, 20.0,
        ]
        closes = [wave[i] if i < 20 else (19.0 + (i % 4) * 0.25) for i in range(n)]
        # 第 55 根信号买入，第 56 根跳空高开到 22.05（贴近 22.4 阻力，Space/Risk < 2.0）
        closes[55] = 20.2
        opens = list(closes)
        opens[56] = 22.05
        closes[56] = 22.10
        highs = [c + 0.2 for c in closes]
        lows = [c - 0.2 for c in closes]
        vols = [20000.0] * n

        df = pd.DataFrame({
            "open": opens, "high": highs, "low": lows, "close": closes, "vol": vols,
        }, index=dates)
        sigs = pd.Series(0, index=dates)
        sigs.iloc[55] = 1
        sigs.iloc[62] = -1

        engine = BacktestEngine()
        # 开启 chase_cap_space_risk=2.0 时，高开跳近前高被过滤跳过
        m_cap = engine._run_backtest(
            df, sigs, 100000.0, fill_mode="next_open", stop_loss_pct=0.05, chase_cap_space_risk=2.0
        )
        self.assertEqual(m_cap["trade_count"], 0)
        self.assertGreaterEqual(m_cap["skipped_chase_cap"], 1)

        # 关闭追高上限后正常成交，且当某根 K 线同时大幅向下扫穿止损并向上冲高时累计顺序未明计数
        df2 = df.copy()
        df2.loc[dates[58], "low"] = 18.0   # 远低于 22.05 * 0.95
        df2.loc[dates[58], "high"] = 23.0  # 同时冲高到前期阻力之上
        m_free = engine._run_backtest(
            df2, sigs, 100000.0, fill_mode="next_open", stop_loss_pct=0.05, chase_cap_space_risk=None
        )
        self.assertEqual(m_free["trade_count"], 1)
        self.assertGreaterEqual(m_free["ambiguous_intraday_order_count"], 1)


class _FakePlanDb:
    def __init__(self):
        self.plans: dict[int, StockTradePlan] = {}
        self.reviews: list[TradeReviewLedger] = []
        self._next_id = 1

    async def execute(self, stmt, *args, **kwargs):
        sql = str(stmt)
        if "FROM stock_trade_plan" in sql:
            # 区分详情查找与列表
            rows = list(self.plans.values())
            first = rows[0] if rows else None
            return SimpleNamespace(
                scalar_one_or_none=lambda: first,
                scalars=lambda: SimpleNamespace(all=lambda: rows),
            )
        if "FROM trade_review_ledger" in sql:
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.reviews))
        return SimpleNamespace(scalar_one_or_none=lambda: None, scalars=lambda: SimpleNamespace(all=lambda: []))

    def add(self, obj):
        if isinstance(obj, StockTradePlan):
            if obj.id is None:
                obj.id = self._next_id
                self._next_id += 1
            if not obj.status:
                obj.status = "pending"
            self.plans[obj.id] = obj
        elif isinstance(obj, TradeReviewLedger):
            if obj.id is None:
                obj.id = self._next_id
                self._next_id += 1
            self.reviews.append(obj)

    async def commit(self):
        pass

    async def refresh(self, obj):
        pass


class TradePlanThreeLedgersAndStructureApiTest(unittest.TestCase):
    def setUp(self):
        self.fake_db = _FakePlanDb()

        async def _override_db():
            yield self.fake_db

        self.user = SimpleNamespace(
            id=1, username="zetaiota", is_active=True, is_superuser=True,
            roles=[SimpleNamespace(code="R_SUPER")],
        )
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[current_user] = lambda: self.user
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_trade_plan_and_three_ledgers_flow(self):
        r1 = self.client.post("/api/v1/backtest/trade-plans", json={
            "ts_code": "600519",
            "name": "贵州茅台",
            "plan_date": "2026-12-25",
            "entry_price": 1500.0,
            "invalidation_price": 1450.0,
            "first_resistance": 1650.0,
            "risk_budget_yuan": 10000.0,
            "skip_conditions": "高开超过 P_max 直接放弃",
            "counter_hypothesis": "若收破 1450 则推动结构失效",
        })
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()["data"]
        self.assertEqual(d1["ts_code"], "600519.SH")
        self.assertAlmostEqual(d1["space_risk_ratio"], 3.0, places=2)
        # P_max = (1650 + 2 * 1450) / 3 = 1516.6667
        self.assertAlmostEqual(d1["max_entry_price"], 1516.6667, places=3)
        # 10000 / 50 = 200 股
        self.assertEqual(d1["suggested_shares_100"], 200)

        r2 = self.client.post(f"/api/v1/backtest/trade-plans/{d1['id']}/review", json={
            "review_date": "2026-12-28",
            "signal_outcome": "hit_target_first",
            "planned_entry_price": 1500.0,
            "actual_fill_price": 1503.0,
            "actual_shares": 200,
            "exit_price": 1645.0,
            "pnl_pct": 9.45,
            "rule_adherence": "rule_win",
            "deviation_note": "严格按回踩触发执行",
        })
        self.assertEqual(r2.status_code, 200)
        self.assertAlmostEqual(r2.json()["data"]["slippage_bps"], 20.0, places=2)

        r3 = self.client.get("/api/v1/backtest/trade-plans")
        self.assertEqual(r3.status_code, 200)
        ledgers = r3.json()["data"]["three_ledgers_summary"]
        self.assertEqual(ledgers["signal_ledger"]["hit_target_first"], 1)
        self.assertEqual(ledgers["discipline_ledger"]["rule_win"], 1)

    def test_market_structure_endpoint(self):
        n = 45
        dates = [date(2026, 2, 1) + timedelta(days=i) for i in range(n)]
        df = pd.DataFrame({
            "date": dates,
            "open": [19.0 + (i % 5) * 0.2 for i in range(n)],
            "high": [19.5 + (i % 5) * 0.2 for i in range(n)],
            "low": [18.5 + (i % 5) * 0.2 for i in range(n)],
            "close": [19.1 + (i % 5) * 0.2 for i in range(n)],
            "vol": [50000.0] * n,
            "amount": [100000.0] * n,
        })
        df.attrs["adjusted_mode"] = "qfq"
        with patch("app.services.structure_engine.load_qfq_daily_frame", new=AsyncMock(return_value=df)):
            r = self.client.get("/api/v1/market/stock/600519/structure")
        self.assertEqual(r.status_code, 200)
        data = r.json()["data"]
        self.assertTrue(data["available"])
        self.assertEqual(data["ts_code"], "600519.SH")
        self.assertIn("peer_norm_rows", data)


if __name__ == "__main__":
    unittest.main()
