"""Wave C3 集成测试：ADV 容量递延 + SHA-256 冻结快照零联网复跑 + 5m/1D Paper/Shadow 模拟盘 + 只读 MCP 桥接"""
from __future__ import annotations

import copy
import json
import unittest
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.mcp_server import MCP_TOOL_REGISTRY, READONLY_TOOL_NAMES, TOOLS, execute_readonly_tool, handle_mcp_message
from app.models.market import IndexDaily, StockDaily, StockMinute
from app.models.strategy import BacktestSnapshot, PaperAccount, PaperNavLog, PaperOrder, PaperPosition
from app.routers.auth import current_user
from app.services.backtest_service import BacktestEngine
from app.services.backtest_snapshot import build_frozen_snapshot, verify_and_replay_snapshot
from app.services.paper_trading import (
    aggregate_minute_bars_5m,
    create_paper_account,
    get_paper_account_detail,
    load_latest_paper_quotes,
    place_paper_order,
    step_paper_account,
)


def _make_daily_df(n: int = 45, *, base_price: float = 20.0, vol_lots: float = 100.0) -> pd.DataFrame:
    dates = [date(2026, 3, 2) + timedelta(days=i) for i in range(n)]
    closes = [base_price + i * 0.25 + np.sin(i / 3.0) * 0.4 for i in range(n)]
    opens = [c * 0.998 for c in closes]
    highs = [c * 1.015 for c in closes]
    lows = [c * 0.985 for c in closes]
    vols = [vol_lots] * n
    # amount unit: 千元
    amounts = [c * v * 0.1 for c, v in zip(closes, vols)]
    return pd.DataFrame(
        {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "vol": vols,
            "amount": amounts,
            "pct_chg": [0.5] * n,
        },
        index=dates,
    )


