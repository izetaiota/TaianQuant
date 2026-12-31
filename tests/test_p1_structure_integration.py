"""P1 集成测试：AI 助手结构注入、多智能体结构锚点与 7 要素校验、监控新信号与一票否决闸门。"""
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd

from app.routers.config_api import _build_stock_chat_context
from app.services import monitor_engine as me
from app.services.stock_analysis.evidence import Evidence, EvidencePack, PLAN_ANCHORS
from app.services.stock_analysis.validation import validate_director


class MonitorVetoAndStructureSignalsTest(unittest.TestCase):
    def test_apply_veto_gates_downgrades_opportunity(self):
        # 1) Space/Risk < 1.2 触发一票否决
        verdict, vetoes = me.apply_veto_gates("机会", {"box_breakout_confirmed": "触发"}, space_risk_ratio=0.75)
        self.assertEqual(verdict, "观察")
        self.assertEqual(len(vetoes), 1)
        self.assertIn("Space/Risk", vetoes[0])

        # 2) 一字涨停无换手成交机会否决
        verdict2, vetoes2 = me.apply_veto_gates("机会", {"limit_up": "1 板"}, high=11.0, low=11.0, space_risk_ratio=2.5)
        self.assertEqual(verdict2, "观察")
        self.assertIn("一字涨停", vetoes2[0])

        # 3) 大盘跌破前低时常规突破降级，但破位收复转强可豁免
        verdict3, vetoes3 = me.apply_veto_gates("机会", {"ma5_cross_up_ma20": "触发"}, space_risk_ratio=2.5, index_breakdown=True)
        self.assertEqual(verdict3, "观察")
        self.assertIn("基准指数", vetoes3[0])

        verdict4, vetoes4 = me.apply_veto_gates("机会", {"reclaim_support_strong": "触发"}, space_risk_ratio=2.5, index_breakdown=True)
        self.assertEqual(verdict4, "机会")
        self.assertEqual(vetoes4, [])

    def test_box_breakout_and_high_vol_stall_signals(self):
        # 构造 70 日箱体（18~20）后第 70 日放量光头阳线突破 20.30
        n = 71
        dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
        wave = [19.0 + (1.0 if i % 6 in (1, 2) else -1.0 if i % 6 in (4, 5) else 0.0) for i in range(n - 1)]
        close = np.array(wave + [20.85], dtype=np.float64)
        open_ = np.array(wave + [19.95], dtype=np.float64)
        high = np.maximum(open_, close) + np.array([0.15] * (n - 1) + [0.02])
        low = np.minimum(open_, close) - np.array([0.15] * (n - 1) + [0.05])
        vol = np.array([2000.0] * (n - 1) + [4500.0], dtype=np.float64)
        df = pd.DataFrame({
            "ts_code": ["600519.SH"] * n,
            "trade_date": dates,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "vol": vol,
            "amount": vol * close * 0.1,
        })
        fired = me.fired_on_last_bar(df)
        self.assertIn("box_breakout_confirmed", fired)

        # 构造高位（position_60 >= 75%）高开假阴线放量滞涨
        close2 = close.copy()
        open2 = open_.copy()
        high2 = high.copy()
        low2 = low.copy()
        close2[-1], open2[-1], high2[-1], low2[-1] = 20.35, 21.10, 21.40, 20.30
        df_stall = df.copy()
        df_stall["open"], df_stall["high"], df_stall["low"], df_stall["close"] = open2, high2, low2, close2
        fired_stall = me.fired_on_last_bar(df_stall)
        self.assertIn("high_vol_upper_stall", fired_stall)


