"""Wave B3 单元测试：deep 阶段隔离交叉质证节点 + 工具权限契约/写入清只读缓存/8轮熔断器。"""
import json
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.mcp_server import MCP_TOOL_REGISTRY, handle_mcp_message
from app.services.stock_analysis import agents as sa_agents
from app.services.stock_analysis.evidence import Evidence, EvidencePack
from app.services.stock_analysis.graph import build_analysis_graph
from app.services.stock_analysis.render import render_cross_exam, render_report_html
from app.services.stock_analysis.validation import validate_cross_exam
from app.services.tool_contract import (
    AgentLoopBreaker,
    ReadonlyToolCache,
    StaleLoopCircuitError,
    ToolContract,
    ToolContractRegistry,
    get_readonly_tool_cache,
    invalidate_readonly_tool_cache,
)


def _sample_pack() -> EvidencePack:
    return EvidencePack(
        latest_trade_date=date(2026, 12, 25),
        anchors={"last_close": 100.0, "ma20": 96.0, "ma60": 90.0},
        items=[
            Evidence(
                "m-price",
                "metric",
                "近期价格",
                "Tushare",
                "2026-12-25",
                "收盘价 100.00，站在 MA20 之上；近 20 日涨跌幅 +8.5%。",
            ),
            Evidence(
                "f-fina",
                "financial",
                "财务指标",
                "Tushare",
                "2026-09-30",
                "营收同比 +12.0%，归母净利润同比 -4.5%，经营现金流覆盖率 0.72。",
            ),
            Evidence(
                "e-notice",
                "event",
                "公告风险",
                "巨潮/东财",
                "2026-12-20",
                "股东拟减持不超过总股本 2.0%，目前处于问询函回复期。",
            ),
        ],
    )


