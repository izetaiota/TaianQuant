"""统一自定义信号、AI 策略有界迭代与对抗审查、只读 MCP 服务端单元测试"""
import json
import unittest
from contextlib import asynccontextmanager
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd

from app.main import app
from app.mcp_server import READONLY_TOOL_NAMES, TOOLS, handle_mcp_message
from app.services.ai_strategy_service import (
    iterate_strategy_with_llm,
    rule_based_critique,
    validate_strategy_draft,
)
from app.services.backtest_service import BacktestEngine
from app.services.custom_signal_service import (
    compile_screener_signal_sql,
    evaluate_backtest_custom_signals,
    evaluate_signal_series,
    validate_conditions,
)
from app.services.monitor_engine import grade, rule_hit


def _make_bars(n: int = 90) -> pd.DataFrame:
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
    close = np.linspace(10.0, 18.0, n) + np.sin(np.arange(n) * 0.35) * 0.8
    high = close + 0.4
    low = close - 0.4
    open_ = close - 0.1
    vol = np.full(n, 10000.0)
    vol[-1] = 26000.0
    return pd.DataFrame({
        "date": dates,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "pct_chg": np.gradient(close) / close * 100.0,
        "vol": vol,
        "amount": vol * close * 0.1,
    }).set_index("date")


class CustomSignalEngineTest(unittest.TestCase):
    def test_validate_conditions_rejects_unknown_field_or_op(self):
        with self.assertRaises(ValueError):
            validate_conditions([{"field": "__import__('os')", "op": "gt", "value": 1}])
        with self.assertRaises(ValueError):
            validate_conditions([{"field": "close", "op": "eval", "value": 1}])
        with self.assertRaises(ValueError):
            validate_conditions([])

    def test_evaluate_signal_series_and_backtest_custom(self):
        df = _make_bars(90)
        conds = validate_conditions([
            {"field": "close", "op": "gt", "right_field": "ma20"},
            {"field": "vol_ratio_5", "op": "gte", "value": 1.2},
        ])
        series = evaluate_signal_series(df, conds, logic="AND")
        self.assertEqual(len(series), len(df))
        self.assertTrue(bool(series.iloc[-1]))

        bt_sig = evaluate_backtest_custom_signals(df, {
            "logic": "AND",
            "conditions": conds,
            "sell_conditions": [{"field": "close", "op": "lt", "right_field": "ma20"}],
        })
        self.assertTrue((bt_sig == 1).any())
        self.assertIn(int(bt_sig.iloc[-1]), (-1, 0, 1))

        engine = BacktestEngine()
        sig = engine._get_signals(df, "custom", {"conditions": conds})
        self.assertEqual(len(sig), len(df))

    def test_upward_gap_hold_and_bull_divergence_causal(self):
        from app.services.backtest_stats import check_truncation_no_lookahead
        from app.services.custom_signal_service import enrich_bars_dataframe

        n = 110
        dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(n)]
        # 先走一波下跌形成第一个低点(idx 45)，反弹后(idx 55)再探更低低点(idx 70)并企稳制造底背离，随后 idx 85 向上跳空缺口
        close = np.full(n, 20.0)
        close[:35] = np.linspace(22.0, 20.0, 35)
        close[35:46] = np.linspace(20.0, 14.0, 11)   # 第一波急跌
        close[46:56] = np.linspace(14.3, 17.5, 10)   # 反弹
        close[56:71] = np.linspace(17.2, 13.2, 15)   # 缓跌创新低但动能衰减 -> 底背离
        close[71:85] = np.linspace(13.8, 16.0, 14)   # 企稳回升
        close[85:95] = np.linspace(18.0, 18.8, 10)   # idx 85 跳空高开
        close[95:99] = np.array([17.3, 16.9, 17.4, 17.8])  # 回踩缺口不破 (prev_high@84 ~ 16.3)
        close[99:] = np.linspace(15.5, 15.0, n - 99)       # 跌破缺口下沿触发离场

        high = close + 0.3
        low = close - 0.3
        open_ = close - 0.05
        vol = np.full(n, 10000.0)
        df = pd.DataFrame({
            "date": dates,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "vol": vol,
            "amount": vol * close * 0.1,
        }).set_index("date")

        enriched = enrich_bars_dataframe(df)
        self.assertTrue((enriched["macd_bull_div"].iloc[70:78] > 0.5).any())
        self.assertTrue((enriched["rsi_bull_div"].iloc[70:78] > 0.5).any())
        self.assertAlmostEqual(float(enriched["up_gap_lower"].iloc[96]), float(high[84]), places=4)
        self.assertEqual(float(enriched["up_gap_hold"].iloc[96]), 1.0)
        self.assertTrue(pd.isna(enriched["up_gap_lower"].iloc[102]))

        gap_params = {
            "logic": "AND",
            "conditions": [{"field": "up_gap_hold", "op": "eq", "value": 1}],
            "sell_conditions": [{"field": "close", "op": "lt", "right_field": "up_gap_lower"}],
        }
        gap_sig = evaluate_backtest_custom_signals(df, gap_params)
        self.assertEqual(int(gap_sig.iloc[96]), 1)
        self.assertEqual(int(gap_sig.iloc[99]), -1)

        div_params = {
            "logic": "OR",
            "conditions": [
                {"field": "macd_bull_div", "op": "eq", "value": 1},
                {"field": "rsi_bull_div", "op": "eq", "value": 1},
            ],
            "sell_conditions": [{"field": "rsi14", "op": "gte", "value": 70}],
        }
        self.assertTrue(
            check_truncation_no_lookahead(df, lambda sub: evaluate_backtest_custom_signals(sub, gap_params))["passed"]
        )
        self.assertTrue(
            check_truncation_no_lookahead(df, lambda sub: evaluate_backtest_custom_signals(sub, div_params))["passed"]
        )

    def test_compile_screener_signal_sql_binds_parameters(self):
        clause, params, needs_ind = compile_screener_signal_sql([
            {"field": "pe_ttm", "op": "lte", "value": 25},
            {"field": "close", "op": "gt", "right_field": "ma20"},
        ], param_prefix="t")
        self.assertTrue(needs_ind)
        self.assertIn("b.pe_ttm <= :t_0", clause)
        self.assertIn("d.close > ind.ma20", clause)
        self.assertEqual(params, {"t_0": 25.0})

    def test_monitor_grade_accepts_custom_signal_meta(self):
        meta = {"custom_break": {"name": "放量突破", "direction": 1, "weight": 2.0}}
        verdict, net = grade({"custom_break": "触发"}, pct_chg=3.2, extra_meta=meta)
        self.assertEqual(verdict, "机会")
        self.assertEqual(net, 2.0)
        hit = rule_hit("custom_break", None, {}, {"custom_break": "触发"}, extra_meta=meta)
        self.assertEqual(hit["title"], "放量突破")