class _WaveC3FakeDb:
    def __init__(self):
        self.accounts: list[PaperAccount] = []
        self.positions: list[PaperPosition] = []
        self.orders: list[PaperOrder] = []
        self.nav_logs: list[PaperNavLog] = []
        self.snapshots: list[BacktestSnapshot] = []
        self.minutes: list[StockMinute] = []
        self.dailies: list[StockDaily] = []
        self.indices: list[IndexDaily] = []
        self._id_seq = 100
        self.dirty: set = set()

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            self._id_seq += 1
            obj.id = self._id_seq
        if isinstance(obj, PaperAccount):
            if obj.created_at is None:
                obj.created_at = datetime(2026, 8, 10, 9, 30)
            self.accounts.append(obj)
        elif isinstance(obj, PaperPosition):
            self.positions.append(obj)
        elif isinstance(obj, PaperOrder):
            self.orders.append(obj)
        elif isinstance(obj, PaperNavLog):
            self.nav_logs.append(obj)
        elif isinstance(obj, BacktestSnapshot):
            if obj.created_at is None:
                obj.created_at = datetime(2026, 8, 10, 15, 0)
            self.snapshots.append(obj)
        elif isinstance(obj, StockMinute):
            self.minutes.append(obj)

    async def commit(self):
        pass

    async def flush(self):
        pass

    async def refresh(self, obj):
        pass

    async def execute(self, stmt, *args, **kwargs):
        sql = str(stmt)
        params = stmt.compile().params if hasattr(stmt, "compile") else {}

        def _res(items):
            return SimpleNamespace(
                scalar_one_or_none=lambda: (items[0] if items else None),
                scalars=lambda: SimpleNamespace(all=lambda: list(items)),
            )

        if "FROM backtest_snapshot" in sql:
            tid = next((v for k, v in params.items() if "task_id" in k), None)
            rows = [s for s in self.snapshots if tid is None or s.task_id == tid]
            return _res(rows)

        if "FROM paper_account" in sql:
            aid = next((v for k, v in params.items() if k.startswith("id")), None)
            nm = next((v for k, v in params.items() if "name" in k), None)
            rows = self.accounts
            if aid is not None:
                rows = [a for a in rows if a.id == aid]
            if nm is not None:
                rows = [a for a in rows if a.name == nm]
            return _res(rows)

        if "FROM paper_position" in sql:
            aid = next((v for k, v in params.items() if "account_id" in k), None)
            code = next((v for k, v in params.items() if "ts_code" in k), None)
            rows = [
                p for p in self.positions
                if (
                    aid is None
                    or (p.account_id in aid if isinstance(aid, (list, tuple, set)) else p.account_id == aid)
                )
                and (code is None or p.ts_code == code)
            ]
            if "shares >" in sql:
                rows = [p for p in rows if (p.shares or 0) > 0]
            return _res(rows)

        if "FROM paper_order" in sql:
            aid = next((v for k, v in params.items() if "account_id" in k), None)
            rows = [o for o in self.orders if aid is None or o.account_id == aid]
            return _res(list(reversed(rows)))

        if "FROM paper_nav_log" in sql:
            aid = next((v for k, v in params.items() if "account_id" in k), None)
            rows = sorted([l for l in self.nav_logs if aid is None or l.account_id == aid], key=lambda x: x.snap_time)
            return _res(rows)

        if "FROM stock_minute" in sql:
            code = next((v for k, v in params.items() if "ts_code" in k), None)
            t_param = next((v for k, v in params.items() if "trade_time" in k), None)
            rows = [
                m for m in self.minutes
                if (code is None or m.ts_code == code)
                and (
                    t_param is None
                    or (m.trade_time in t_param if isinstance(t_param, (list, tuple, set)) else m.trade_time <= t_param)
                )
            ]
            rows.sort(key=lambda x: x.trade_time, reverse=True)
            if sql.lstrip().startswith("SELECT stock_minute.trade_time"):
                return _res([m.trade_time for m in rows])
            return _res(rows)

        if "FROM stock_daily" in sql:
            code = next((v for k, v in params.items() if "ts_code" in k), None)
            rows = [d for d in self.dailies if code is None or d.ts_code == code]
            rows.sort(key=lambda x: x.trade_date, reverse=True)
            return _res(rows)

        if "FROM index_daily" in sql:
            code = next((v for k, v in params.items() if "ts_code" in k), None)
            td_lim = next((v for k, v in params.items() if "trade_date" in k), None)
            rows = sorted(
                [
                    r for r in self.indices
                    if (code is None or r.ts_code == code) and (td_lim is None or r.trade_date <= td_lim)
                ],
                key=lambda x: x.trade_date,
            )
            if "DESC" in sql.upper():
                rows = list(reversed(rows))
            return _res(rows)

        return _res([])