class DeepCrossExaminationTest(unittest.TestCase):
    def test_validate_cross_exam_dedup_and_requires_falsification(self):
        pack = _sample_pack()
        bad = {
            "summary": "测试缺证伪条件",
            "major_divergences": [
                {"topic": "增收不增利", "bull_case": "营收 +12%", "bear_case": "净利 -4.5%", "source_ids": ["f-fina", "fake-id"]},
                {"topic": "增收不增利", "bull_case": "重复主题应去重", "bear_case": "重复", "source_ids": ["f-fina"]},
            ],
            "key_challenges": [
                {
                    "claim": "利润增速转负且现金流覆盖偏弱，不宜单凭营收增长线性乐观",
                    "target_dimension": "fundamentals",
                    "kind": "fact",
                    "source_ids": ["f-fina"],
                    "quote": "归母净利润同比 -4.5%",
                    "weight": "high",
                }
            ],
            "falsification_conditions": [],
            "blind_spots": ["缺少四季度订单跟踪"],
        }
        clean_bad, rep_bad = validate_cross_exam(bad, pack.by_id)
        self.assertFalse(rep_bad.ok)
        self.assertEqual(len(clean_bad["major_divergences"]), 1)
        self.assertEqual(clean_bad["major_divergences"][0]["source_ids"], ["f-fina"])

        good = {**bad, "falsification_conditions": ["若跌破 MA20 且成交量持续萎缩则看多逻辑证伪"]}
        clean_good, rep_good = validate_cross_exam(good, pack.by_id)
        self.assertTrue(rep_good.ok)
        self.assertFalse(clean_good["external_tools_allowed"])
        md = render_cross_exam(clean_good)
        self.assertIn("交叉质证（反方挑战·禁用外部工具）", md)
        self.assertIn("跌破 MA20", md)

    def test_graph_runs_cross_exam_only_in_deep_mode(self):
        pack = _sample_pack()
        analyst_json = lambda dim: json.dumps({
            "stance": "bullish" if dim == "market" else "neutral",
            "summary": f"{dim} 结论",
            "points": [{
                "claim": "收盘价 100.00，站在 MA20 之上",
                "kind": "fact",
                "source_ids": ["m-price"],
                "quote": "收盘价 100.00",
                "weight": "high",
            }],
            "risks": ["存在股东减持压力"],
            "gaps": [],
        }, ensure_ascii=False)

        cross_json = json.dumps({
            "summary": "技术面偏强但基本面增收不增利且存在减持扰动",
            "major_divergences": [
                {"topic": "量价 vs 减持", "bull_case": "站上 MA20", "bear_case": "股东拟减持 2.0%", "source_ids": ["m-price", "e-notice"]}
            ],
            "key_challenges": [
                {
                    "claim": "股东拟减持不超过总股本 2.0%，限制短期估值抬升",
                    "target_dimension": "news",
                    "kind": "fact",
                    "source_ids": ["e-notice"],
                    "quote": "股东拟减持不超过总股本 2.0%",
                    "weight": "high",
                }
            ],
            "falsification_conditions": ["放量跌破 MA20=96.00 且未收回即证伪多头结构"],
            "blind_spots": ["缺少问询函完整答复"],
        }, ensure_ascii=False)

        director_json = json.dumps({
            "decision": {
                "status": "conditional",
                "rating": "持有",
                "stance": "neutral",
                "horizon": "短期 1 个月",
                "thesis": "短线趋势尚可但减持与利润承压，宜等回踩确认后决策。",
            },
            "factors": [{
                "claim": "收盘价 100.00 处于 MA20 上方，但净利同比 -4.5%",
                "kind": "fact",
                "source_ids": ["m-price", "f-fina"],
                "quote": "收盘价 100.00",
                "direction": "uncertain",
                "weight": "high",
            }],
            "conflicts": ["技术走强与股东减持压制形成短线拉锯"],
            "conditions": [
                {"type": "trigger", "text": "回踩 96 附近缩量企稳后再行加仓"},
                {"type": "invalidation", "text": "跌破 90.00 且连续两日收不回"},
            ],
            "scenarios": [
                {"name": "震荡整固", "probability": "high", "description": "消化减持消息", "basis": ["m-price", "e-notice"]},
                {"name": "破位回落", "probability": "medium", "description": "受利润负增长拖累回踩 MA60", "basis": ["f-fina"]},
            ],
            "price_plan": {
                "entry": {"anchor": "ma20", "offset_pct": 0},
                "target": {"anchor": "last_close", "offset_pct": 8},
                "stop": {"anchor": "ma60", "offset_pct": 0},
                "position": "轻仓",
            },
            "risks": ["问询函落地不及预期"],
            "gaps": [],
        }, ensure_ascii=False)

        calls_seen: list[str] = []

        def _fake_call_llm(sys_p, user_p, model, max_tokens=4096, api_key="", base_url="", temperature=None, *, external_tools_allowed=False):
            self.assertFalse(external_tools_allowed)
            if "交叉质证" in sys_p:
                calls_seen.append("cross_exam")
                return cross_json
            if "研究总监" in sys_p:
                calls_seen.append("research_manager")
                return director_json
            if "技术面分析师" in sys_p:
                calls_seen.append("market")
                return analyst_json("market")
            if "基本面分析师" in sys_p:
                calls_seen.append("fundamentals")
                return analyst_json("fundamentals")
            calls_seen.append("news")
            return analyst_json("news")

        graph = build_analysis_graph()
        base_state = {
            "task_id": "t-b3-1",
            "ts_code": "600519.SH",
            "stock_name": "贵州茅台",
            "analyst_types": ["market", "fundamentals", "news"],
            "llm_api_key": "k",
            "llm_base_url": "https://example.com/v1",
            "llm_model": "test-model",
            "llm_deep_api_key": "k",
            "llm_deep_base_url": "https://example.com/v1",
            "llm_deep_model": "test-deep",
            "evidence": pack,
            "errors": [],
            "llm_calls": {},
        }

        with (
            patch.object(sa_agents, "_call_llm", side_effect=_fake_call_llm),
            patch.object(sa_agents, "update_progress"),
            patch.object(sa_agents, "mark_analyst_done"),
        ):
            # 1) standard 模式：应跳过交叉质证
            res_std = graph.invoke({**base_state, "analysis_depth": "standard"})
            self.assertTrue(res_std["cross_exam_doc"]["skipped"])
            self.assertNotIn("cross_exam", calls_seen)

            # 2) deep 模式：应执行交叉质证并汇总到 final_report & HTML
            calls_seen.clear()
            res_deep = graph.invoke({**base_state, "analysis_depth": "deep"})
            self.assertIn("cross_exam", calls_seen)
            self.assertFalse(res_deep["cross_exam_doc"]["skipped"])
            self.assertIn("交叉质证与证伪条件", res_deep["final_report"])
            self.assertIn("放量跌破 MA20=96.00", res_deep["cross_exam_report"])

            html_doc = render_report_html({
                "stock_name": "贵州茅台",
                "ts_code": "600519.SH",
                "analysis_depth": "deep",
                "result": {"recommendation": res_deep["recommendation"], "final_report": res_deep["final_report"]},
                "agent_reports": {
                    "market": res_deep["market_report"],
                    "fundamentals": res_deep["fundamentals_report"],
                    "news": res_deep["news_report"],
                    "cross_exam": res_deep["cross_exam_report"],
                },
            })
            self.assertIn("交叉质证分析", html_doc)


