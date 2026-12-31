"""Wave C2 单元测试：1M/3M/6M 无后见复核与策略实盘衰减迟滞状态机。"""
import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.services.strategy_decay import evaluate_strategy_decay
from app.services.thesis_review import (
    evaluate_thesis_milestones,
    reconcile_trade_plan_and_report_theses,
)


def _exec_res(*, scalar=None, scalars=None, all_rows=None):
    return SimpleNamespace(
        scalar_one_or_none=lambda: scalar,
        scalar=lambda: scalar,
        scalars=lambda: SimpleNamespace(all=lambda: (scalars or [])),
        all=lambda: (all_rows or []),
    )


class ThesisMilestoneReviewTest(unittest.IsolatedAsyncioTestCase):
    def test_milestones_no_hindsight_and_immutable_history(self):
        anchor = date(2026, 1, 2)
        stock_series = [
            (date(2026, 1, 2), 100.0),
            (date(2026, 1, 30), 110.0),   # +28d <= due(2026-02-01) => 1M=+10%
            (date(2026, 2, 5), 150.0),    # 到期日之后价格：1M 绝不能偷看这一天
            (date(2026, 4, 1), 120.0),    # <= due(2026-04-02) => 3M=+20%
            (date(2026, 4, 10), 180.0),   # 3M 到期日之后：禁止偷看
            (date(2026, 6, 30), 125.0),   # <= due(2026-07-01) => 6M=+25%
        ]
        bench_series = [
            (date(2026, 1, 2), 3000.0),
            (date(2026, 1, 30), 3150.0),  # +5%
            (date(2026, 2, 5), 3600.0),
            (date(2026, 4, 1), 3060.0),   # +2%
            (date(2026, 6, 30), 3300.0),  # +10%
        ]

        # 1) 第 20 天：未满 1M，不写入任何节点
        r0, _, _, added0 = evaluate_thesis_milestones(
            anchor_date=anchor,
            entry_price=100.0,
            bench_entry_close=3000.0,
            stock_series=stock_series,
            bench_series=bench_series,
            as_of=date(2026, 1, 22),
        )
        self.assertEqual(added0, [])
        self.assertEqual(r0, {})

        # 2) 第 35 天：只追加 1M，且用 2026-01-30(110.0) 而非 2026-02-05(150.0)
        r1, _, _, added1 = evaluate_thesis_milestones(
            anchor_date=anchor,
            entry_price=100.0,
            bench_entry_close=3000.0,
            stock_series=stock_series,
            bench_series=bench_series,
            existing_reviews=r0,
            as_of=date(2026, 2, 6),
        )
        self.assertEqual(added1, ["1M"])
        self.assertEqual(r1["1M"]["eval_date"], "2026-01-30")
        self.assertAlmostEqual(r1["1M"]["stock_ret_pct"], 10.0)
        self.assertAlmostEqual(r1["1M"]["bench_ret_pct"], 5.0)
        self.assertAlmostEqual(r1["1M"]["excess_ret_pct"], 5.0)
        self.assertTrue(r1["1M"]["immutable"])
        self.assertTrue(r1["1M"]["is_historical_note"])

        # 3) 即使后续篡改历史行情再重跑 6M，已写好的 1M 绝不被改写
        tampered_stock = [(date(2026, 1, 30), 999.0) if d == date(2026, 1, 30) else (d, p) for d, p in stock_series]
        r2, _, _, added2 = evaluate_thesis_milestones(
            anchor_date=anchor,
            entry_price=100.0,
            bench_entry_close=3000.0,
            stock_series=tampered_stock,
            bench_series=bench_series,
            existing_reviews=r1,
            as_of=date(2026, 7, 5),
        )
        self.assertEqual(added2, ["3M", "6M"])
        self.assertAlmostEqual(r2["1M"]["stock_ret_pct"], 10.0)  # 保持不可改写
        self.assertAlmostEqual(r2["3M"]["excess_ret_pct"], 18.0)  # +20% - (+2%)
        self.assertAlmostEqual(r2["6M"]["excess_ret_pct"], 15.0)  # +25% - (+10%)

    async def test_reconcile_service_updates_plan_and_report(self):
        anchor = date(2026, 1, 2)
        plan = SimpleNamespace(
            id=1,
            ts_code="600519.SH",
            plan_date=anchor,
            entry_price=Decimal("100.0"),
            benchmark_code=None,
            benchmark_entry_close=None,
            horizon_reviews=None,
        )
        report = SimpleNamespace(
            task_id="task-1",
            ts_code="600519.SH",
            status="success",
            created_at=SimpleNamespace(date=lambda: anchor),
            finished_at=SimpleNamespace(date=lambda: anchor),
            result={"recommendation": "持有", "anchor_entry_close": 100.0},
        )
        db = MagicMock()
        db.dirty = set()
        db.execute = AsyncMock(side_effect=[
            _exec_res(scalars=[plan]),
            _exec_res(scalars=[report]),
            _exec_res(all_rows=[(date(2026, 1, 2), Decimal("100.0")), (date(2026, 2, 1), Decimal("112.0"))]),
            _exec_res(all_rows=[(date(2026, 1, 2), Decimal("3000.0")), (date(2026, 2, 1), Decimal("3060.0"))]),
        ])
        db.commit = AsyncMock()

        summary = await reconcile_trade_plan_and_report_theses(db, as_of=date(2026, 2, 2))
        self.assertEqual(summary["plans_updated"], 1)
        self.assertEqual(summary["reports_updated"], 1)
        self.assertEqual(summary["milestones_added"], 2)
        self.assertAlmostEqual(plan.horizon_reviews["1M"]["excess_ret_pct"], 10.0)
        self.assertAlmostEqual(report.result["thesis_reviews"]["1M"]["excess_ret_pct"], 10.0)