class AdvCapacityAndSnapshotTest(unittest.TestCase):
    def test_adv_deferral_caps_daily_order_and_defers_remainder(self):
        engine = BacktestEngine()
        # 20 万成交额（vol_lots=100, close~20 => 20万元），100万组合单股目标约47.5万，按 max_adv_pct=0.25 每日仅可成交5万 -> 触发多次递延
        df_a = _make_daily_df(45, base_price=20.0, vol_lots=100.0)
        df_b = _make_daily_df(45, base_price=22.0, vol_lots=120.0)
        sig_a = pd.Series(0.0, index=df_a.index)
        sig_b = pd.Series(0.0, index=df_b.index)
        sig_a.iloc[5] = 2.0
        sig_b.iloc[5] = 1.5
        sig_a.iloc[30] = -1.0
        sig_b.iloc[30] = -1.0

        m_adv = engine._simulate_portfolio(
            {"600519.SH": df_a, "000858.SZ": df_b},
            {"600519.SH": sig_a, "000858.SZ": sig_b},
            1_000_000.0,
            max_positions=2,
            max_total_exposure=0.95,
            max_adv_pct=0.25,
            adv_lookback=10,
        )
        cap = m_adv["capacity_summary"]
        self.assertTrue(cap["adv_enabled"])
        self.assertGreater(cap["deferred_order_count"], 0)
        self.assertGreater(cap["deferred_buy_slices"], 0)
        self.assertGreater(cap["avg_participation_pct"], 0.0)
        self.assertLessEqual(cap["max_participation_pct"], 25.001)

    def test_sha256_snapshot_zero_network_replay_and_tamper_detection(self):
        engine = BacktestEngine()
        df_a = _make_daily_df(45, base_price=15.0, vol_lots=800.0)
        df_b = _make_daily_df(45, base_price=18.0, vol_lots=900.0)
        sig_a = pd.Series(0.0, index=df_a.index)
        sig_b = pd.Series(0.0, index=df_b.index)
        sig_a.iloc[4] = 1.0
        sig_b.iloc[4] = 1.0
        sig_a.iloc[28] = -1.0
        sig_b.iloc[28] = -1.0

        cfg = {
            "initial_capital": 500_000.0,
            "max_positions": 2,
            "max_total_exposure": 0.90,
            "sizing_mode": "equal",
            "fill_mode": "next_open",
            "commission_rate": 0.00025,
            "stamp_duty_rate": 0.0005,
            "slippage": 0.001,
            "max_adv_pct": 0.30,
            "adv_lookback": 10,
        }
        metrics = engine._simulate_portfolio(
            {"600519.SH": df_a, "000858.SZ": df_b},
            {"600519.SH": sig_a, "000858.SZ": sig_b},
            cfg["initial_capital"],
            max_positions=cfg["max_positions"],
            max_total_exposure=cfg["max_total_exposure"],
            sizing_mode=cfg["sizing_mode"],
            fill_mode=cfg["fill_mode"],
            commission_rate=cfg["commission_rate"],
            stamp_duty_rate=cfg["stamp_duty_rate"],
            slippage=cfg["slippage"],
            max_adv_pct=cfg["max_adv_pct"],
            adv_lookback=cfg["adv_lookback"],
        )
        snap_hash, payload = build_frozen_snapshot(
            mode="portfolio",
            dfs_by_code={"600519.SH": df_a, "000858.SZ": df_b},
            signals_by_code={"600519.SH": sig_a, "000858.SZ": sig_b},
            config=cfg,
            expected_metrics=metrics,
        )
        replay = verify_and_replay_snapshot(payload, snap_hash)
        self.assertTrue(replay["verified"])
        self.assertTrue(replay["hash_matched"])
        self.assertTrue(replay["exact_match"])
        self.assertEqual(replay["replayed_summary"]["trade_count"], replay["expected_summary"]["trade_count"])

        tampered = copy.deepcopy(payload)
        tampered["bars_by_code"]["600519.SH"][0]["close"] += 1.0
        with self.assertRaises(ValueError):
            verify_and_replay_snapshot(tampered, snap_hash)