class ToolContractAndLoopBreakerTest(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_index_ondemand_schema_and_write_invalidation(self):
        reg = ToolContractRegistry()
        reg.register_many([
            ToolContract(
                name="read_signal",
                summary="读取自定义信号",
                description="读取信号列表",
                input_schema={"type": "object", "properties": {"id": {"type": "integer"}}},
                is_readonly=True,
                deterministic=True,
            ),
            ToolContract(
                name="write_signal",
                summary="写入自定义信号",
                description="创建信号并写库",
                input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
                is_readonly=False,
            ),
        ])
        self.assertTrue(reg.get("write_signal").invalidates_readonly_cache)
        idx = reg.format_prompt_index()
        self.assertIn("read_signal [readonly]: 读取自定义信号", idx)
        self.assertNotIn("inputSchema", idx)
        loaded = reg.load_schema("read_signal")
        self.assertTrue(loaded["annotations"]["readOnlyHint"])
        self.assertIn("properties", loaded["inputSchema"])

        cache = ReadonlyToolCache()
        read_count = 0

        async def _reader(a):
            nonlocal read_count
            read_count += 1
            return {"items": [1, 2], "q": a.get("id")}

        async def _writer(a):
            return {"saved": a.get("name")}

        v1 = await reg.execute("read_signal", {"id": 1}, _reader, cache=cache)
        v2 = await reg.execute("read_signal", {"id": 1}, _reader, cache=cache)
        self.assertEqual(v1, v2)
        self.assertEqual(read_count, 1)
        self.assertEqual(cache.hits, 1)

        # 写入操作强制清只读缓存
        prev_epoch = cache.epoch
        await reg.execute("write_signal", {"name": "gap_hold"}, _writer, cache=cache)
        self.assertEqual(cache.epoch, prev_epoch + 1)
        self.assertEqual(len(cache), 0)

        await reg.execute("read_signal", {"id": 1}, _reader, cache=cache)
        self.assertEqual(read_count, 2)

    def test_loop_breaker_trips_at_8_consecutive_stale_observations(self):
        breaker = AgentLoopBreaker(max_stale_rounds=8)
        self.assertTrue(breaker.record_observation("search", {"a": 1}))
        # 新观察应清零连续重复计数
        for _ in range(5):
            self.assertFalse(breaker.record_observation("search", {"a": 1}))
        self.assertEqual(breaker.consecutive_no_new_obs, 5)
        self.assertTrue(breaker.record_observation("search", {"a": 2}))
        self.assertEqual(breaker.consecutive_no_new_obs, 0)

        for _ in range(7):
            breaker.record_observation("search", {"a": 2})
        with self.assertRaises(StaleLoopCircuitError):
            breaker.record_observation("search", {"a": 2})
        self.assertTrue(breaker.tripped)

    async def test_mcp_server_uses_contract_cache_and_invalidation(self):
        invalidate_readonly_tool_cache()
        list_resp = await handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = list_resp["result"]["tools"]
        self.assertTrue(all(t["annotations"]["readOnlyHint"] is True for t in tools))
        self.assertEqual(len(MCP_TOOL_REGISTRY.format_prompt_index().splitlines()), len(tools))

        ro_cache = get_readonly_tool_cache()
        before_epoch = ro_cache.epoch
        invalidate_readonly_tool_cache()
        self.assertEqual(ro_cache.epoch, before_epoch + 1)


if __name__ == "__main__":
    unittest.main()