class AgentsStructureAnchorValidationTest(unittest.TestCase):
    def test_director_plan_accepts_struct_anchors_and_seven_elements(self):
        for anchor in ("struct_r_upper", "struct_r_lower", "struct_s_upper", "struct_s_lower", "thrust_low", "last_rebound_high", "next_resistance_lower"):
            self.assertIn(anchor, PLAN_ANCHORS)

        pack = EvidencePack(
            items=[
                Evidence("m-price", "metric", "行情", "Tushare", "2026-12-24", "最新收盘 20.20 元，MA20 为 19.50 元。"),
                Evidence("m-struct", "metric", "结构", "结构引擎", "2026-12-24", "阻力窄带 19.90~20.10，推动低点 19.20，next_resistance_lower 22.80。"),
            ],
            anchors={
                "last_close": 20.20,
                "struct_r_upper": 20.10,
                "thrust_low": 19.20,
                "next_resistance_lower": 22.80,
            },
            latest_trade_date=date(2026, 12, 24),
        )
        doc = {
            "decision": {
                "status": "conditional",
                "rating": "买入",
                "stance": "bullish",
                "horizon": "波段 2-4 周",
                "thesis": "放量收盘站上因果阻力上沿 20.10，下方推动低点 19.20 提供保护。",
            },
            "factors": [
                {"claim": "最新收盘 20.20 元且高于结构阻力上沿 20.10", "kind": "fact", "source_ids": ["m-price", "m-struct"], "quote": "最新收盘 20.20", "direction": "positive", "weight": "high"},
                {"claim": "推动低点 19.20 明确，至下一阻力 22.80 存在一定空间", "kind": "fact", "source_ids": ["m-struct"], "quote": "推动低点 19.20", "direction": "positive", "weight": "high"},
                {"claim": "需防次日放量跌回区间内", "kind": "inference", "source_ids": ["m-struct"], "direction": "negative", "weight": "medium"},
            ],
            "conflicts": [],
            "conditions": [
                {"type": "trigger", "text": "次日开盘不破 20.10 且未超过追高上限时按计划介入"},
                {"type": "invalidation", "text": "收盘跌破推动低点 19.20 则认错失效离场"},
                {"type": "early_exit", "text": "若大盘先转弱或次日首半小时退回 20.10 下方则提前离场"},
                {"type": "trailing_stop", "text": "上涨站稳 21.50 并回踩过前高后上移保护线"},
            ],
            "scenarios": [
                {"name": "突破延续", "probability": "medium", "description": "回踩守住 20.10 后冲击 22.80", "basis": ["m-struct"]},
                {"name": "假突破跌回", "probability": "low", "description": "跌穿 19.20 触发止损", "basis": ["m-struct"]},
            ],
            "price_plan": {
                "entry": {"anchor": "struct_r_upper", "offset_pct": 0.5, "note": "突破上沿附近介入"},
                "max_entry": {"anchor": "struct_r_upper", "offset_pct": 2.0, "note": "超过 2% 空间不足放弃"},
                "target": {"anchor": "next_resistance_lower", "offset_pct": 0},
                "stop": {"anchor": "thrust_low", "offset_pct": 0},
                "position": "轻仓",
            },
            "risks": ["若大盘走弱可能拖累个股脉冲回落"],
            "gaps": [],
        }
        clean, report = validate_director(doc, pack)
        self.assertTrue(report.ok, msg=[i.message for i in report.issues])
        self.assertEqual([c["type"] for c in clean["conditions"]], ["trigger", "invalidation", "early_exit", "trailing_stop"])
        self.assertAlmostEqual(clean["price_plan"]["max_entry"]["price"], round(20.10 * 1.02, 2))
        self.assertGreater(clean["price_plan"]["sizing"]["suggested_shares"], 0)


class AiChatStructureContextTest(unittest.IsolatedAsyncioTestCase):
    async def test_build_stock_chat_context_includes_structure_summary(self):
        n = 50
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
        with (
            patch("app.services.stock_analysis.data_fetcher.fetch_price_data", new=AsyncMock(return_value="价格表...")),
            patch("app.services.stock_analysis.data_fetcher.fetch_fundamentals_data", new=AsyncMock(return_value="估值表...")),
            patch("app.services.structure_engine.load_qfq_daily_frame", new=AsyncMock(return_value=df)),
        ):
            txt = await _build_stock_chat_context(SimpleNamespace(), "600519")
        self.assertIn("[已关联本地股票快照 600519.SH]", txt)
        self.assertIn("因果价格结构与风控基线", txt)
        self.assertIn("前复权(QFQ)", txt)


if __name__ == "__main__":
    unittest.main()
