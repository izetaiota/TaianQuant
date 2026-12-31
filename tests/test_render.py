"""渲染模块的单元测试 — 输出必须兼容前端那个不转义 HTML 的简易 Markdown 渲染器"""
import re
import unittest

from app.services.stock_analysis.render import clean_text, render_analyst, render_final
from app.services.stock_analysis.validation import validate_analyst, validate_director
from tests.test_validation import analyst_doc, director_doc, make_pack, point


def context(pack, report, **extra) -> dict:
    base = {
        "evidence_level": report.evidence_level,
        "validation": report.to_dict(),
        "latest_trade_date": pack.latest_trade_date,
        "price_lag_days": pack.price_lag_days,
        "missing": list(pack.missing),
    }
    return base | extra


def rendered(doc=None) -> str:
    pack = make_pack()
    clean, report = validate_director(doc or director_doc(), pack)
    return render_final(clean, context(pack, report))


def bold_free(md: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", md)


class CleanTextTest(unittest.TestCase):
    def test_flattens_and_escapes(self):
        text = clean_text("第一行 <b>加粗</b>\n## 伪造的标题\n- 列表项 *斜体* `代码`")
        self.assertNotIn("\n", text)
        self.assertNotIn("#", text)
        self.assertIn("&lt;b&gt;加粗&lt;/b&gt;", text)
        self.assertNotIn("<b>", text)
        self.assertNotIn("*", text)
        self.assertNotIn("`", text)

    def test_strips_leading_markup_only(self):
        self.assertEqual(clean_text("- 不是列表"), "不是列表")
        self.assertEqual(clean_text("  > 引用"), "引用")
        self.assertEqual(clean_text(None), "")
        self.assertEqual(clean_text(3.5), "3.5")


class FinalReportTest(unittest.TestCase):
    def test_sections_and_no_stray_markup(self):
        md = rendered()
        for needle in ("## 综合结论", "**投资评级**：买入", "**方案状态**：有条件方案", "## 核心驱动因素", "## 观察条件",
                       "## 情景推演", "## 价格方案", "## 程序校验", "不构成投资建议"):
            self.assertIn(needle, md)
        self.assertNotIn("*", bold_free(md))          # 没有落单的星号
        self.assertNotIn("|", md)                     # 没有表格
        self.assertIn("入场参考：1513.00（最新收盘价 1513.00，偏移 +0%）", md)
        self.assertIn("止损参考：1436.8", md)

    def test_model_text_cannot_inject_structure_or_tags(self):
        doc = director_doc()
        doc["decision"]["thesis"] = "看多\n## 这是模型伪造的小节\n- 伪造的列表项 <script>alert(1)</script>"
        doc["risks"] = ["回调风险 <img src=x onerror=alert(1)>"]
        md = rendered(doc)
        self.assertNotIn("<script>", md)
        self.assertNotIn("<img", md)
        self.assertIn("&lt;script&gt;", md)
        # 模型文字里的井号被清掉：除了渲染器自己生成的行首标题，正文里不再有 #
        self.assertNotIn("#", re.sub(r"(?m)^#{2,3} ", "", md))
        self.assertIn("这是模型伪造的小节", md)            # 文字本身保留
        # 结构与未注入时完全一致：模型文字没有多出任何标题或列表项
        baseline = rendered()
        for pattern in (r"(?m)^#{2,3} ", r"(?m)^- "):
            self.assertEqual(len(re.findall(pattern, md)), len(re.findall(pattern, baseline)))
        self.assertEqual(len(re.findall(r"(?m)^- 伪造", md)), 0)

    def test_downgraded_claim_shows_reason(self):
        doc = director_doc()
        doc["factors"].append({"claim": "涨幅达到 99%。", "kind": "fact", "source_ids": ["m-price"], "direction": "positive"})
        md = rendered(doc)
        self.assertIn("〔数字未在所引证据中找到〕", md)
        self.assertIn("其中 1 条论断与证据对不上，已降级", md)

    def test_low_reward_risk_is_pointed_out(self):
        doc = director_doc()
        doc["price_plan"]["stop"] = {"anchor": "last_close", "offset_pct": -8}     # 风险远大于收益
        md = rendered(doc)
        self.assertIn("潜在风险大于潜在收益", md)

    def test_plan_states(self):
        doc = director_doc()
        doc["decision"].update(status="no_plan", rating="观望", stance="neutral")
        md = rendered(doc)
        self.assertIn("**方案状态**：暂无方案", md)
        self.assertIn("当前状态不提供价格方案。", md)

        doc = director_doc()
        doc["decision"].update(status="conditional", rating="减仓", stance="bearish")
        md = rendered(doc)
        self.assertIn("减仓与卖出评级不提供做多的入场方案。", md)

        doc = director_doc()
        doc["price_plan"]["stop"] = {"anchor": "range_high_60", "offset_pct": 0}
        md = rendered(doc)
        self.assertIn("没有通过程序校验，已撤下", md)

    def test_stale_price_and_gaps_are_shown(self):
        pack = make_pack()
        pack.price_lag_days = 3
        clean, report = validate_director(director_doc(), pack)
        md = render_final(clean, context(pack, report, missing=["行业同业估值数据", "行业同业估值数据", "题材归属"]))
        self.assertIn("落后最近交易日 3 天，结论的时效性受限", md)
        self.assertEqual(md.count("- 行业同业估值数据"), 1)       # 缺口去重
        self.assertIn("- 题材归属", md)

    def test_failed_checks_are_listed(self):
        doc = director_doc()
        doc["factors"] = []
        md = rendered(doc)
        self.assertIn("仍未通过", md)
        self.assertIn("factors：没有列出任何核心驱动因素", md)


class AnalystReportTest(unittest.TestCase):
    def test_report_layout(self):
        clean, _ = validate_analyst(analyst_doc(), make_pack().by_id, "market")
        md = render_analyst(clean)
        self.assertTrue(md.startswith("## 技术面：偏多"))
        self.assertIn("- **事实 · 重要**：收盘价 1513.00 元。（出处：m-price）", md)
        self.assertIn("### 风险", md)
        self.assertNotIn("*", bold_free(md))

    def test_downgrade_reason_and_missing_gaps_section(self):
        doc = analyst_doc(points=[
            point("当日上涨 3.5%。", quote="当日 +1.89%"),
            {"claim": "公司是行业龙头。", "kind": "fact", "weight": "high"},
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
        ])
        clean, _ = validate_analyst(doc, make_pack().by_id, "market")
        md = render_analyst(clean)
        self.assertIn("〔数字未在所引证据中找到〕（出处：m-price）", md)
        self.assertIn("〔未引用证据〕", md)
        self.assertNotIn("### 证据缺口", md)

    def test_skipped_dimension(self):
        self.assertEqual(render_analyst({"dimension": "news", "skipped": True}), "（本次分析未启用该维度）")
        self.assertEqual(render_analyst({}), "（本次分析未启用该维度）")


if __name__ == "__main__":
    unittest.main()
