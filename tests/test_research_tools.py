"""投研分析工具单元测试与路由集成测试。"""
import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.services.stock_analysis import research_tools as rt


def _exec_res(*, scalar=None, scalars=None, all_rows=None):
    return SimpleNamespace(
        scalar_one_or_none=lambda: scalar,
        scalar=lambda: scalar,
        scalars=lambda: SimpleNamespace(all=lambda: (scalars or [])),
        all=lambda: (all_rows or []),
    )


class PureResearchHelpersTest(unittest.TestCase):
    def test_normalize_and_classify_board(self):
        self.assertEqual(rt.normalize_ts_code("600519"), "600519.SH")
        self.assertEqual(rt.normalize_ts_code("000001"), "000001.SZ")
        self.assertEqual(rt.normalize_ts_code("300750"), "300750.SZ")
        self.assertEqual(rt.normalize_ts_code("830799"), "830799.BJ")
        self.assertEqual(rt.normalize_ts_code("688981.sh"), "688981.SH")

        self.assertEqual(rt.classify_board("300750.SZ", "宁德时代")["limit_pct"], 20.0)
        self.assertEqual(rt.classify_board("688981.SH", "中芯国际")["limit_pct"], 20.0)
        self.assertEqual(rt.classify_board("830799.BJ", "艾融软件")["limit_pct"], 30.0)
        self.assertEqual(rt.classify_board("600519.SH", "贵州茅台")["limit_pct"], 10.0)
        st_info = rt.classify_board("000001.SZ", "*ST平安")
        self.assertEqual(st_info["limit_pct"], 10.0)
        self.assertTrue(st_info["is_st"])

    def test_diagnose_financial_health_rules(self):
        notes = rt._diagnose_financial_health({
            "roe_waa": 22.5,
            "grossprofit_margin": 55.0,
            "or_yoy": 18.0,
            "netprofit_yoy": 24.0,
            "cash_to_profit": 1.15,
            "debt_to_assets": 32.0,
            "current_ratio": 2.1,
        })
        titles = {n["title"] for n in notes}
        self.assertIn("盈利回报优秀", titles)
        self.assertIn("净利润含金量充足", titles)
        self.assertIn("资产负债结构稳健", titles)