class StrategyDecayStateMachineTest(unittest.TestCase):
    def test_hysteresis_transitions_and_disabled_latch(self):
        # 负收益日序列（rolling_sharpe < 0）与正收益序列（rolling_sharpe > 1）
        weak_rets = [-0.015 if i % 2 == 0 else 0.005 for i in range(40)]
        strong_rets = [0.008 if i % 2 == 0 else -0.002 for i in range(40)]

        # 1) active -> 第1次弱保持 active（迟滞防抖动），第2次进入 monitoring
        s1 = evaluate_strategy_decay(current_state="active", decay_streak=0, daily_returns=weak_rets, baseline_sharpe=1.5)
        self.assertEqual(s1["next_state"], "active")
        self.assertEqual(s1["decay_streak"], 1)

        s2 = evaluate_strategy_decay(current_state=s1["next_state"], decay_streak=s1["decay_streak"], daily_returns=weak_rets, baseline_sharpe=1.5)
        self.assertEqual(s2["next_state"], "monitoring")
        self.assertTrue(s2["changed"])

        # 2) monitoring 需要连续 >=4 次才掉入 decayed
        s3 = evaluate_strategy_decay(current_state="monitoring", decay_streak=2, daily_returns=weak_rets, baseline_sharpe=1.5)
        self.assertEqual(s3["next_state"], "monitoring")
        s4 = evaluate_strategy_decay(current_state="monitoring", decay_streak=3, daily_returns=weak_rets, baseline_sharpe=1.5)
        self.assertEqual(s4["next_state"], "decayed")

        # 3) decayed 连续 6 次进入 disabled 并锁定
        s6 = evaluate_strategy_decay(current_state="decayed", decay_streak=5, daily_returns=weak_rets, baseline_sharpe=1.5)
        self.assertEqual(s6["next_state"], "disabled")

        locked = evaluate_strategy_decay(current_state="disabled", decay_streak=6, daily_returns=strong_rets, baseline_sharpe=1.5)
        self.assertEqual(locked["next_state"], "disabled")
        self.assertFalse(locked["changed"])

        # 4) 恢复迟滞：monitoring 需连续 2 次健康恢复才回到 active
        r1 = evaluate_strategy_decay(current_state="monitoring", recovery_streak=0, daily_returns=strong_rets, baseline_sharpe=1.5)
        self.assertEqual(r1["next_state"], "monitoring")
        r2 = evaluate_strategy_decay(current_state="monitoring", recovery_streak=1, daily_returns=strong_rets, baseline_sharpe=1.5)
        self.assertEqual(r2["next_state"], "active")

    def test_wave_c2_endpoints(self):
        async def _dummy_db():
            db = MagicMock()
            strat = SimpleNamespace(
                id=9,
                name="动量策略",
                strategy_type="custom",
                description="test",
                params=None,
                status="disabled",
                health_state="disabled",
                decay_streak=6,
                recovery_streak=0,
                decay_metrics=None,
                created_at="2026-12-27T10:00:00",
            )
            db.execute = AsyncMock(return_value=_exec_res(scalar=strat))
            db.commit = AsyncMock()
            db.refresh = AsyncMock()
            yield db

        app.dependency_overrides[get_db] = _dummy_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_active=True, is_superuser=True
        )
        client = TestClient(app, raise_server_exceptions=False)
        try:
            with patch(
                "app.services.thesis_review.reconcile_trade_plan_and_report_theses",
                new=AsyncMock(return_value={"plans_checked": 2, "milestones_added": 1}),
            ):
                r1 = client.post("/api/v1/backtest/trade-plans/reconcile-theses")
                self.assertEqual(r1.json()["code"], 200)
                self.assertEqual(r1.json()["data"]["milestones_added"], 1)

            with patch(
                "app.services.strategy_decay.evaluate_and_update_strategy_decay",
                new=AsyncMock(return_value={"strategy_id": 9, "next_state": "monitoring", "health_label": "衰减观察"}),
            ):
                r2 = client.post("/api/v1/backtest/strategies/9/evaluate-decay")
                self.assertEqual(r2.json()["code"], 200)
                self.assertEqual(r2.json()["data"]["next_state"], "monitoring")

            r3 = client.post("/api/v1/backtest/strategies/9/reset-health")
            self.assertEqual(r3.json()["code"], 200)
            self.assertEqual(r3.json()["data"]["health_state"], "active")
            self.assertEqual(r3.json()["data"]["status"], "active")
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