class PaperShadowAndMcpTest(unittest.IsolatedAsyncioTestCase):
    async def test_5m_minute_aggregation_and_paper_t1_shadow_step(self):
        # 1) 验证 1m -> 5m OHLCV 聚合正确性
        raw_mins = [
            StockMinute(
                ts_code="600519.SH",
                trade_time=datetime(2026, 8, 10, 9, 31),
                open=Decimal("100.0"), high=Decimal("102.0"), low=Decimal("99.5"), close=Decimal("101.0"),
                vol=Decimal("50"), amount=Decimal("505"),
            ),
            StockMinute(
                ts_code="600519.SH",
                trade_time=datetime(2026, 8, 10, 9, 33),
                open=Decimal("101.0"), high=Decimal("104.0"), low=Decimal("100.5"), close=Decimal("103.5"),
                vol=Decimal("80"), amount=Decimal("820"),
            ),
        ]
        agg = aggregate_minute_bars_5m(raw_mins)
        self.assertEqual(len(agg), 1)
        self.assertEqual(agg[0]["bar_time"], datetime(2026, 8, 10, 9, 30))
        self.assertEqual(agg[0]["open"], 100.0)
        self.assertEqual(agg[0]["high"], 104.0)
        self.assertEqual(agg[0]["low"], 99.5)
        self.assertEqual(agg[0]["close"], 103.5)
        self.assertEqual(agg[0]["vol"], 130.0)
        self.assertEqual(agg[0]["data_source"], "stock_minute_agg_5m")

        # 2) 验证模拟盘 5m StockMinute + 1D 回退 + T+1 限制 + Shadow 偏离计算
        db = _WaveC3FakeDb()
        db.minutes.extend(raw_mins)
        db.dailies.append(
            StockDaily(
                ts_code="000858.SZ",
                trade_date=date(2026, 8, 10),
                open=Decimal("130"), high=Decimal("132"), low=Decimal("129"), close=Decimal("131"),
                pct_chg=Decimal("1.0"), vol=Decimal("1000"), amount=Decimal("13100"),
            )
        )
        db.indices.extend([
            IndexDaily(ts_code="000001.SH", trade_date=date(2026, 8, 10), close=Decimal("3200.0")),
            IndexDaily(ts_code="000001.SH", trade_date=date(2026, 8, 11), close=Decimal("3264.0")),
        ])

        acc = await create_paper_account(db, name="5m验证账户", bar_freq="5m", initial_capital=500_000.0)
        quotes = await load_latest_paper_quotes(
            db, ["600519.SH", "000858.SZ"], bar_freq="5m", as_of_time=datetime(2026, 8, 10, 10, 0)
        )
        self.assertEqual(quotes["600519.SH"]["data_source"], "stock_minute_agg_5m")
        self.assertEqual(quotes["000858.SZ"]["data_source"], "stock_daily_fallback")

        buy_res = await place_paper_order(
            db, acc.id, ts_code="600519.SH", side="buy", shares=200, bar_time=datetime(2026, 8, 10, 9, 34)
        )
        self.assertEqual(buy_res["data_source"], "stock_minute_agg_5m")
        # 买入成交后即使未执行 step，总权益与净值也应立即计入持仓市值（不可仅按现金算成 0.9x）
        self.assertGreater(buy_res["total_equity"], buy_res["cash"])
        self.assertGreater(buy_res["nav"], 0.99)

        # 同日买入当日卖出应触发 A 股 T+1 拒单
        with self.assertRaises(ValueError):
            await place_paper_order(
                db, acc.id, ts_code="600519.SH", side="sell", shares=100, bar_time=datetime(2026, 8, 10, 14, 50)
            )

        # 次日 StockMinute 涨到 110.0 后 step，解锁 T+1 且产出影子对比与净值偏离
        db.minutes.append(
            StockMinute(
                ts_code="600519.SH",
                trade_time=datetime(2026, 8, 11, 9, 35),
                open=Decimal("108.0"), high=Decimal("111.0"), low=Decimal("107.5"), close=Decimal("110.0"),
                vol=Decimal("120"), amount=Decimal("1320"),
            )
        )
        step_res = await step_paper_account(
            db, acc.id, bar_freq="5m", as_of_time=datetime(2026, 8, 11, 9, 35)
        )
        self.assertEqual(step_res["data_source"], "stock_minute_5m")
        self.assertAlmostEqual(step_res["shadow_nav"], 3264.0 / 3200.0, places=4)
        self.assertIsNotNone(step_res["nav_diff_pct"])

        detail = await get_paper_account_detail(db, acc.id)
        self.assertEqual(detail["positions"][0]["available_shares"], 200)
        self.assertGreaterEqual(len(detail["nav_logs"]), 2)

    async def test_mcp_exposes_and_executes_wave_c3_readonly_tools(self):
        for tname in ("get_stock_structure", "get_stock_evidence_pack", "get_thesis_reviews", "get_paper_account_shadow"):
            self.assertIn(tname, READONLY_TOOL_NAMES)
            contract = MCP_TOOL_REGISTRY.get(tname)
            self.assertTrue(contract.is_readonly)

        db = _WaveC3FakeDb()
        await create_paper_account(db, name="MCP只读模拟盘", bar_freq="1D", initial_capital=100_000.0)

        @asynccontextmanager
        async def _fake_session():
            yield db

        resp_paper = await handle_mcp_message(
            {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "get_paper_account_shadow", "arguments": {}}},
            session_factory=_fake_session,
        )
        self.assertFalse(resp_paper["result"]["isError"])
        paper_json = json.loads(resp_paper["result"]["content"][0]["text"])
        self.assertEqual(len(paper_json["accounts"]), 1)

        sample_df = _make_daily_df(75, base_price=25.0, vol_lots=500.0)
        with patch("app.services.structure_engine.load_qfq_daily_frame", new=AsyncMock(return_value=sample_df)):
            struct_out = await execute_readonly_tool("get_stock_structure", {"ts_code": "600519.SH"}, db)
        self.assertTrue(struct_out["structure"]["available"])
        self.assertIn("600519.SH", struct_out["summary_text"])

        fake_pack = SimpleNamespace(
            latest_trade_date=date(2026, 8, 10),
            missing=[],
            to_dicts=lambda: [{"anchor": "E01", "title": "行情"}],
            to_prompt=lambda: "[E01] 行情摘要",
        )
        with patch("app.services.stock_analysis.evidence.build_evidence", new=AsyncMock(return_value=fake_pack)):
            ev_out = await execute_readonly_tool("get_stock_evidence_pack", {"ts_code": "600519.SH", "depth": "quick"}, db)
        self.assertEqual(ev_out["items"][0]["anchor"], "E01")
        self.assertEqual(ev_out["prompt_digest"], "[E01] 行情摘要")

    def test_snapshot_replay_and_paper_router_endpoints(self):
        db = _WaveC3FakeDb()
        df_a = _make_daily_df(35, base_price=10.0, vol_lots=400.0)
        sig_a = pd.Series(0.0, index=df_a.index)
        sig_a.iloc[3] = 1.0
        sig_a.iloc[25] = -1.0
        cfg = {
            "initial_capital": 200_000.0,
            "fill_mode": "next_open",
            "commission_rate": 0.00025,
            "stamp_duty_rate": 0.0005,
            "slippage": 0.001,
        }
        metrics = BacktestEngine()._run_backtest(
            df_a,
            sig_a,
            cfg["initial_capital"],
            commission_rate=cfg["commission_rate"],
            stamp_duty_rate=cfg["stamp_duty_rate"],
            slippage=cfg["slippage"],
            fill_mode=cfg["fill_mode"],
        )
        snap_hash, payload = build_frozen_snapshot(
            mode="single",
            dfs_by_code={"600519.SH": df_a},
            signals_by_code={"600519.SH": sig_a},
            config=cfg,
            expected_metrics=metrics,
        )
        db.snapshots.append(
            BacktestSnapshot(id=1, task_id=88, snapshot_hash=snap_hash, mode="single", payload=payload, created_at=datetime(2026, 8, 10, 15, 0))
        )
        db.indices.append(IndexDaily(ts_code="000001.SH", trade_date=date(2026, 8, 10), close=Decimal("3200")))

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_superuser=True
        )
        try:
            client = TestClient(app)
            r1 = client.post("/api/v1/backtest/tasks/88/replay-snapshot")
            self.assertEqual(r1.status_code, 200)
            self.assertTrue(r1.json()["data"]["exact_match"])

            r2 = client.post(
                "/api/v1/backtest/paper/accounts",
                json={"name": "路由测试模拟盘", "bar_freq": "5m", "initial_capital": 300000},
            )
            self.assertEqual(r2.status_code, 200)
            aid = r2.json()["data"]["id"]

            r3 = client.post(
                f"/api/v1/backtest/paper/accounts/{aid}/orders",
                json={"ts_code": "600519.SH", "side": "buy", "shares": 100, "fill_price": 150.0},
            )
            self.assertEqual(r3.status_code, 200)

            r4 = client.post(
                f"/api/v1/backtest/paper/accounts/{aid}/step",
                json={"bar_freq": "1D", "shadow_nav_override": 1.02},
            )
            self.assertEqual(r4.status_code, 200)
            self.assertEqual(r4.json()["data"]["shadow_nav"], 1.02)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