class ResearchToolsServiceTest(unittest.IsolatedAsyncioTestCase):
    async def test_data_quality_blocks_when_price_and_financial_missing(self):
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[
            _exec_res(scalar=None),      # stock_basic
            _exec_res(scalars=[]),       # stock_daily
            _exec_res(scalar=None),      # stock_indicator
            _exec_res(scalar=None),      # stock_daily_basic
            _exec_res(scalar=None),      # income
            _exec_res(scalar=None),      # balance
            _exec_res(scalar=None),      # fina_indicator
            _exec_res(scalar=None),      # cashflow
        ])
        with patch("app.services.stock_analysis.research_tools.TushareService.latest_trading_day", new=AsyncMock(return_value=date(2026, 12, 18))):
            res = await rt.check_stock_data_quality(db, "600519")
        self.assertEqual(res["ts_code"], "600519.SH")
        self.assertEqual(res["overall_status"], "blocked")
        self.assertIn("price", res["blocking_modules"])
        self.assertIn("financial", res["blocking_modules"])

    async def test_data_quality_respects_chinext_20pct_band(self):
        today = date(2026, 12, 18)
        daily_rows = [
            SimpleNamespace(
                trade_date=today - timedelta(days=i),
                close=Decimal("200.0"),
                high=Decimal("205.0"),
                low=Decimal("195.0"),
                pct_chg=Decimal("18.5" if i == 0 else "1.2"),
            )
            for i in range(35)
        ]
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[
            _exec_res(scalar=SimpleNamespace(ts_code="300750.SZ", name="宁德时代", list_status="L", list_date="20180611")),
            _exec_res(scalars=daily_rows),
            _exec_res(scalar=today),
            _exec_res(scalar=SimpleNamespace(trade_date=today, total_mv=Decimal("90000000"))),
            _exec_res(scalar=date(2026, 9, 30)),
            _exec_res(scalar=date(2026, 9, 30)),
            _exec_res(scalar=date(2026, 9, 30)),
            _exec_res(scalar=date(2026, 9, 30)),
        ])
        with patch("app.services.stock_analysis.research_tools.TushareService.latest_trading_day", new=AsyncMock(return_value=today)):
            res = await rt.check_stock_data_quality(db, "300750.SZ")
        self.assertEqual(res["limit_pct"], 20.0)
        self.assertEqual(res["overall_status"], "ok")

    async def test_compare_stocks_computes_highlights_and_period_gap(self):
        p1 = date(2026, 9, 30)
        p2 = date(2026, 6, 30)
        td = date(2026, 12, 18)
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[
            # stock 1
            _exec_res(scalar=SimpleNamespace(name="贵州茅台", industry="白酒")),
            _exec_res(scalar=SimpleNamespace(trade_date=td, total_mv=Decimal("200000000"), circ_mv=Decimal("200000000"), pe_ttm=Decimal("22.5"), pb=Decimal("7.1"), ps_ttm=Decimal("10.5"), dv_ratio=Decimal("3.2"), turnover_rate=Decimal("0.4"), close=Decimal("1550"))),
            _exec_res(all_rows=[(td, Decimal("1550"), Decimal("1.1"))] + [(td - timedelta(days=i), Decimal("1500"), Decimal("0.2")) for i in range(1, 25)]),
            _exec_res(scalar=SimpleNamespace(end_date=p1, roe_waa=Decimal("28.5"), grossprofit_margin=Decimal("91.5"), netprofit_margin=Decimal("52.0"), or_yoy=Decimal("15.0"), netprofit_yoy=Decimal("16.0"), debt_to_assets=Decimal("18.0"))),
            _exec_res(scalar=SimpleNamespace(end_date=p1, n_income_attr_p=Decimal("60000000000"))),
            _exec_res(scalar=SimpleNamespace(end_date=p1, n_cashflow_act=Decimal("66000000000"))),
            # stock 2
            _exec_res(scalar=SimpleNamespace(name="五粮液", industry="白酒")),
            _exec_res(scalar=SimpleNamespace(trade_date=td, total_mv=Decimal("55000000"), circ_mv=Decimal("55000000"), pe_ttm=Decimal("15.2"), pb=Decimal("4.2"), ps_ttm=Decimal("6.1"), dv_ratio=Decimal("4.1"), turnover_rate=Decimal("0.7"), close=Decimal("140"))),
            _exec_res(all_rows=[(td, Decimal("140"), Decimal("-0.5"))] + [(td - timedelta(days=i), Decimal("145"), Decimal("-0.1")) for i in range(1, 25)]),
            _exec_res(scalar=SimpleNamespace(end_date=p2, roe_waa=Decimal("19.0"), grossprofit_margin=Decimal("76.0"), netprofit_margin=Decimal("36.0"), or_yoy=Decimal("9.5"), netprofit_yoy=Decimal("10.0"), debt_to_assets=Decimal("24.0"))),
            _exec_res(scalar=SimpleNamespace(end_date=p2, n_income_attr_p=Decimal("20000000000"))),
            _exec_res(scalar=None),
        ])
        res = await rt.compare_stocks(db, ["600519", "000858"])
        self.assertEqual(res["highlights"]["roe_waa"], "600519.SH")
        self.assertEqual(res["highlights"]["pe_ttm"], "000858.SZ")
        self.assertAlmostEqual(res["summary_stats"]["roe_waa"]["mean"], 23.75, places=2)
        self.assertTrue(any("报告期未完全对齐" in g for g in res["data_gaps"]))

    async def test_morning_note_gracefully_handles_missing_llm(self):
        td = date(2026, 12, 18)
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[
            _exec_res(scalar=td),  # idx_day
            _exec_res(scalars=[SimpleNamespace(ts_code="000001.SH", trade_date=td, close=Decimal("3200.5"), pct_chg=Decimal("0.85"), amount=Decimal("520000000"))]),
            _exec_res(scalar=SimpleNamespace(trade_date=td, emotion_score=Decimal("58.4"), heat=Decimal("60"), profit=Decimal("55"), structure=Decimal("61"), phase="修复", confidence="中等")),
            _exec_res(scalars=[SimpleNamespace(limit_type="U", limit_times=3), SimpleNamespace(limit_type="D", limit_times=1)]),
            _exec_res(all_rows=[("算力",), ("算力",), ("半导体",)]),
            _exec_res(scalars=[SimpleNamespace(ts_code="000001.SZ", name="示例股", pct_change=Decimal("10.0"), net_amount=Decimal("50000000"))]),
            _exec_res(scalar=SimpleNamespace(trade_date=td, north_money=Decimal("1234.5"), south_money=Decimal("800.0"))),
            _exec_res(scalar=td),  # etf_day
            _exec_res(scalar=Decimal("18.5")),  # etf net_inflow_amt sum
            _exec_res(all_rows=[(td, Decimal("980000000")), (td - timedelta(days=1), Decimal("920000000"))]),  # 20d market amount hist
        ])
        with (
            patch("app.services.stock_analysis.research_tools.TushareService.resolve_trade_date", new=AsyncMock(return_value=td)),
            patch("app.services.stock_analysis.research_tools._fetch_live_news_safe", new=AsyncMock(return_value=[{"time": "08:30", "title": "盘前快讯测试"}])),
        ):
            res = await rt.build_morning_note(db, with_ai=True, provider=None)
        self.assertIsNone(res["ai_brief"])
        self.assertIn("未指定大模型", res["ai_note"])
        self.assertIn("A股投研晨会纪要", res["markdown"])
        self.assertIn("算力(2家)", res["markdown"])
        self.assertEqual(res["funds"]["etf_est_net_yi"], 18.5)
        self.assertIn("environment_score", res)
        self.assertEqual(res["environment_score"]["max_score"], 10)
        self.assertGreaterEqual(res["environment_score"]["triggered_gate_count"], 1)  # 算力只有2家触发弱主线闸门


