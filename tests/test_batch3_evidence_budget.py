"""研究分级冻结预算与新闻/业绩证据政策单元测试"""
import unittest

from app.services.stock_analysis.config import get_depth_budget
from app.services.stock_analysis.evidence import Evidence, EvidencePack, enforce_evidence_budget
from app.services.stock_analysis.prompts import analyst_prompt


class TestEvidenceBudgetAndPolicy(unittest.TestCase):
    def test_depth_budgets_scale_and_freeze(self):
        q = get_depth_budget("quick")
        s = get_depth_budget("standard")
        d = get_depth_budget("deep")
        self.assertLess(q["max_total_chars"], s["max_total_chars"])
        self.assertLess(s["max_total_chars"], d["max_total_chars"])
        self.assertEqual(q["daily_bars"], 60)
        self.assertEqual(d["daily_bars"], 300)
        # 返回副本，外部修改不应污染配置常量
        q["max_total_chars"] = 1
        self.assertEqual(get_depth_budget("quick")["max_total_chars"], 4000)

    def test_enforce_evidence_budget_trims_excess_items(self):
        items = [
            Evidence("m-price", "metric", "行情", "tushare", "2026-12-18", "核心价格事实 " * 50),
            Evidence("f-valuation", "valuation", "估值", "tushare", "2026-12-18", "核心估值 " * 40),
            Evidence("f-fina", "financial", "财务", "tushare", "2026-12-18", "核心财务 " * 40),
            Evidence("m-flow", "flow", "资金", "tushare", "2026-12-18", "核心资金 " * 40),
            Evidence("e-report-1", "report", "研报1", "券商", "2026-12-18", "长研报文本" * 600),
            Evidence("e-x-1", "post", "舆情1", "X", "2026-12-18", "长舆情文本" * 500),
        ]
        pack = EvidencePack(items=items, depth="quick", budget=get_depth_budget("quick"))
        enforce_evidence_budget(pack)
        total_len = sum(len(i.content) for i in pack.items)
        self.assertLessEqual(total_len, 4100)
        # 前四项核心证据内容保持完整未因总额裁剪而被破坏
        self.assertNotIn("按冻结预算精简", pack.items[0].content)

    def test_news_and_earnings_policy_in_prompts(self):
        p_news = analyst_prompt("news")
        self.assertIn("多处转载同一稿件不算多源交叉验证", p_news)
        self.assertIn("不能单独作为做空或减仓理由", p_news)
        p_fund = analyst_prompt("fundamentals")
        self.assertIn("业绩预告和快报仅代表已结束报告期的经营披露", p_fund)


if __name__ == "__main__":
    unittest.main()