class AiStrategyIterationAndCritiqueTest(unittest.IsolatedAsyncioTestCase):
    def test_validate_strategy_draft_blocks_code_injection(self):
        with self.assertRaises(ValueError):
            validate_strategy_draft({
                "name": "__import__('os').system('rm -rf')",
                "strategy_type": "ma_cross",
                "params": {"fast": 5, "slow": 20},
            })
        with self.assertRaises(ValueError):
            validate_strategy_draft({
                "name": "bad_ma",
                "strategy_type": "ma_cross",
                "params": {"fast": 30, "slow": 10},
            })

    def test_rule_based_critique_flags_low_samples_and_t_stat(self):
        crit = rule_based_critique(
            strategy_name="测试草稿",
            strategy_type="ma_cross",
            params={"fast": 5, "slow": 20},
            metrics={"trade_count": 3, "t_stat": 0.9, "sharpe_ratio": 0.4, "max_drawdown": 12.0},
            quality_report={"oos_sharpe": -0.2, "random_sharpe": 0.5},
        )
        self.assertEqual(crit["verdict"], "REJECT")
        self.assertGreaterEqual(len(crit["issues"]), 3)

    async def test_iterate_strategy_bounded_rounds_offline_fallback(self):
        df = _make_bars(160)
        db = MagicMock()
        mock_cfg = MagicMock(available=False)
        with (
            patch("app.services.ai_strategy_service.load_llm_config", new=AsyncMock(return_value=mock_cfg)),
            patch.object(BacktestEngine, "_load_price", new=AsyncMock(return_value=df)),
        ):
            res = await iterate_strategy_with_llm(
                db,
                goal="放量突破20日均线顺势策略",
                ts_code="600519.SH",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 6, 10),
                max_rounds=6,  # 应被强制封顶为 4 轮
            )
            self.assertEqual(len(res["rounds"]), 4)
            self.assertIn("critique", res)
            self.assertIn(res["critique"]["verdict"], ("PASS", "REVISE", "REJECT"))


class ReadonlyMcpServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_initialize_list_and_readonly_tools(self):
        init_resp = await handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "taianquant-readonly-mcp")

        list_resp = await handle_mcp_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(list_resp["result"]["tools"]), len(TOOLS))
        self.assertIn("get_market_emotion_latest", READONLY_TOOL_NAMES)

        @asynccontextmanager
        async def _fake_session():
            yield MagicMock()

        with patch("app.mcp_server.execute_readonly_tool", new=AsyncMock(return_value={"score": 66.5})):
            call_resp = await handle_mcp_message(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_market_emotion_latest", "arguments": {}}},
                session_factory=_fake_session,
            )
            self.assertFalse(call_resp["result"]["isError"])
            self.assertEqual(json.loads(call_resp["result"]["content"][0]["text"])["score"], 66.5)

        err_resp = await handle_mcp_message(
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "place_order", "arguments": {}}},
            session_factory=_fake_session,
        )
        self.assertTrue(err_resp["result"]["isError"])

    def test_custom_signal_and_ai_routes_registered(self):
        paths = {r.path for r in app.routes}
        self.assertIn("/api/v1/custom-signals", paths)
        self.assertIn("/api/v1/custom-signals/meta", paths)
        self.assertIn("/api/v1/backtest/ai-iterate", paths)
        self.assertIn("/api/v1/backtest/ai-critique/{task_id}", paths)


if __name__ == "__main__":
    unittest.main()