class ResearchToolsRouterTest(unittest.TestCase):
    def setUp(self):
        async def _dummy_db():
            yield MagicMock()

        app.dependency_overrides[get_db] = _dummy_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_active=True, is_superuser=True
        )
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_research_tool_endpoints(self):
        with (
            patch("app.services.stock_analysis.research_tools.check_stock_data_quality", new=AsyncMock(return_value={"ts_code": "600519.SH", "overall_status": "ok"})),
            patch("app.services.stock_analysis.research_tools.build_tear_sheet", new=AsyncMock(return_value={"profile": {"ts_code": "600519.SH"}})),
            patch("app.services.stock_analysis.research_tools.compare_stocks", new=AsyncMock(return_value={"ts_codes": ["600519.SH", "000858.SZ"]})),
            patch("app.services.stock_analysis.research_tools.build_morning_note", new=AsyncMock(return_value={"target_date": "2026-12-18", "markdown": "# 纪要"})),
        ):
            r1 = self.client.get("/api/v1/analysis/data-quality/600519.SH")
            self.assertEqual(r1.json()["data"]["overall_status"], "ok")

            r2 = self.client.get("/api/v1/analysis/tear-sheet/600519.SH")
            self.assertEqual(r2.json()["data"]["profile"]["ts_code"], "600519.SH")

            r3 = self.client.post("/api/v1/analysis/stock-comparison", json={"ts_codes": ["600519", "000858"]})
            self.assertEqual(r3.json()["code"], 200)

            r4 = self.client.post("/api/v1/analysis/morning-note", json={"with_ai": False})
            self.assertEqual(r4.json()["data"]["markdown"], "# 纪要")

        from app.services.datasource.cninfo_announcements import _clean_title
        self.assertEqual(_clean_title("关于<em>年报</em>的公告"), "关于年报的公告")
        with patch(
            "app.services.datasource.cninfo_announcements.fetch_cninfo_stock_notices",
            new=AsyncMock(return_value=[{"ts_code": "600519.SH", "title": "2026年年度报告", "ann_date": "2026-12-20", "category": "年报", "pdf_url": "https://static.cninfo.com.cn/a.pdf", "excerpt": None}]),
        ):
            r5 = self.client.get("/api/v1/analysis/notices/600519")
            self.assertEqual(r5.json()["code"], 200)
            self.assertEqual(r5.json()["data"]["count"], 1)

    def test_render_report_html_escapes_xss_and_renders_sections(self):
        from app.services.stock_analysis.render import render_report_html

        html_doc = render_report_html({
            "stock_name": "贵州<script>alert(1)</script>茅台",
            "ts_code": "600519.SH",
            "analysis_depth": "deep",
            "created_at": "2026-12-26 10:00:00",
            "finished_at": "2026-12-26 10:05:00",
            "result": {
                "recommendation": "建议增持",
                "final_report": "# 核心结论\n- 现金流充沛 <img src=x onerror=alert(2)>\n- **ROE** 领先同行",
            },
            "agent_reports": {
                "market": "## 趋势结构\n站上均线",
                "fundamentals": "## 财务健康\n毛利率 91%",
                "news": "## 公告摘要\n无重大利空",
            },
        })
        self.assertIn("<!DOCTYPE html>", html_doc)
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<img src=x", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertIn("综合评级：建议增持", html_doc)
        self.assertIn("<strong>ROE</strong>", html_doc)
        self.assertIn("技术面分析", html_doc)
        self.assertIn("基本面分析", html_doc)
        self.assertIn("消息面分析", html_doc)

    def test_export_analysis_html_endpoint(self):
        from datetime import datetime

        now = datetime(2026, 12, 26, 10, 0, 0)
        task_obj = SimpleNamespace(
            id=1,
            task_id="task-html-001",
            user_id=1,
            ts_code="600519.SH",
            stock_name="贵州茅台",
            market_type="A股",
            analysis_depth="standard",
            analyst_types=["market", "fundamentals", "news"],
            status="success",
            progress=100,
            current_step="done",
            provider="deepseek",
            deep_provider="deepseek",
            result={"recommendation": "中性观望", "final_report": "## 总结\n- 估值合理"},
            agent_reports={"market": "震荡", "fundamentals": "稳健", "news": "平稳"},
            error_msg=None,
            created_at=now,
            updated_at=now,
            finished_at=now,
        )

        async def _mock_db():
            db = MagicMock()
            db.execute = AsyncMock(return_value=_exec_res(scalar=task_obj))
            yield db

        app.dependency_overrides[get_db] = _mock_db
        client = TestClient(app, raise_server_exceptions=False)
        res_json = client.get("/api/v1/analysis/task/task-html-001/export-html")
        self.assertEqual(res_json.status_code, 200)
        body = res_json.json()
        self.assertEqual(body["code"], 200)
        self.assertTrue(body["data"]["filename"].endswith(".html"))
        self.assertIn("贵州茅台（600519.SH）AI 投研分析报告", body["data"]["html"])

        res_dl = client.get("/api/v1/analysis/task/task-html-001/export-html?as_download=true")
        self.assertEqual(res_dl.status_code, 200)
        self.assertIn("text/html", res_dl.headers.get("content-type", ""))
        self.assertIn("贵州茅台（600519.SH）AI 投研分析报告", res_dl.text)


if __name__ == "__main__":
    unittest.main()
