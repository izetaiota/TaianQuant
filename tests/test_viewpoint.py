"""观点共识与次日验证的单元测试 — 纯函数部分，不依赖数据库"""
import unittest
from datetime import date, datetime

from app.services.viewpoint_service import (
    brief_text,
    build_consensus,
    consensus_window,
    find_mentions,
    is_market_related,
    normalize_sentiment,
    related_stock_names,
    related_terms,
    stance_of,
    summarize,
    target_date_of,
    usable_stock_names,
    verify_consensus,
)

NAMES = ["中际旭创", "宁德时代", "贵州茅台", "常山北明"]


def post(source, text, sentiment, *, related=True, engagement=0, **analysis):
    flag = {"douyin": "finance_related", "x": "is_a_share_related", "cctv": "market_related"}[source]
    return {
        "source": source, "title": "", "content": text, "author": "作者", "time": None, "url": "",
        "engagement": engagement, "analysis": {"sentiment": sentiment, "summary": "摘要", flag: related, **analysis},
    }


def posts() -> list:
    return [
        post("douyin", "今天聊一聊中际旭创和贵州茅台", "positive", engagement=500,
             keywords=["光模块", "AI算力"], finance_topics=["A股"]),
        post("douyin", "中际旭创继续看好", "positive", engagement=900, keywords=["光模块"]),
        post("x", "英伟达业绩超预期，中际旭创受益", "positive", engagement=300,
             related_stocks=["中际旭创", "查无此股"], related_sectors=["光模块"]),
        post("x", "宏观：衰退风险上升", "negative", related=False),
        post("cctv", "国务院常务会议部署储能建设，宁德时代等企业受益", "neutral", engagement=0,
             importance="high", related_industries=["新能源"], keywords=["储能"]),
        post("x", "贵州茅台大跌", "negative", engagement=50, related_stocks=["贵州茅台"]),
        post("douyin", "美食探店", "positive", related=False),
    ]


def entry(name, mentions, positive, negative, neutral) -> dict:
    return {"name": name, "mentions": mentions, "positive": positive, "negative": negative, "neutral": neutral}


class NormalizeTest(unittest.TestCase):
    def test_stock_names(self):
        self.assertEqual(usable_stock_names(["贵州茅台", "*ST宏图", " 万  科A", "AB", "XR某某股份"]), ["ST宏图", "万科A", "贵州茅台"])

    def test_mentions(self):
        self.assertEqual(find_mentions("中际旭创与宁德时代", NAMES), ["中际旭创", "宁德时代"])
        self.assertEqual(find_mentions("没有提到任何股票", NAMES), [])

    def test_sentiment(self):
        self.assertEqual(normalize_sentiment("Positive"), "positive")
        self.assertEqual(normalize_sentiment("看空"), "negative")
        self.assertEqual(normalize_sentiment("中性"), "neutral")
        self.assertEqual(normalize_sentiment("说不清"), "neutral")      # 认不出的算中性，不猜方向
        self.assertEqual(normalize_sentiment(None), "neutral")

    def test_market_related(self):
        self.assertTrue(is_market_related("douyin", {"finance_related": True}))
        self.assertFalse(is_market_related("x", {"is_a_share_related": "false"}))
        self.assertTrue(is_market_related("cctv", {}))                  # 没有这个字段时按相关处理

    def test_related_terms_and_stocks(self):
        self.assertEqual(related_terms("cctv", {"related_industries": ["新能源"], "keywords": "储能", "n": 1}), ["新能源", "储能"])
        self.assertEqual(related_terms("douyin", {"keywords": ["这"]}), [])           # 过短的不要
        self.assertEqual(related_stock_names("x", {"related_stocks": ["中际旭创", "查无此股"]}, NAMES), ["中际旭创"])
        self.assertEqual(related_stock_names("x", {"related_stocks": ["看好中际旭创"]}, NAMES), ["中际旭创"])
        self.assertEqual(related_stock_names("douyin", {"related_stocks": ["中际旭创"]}, NAMES), [])

    def test_stance(self):
        self.assertEqual(stance_of(entry("a", 1, 1, 0, 0)), "样本不足")
        self.assertEqual(stance_of(entry("a", 2, 1, 1, 0)), "分歧")
        self.assertEqual(stance_of(entry("a", 3, 3, 0, 0)), "偏多")
        self.assertEqual(stance_of(entry("a", 4, 1, 3, 0)), "偏空")
        self.assertEqual(stance_of(entry("a", 3, 0, 0, 3)), "样本不足")


class ConsensusTest(unittest.TestCase):
    def setUp(self):
        self.consensus = build_consensus(posts(), NAMES)

    def test_counts(self):
        c = self.consensus
        self.assertEqual(c["total"], 7)
        self.assertEqual(c["related"], 5)                       # 两条与市场无关的被排除
        self.assertEqual(c["sentiment"], {"positive": 3, "negative": 1, "neutral": 1})
        self.assertEqual(c["bull_share"], 60.0)
        self.assertEqual(c["by_source"]["douyin"], {"total": 3, "related": 2, "positive": 2, "negative": 0, "neutral": 0})
        self.assertEqual(c["by_source"]["cctv"]["related"], 1)

    def test_stocks_ranked_and_labeled(self):
        stocks = self.consensus["stocks"]
        self.assertEqual([s["name"] for s in stocks], ["中际旭创", "贵州茅台", "宁德时代"])
        self.assertEqual((stocks[0]["mentions"], stocks[0]["stance"]), (3, "偏多"))
        self.assertEqual((stocks[1]["mentions"], stocks[1]["stance"]), (2, "分歧"))
        self.assertEqual(stocks[2]["stance"], "样本不足")

    def test_themes(self):
        terms = [t["term"] for t in self.consensus["themes"]]
        self.assertEqual(terms[:2], ["光模块", "AI算力"])             # 光模块 3 次，其余各 1 次（顺序稳定）
        self.assertEqual(self.consensus["themes"][0]["mentions"], 3)

    def test_top_posts_by_engagement(self):
        top = self.consensus["top_posts"]
        self.assertEqual([p["engagement"] for p in top], [900, 500, 300, 50, 0])
        self.assertEqual(top[-1]["source"], "cctv")                # 新闻联播按重要性计互动
        self.assertTrue(all(p["sentiment_label"] for p in top))

    def test_summary(self):
        text = summarize(self.consensus)
        self.assertIn("共 7 条已分析内容，其中与市场相关 5 条", text)
        self.assertIn("看多 60%、看空 20%、中性 20%", text)
        self.assertIn("中际旭创（3 次，偏多）", text)
        self.assertIn("光模块", text)

    def test_empty_and_unknown_source(self):
        self.assertIn("没有与市场相关", summarize(build_consensus([], NAMES)))
        stranger = {**post("x", "x", "positive"), "source": "weibo"}      # 未知来源的内容不参与统计
        self.assertEqual(build_consensus([stranger], NAMES)["total"], 0)


class VerifyTest(unittest.TestCase):
    STOCKS = [entry("中际旭创", 3, 3, 0, 0), entry("贵州茅台", 3, 1, 2, 0), entry("宁德时代", 1, 1, 0, 0), entry("常山北明", 3, 3, 0, 0)]
    RETURNS = {"中际旭创": 3.2, "贵州茅台": -1.0, "宁德时代": 2.0, "其他股票": 0.5}
    MARKET = [1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, 1.0, -2.0, 0.5]

    def setUp(self):
        for s in self.STOCKS:
            s["stance"] = stance_of(s)
        self.result = verify_consensus(self.STOCKS, self.RETURNS, self.MARKET)

    def test_rows(self):
        rows = self.result["stocks"]
        # 提及一次的不下结论；对不上行情的剔除
        self.assertEqual([r["name"] for r in rows], ["中际旭创", "贵州茅台"])
        self.assertEqual(rows[0]["next_return"], 3.2)

    def test_rates_and_baseline(self):
        r = self.result
        self.assertEqual((r["bull_samples"], r["bull_hit_rate"]), (1, 100.0))
        self.assertEqual((r["bear_samples"], r["bear_hit_rate"]), (1, 100.0))
        self.assertEqual(r["baseline_up_ratio"], 60.0)
        self.assertEqual(r["market_median"], 0.75)

    def test_verdict_and_small_sample_note(self):
        self.assertIn("被看多的 1 只个股次日上涨的占 100%，全市场上涨占比 60%", self.result["verdict"])
        self.assertIn("被看空的 1 只个股次日下跌的占 100%", self.result["verdict"])
        self.assertIn("样本很少", self.result["note"])

    def test_no_sample(self):
        stocks = [entry("宁德时代", 1, 1, 0, 0)]
        result = verify_consensus(stocks, self.RETURNS, self.MARKET)
        self.assertIsNone(result["bull_hit_rate"])
        self.assertIn("无法验证", result["verdict"])

    def test_hit_rate_counts_failures(self):
        stocks = [dict(entry("中际旭创", 3, 3, 0, 0), stance="偏多"), dict(entry("常山北明", 3, 3, 0, 0), stance="偏多")]
        result = verify_consensus(stocks, {"中际旭创": 1.0, "常山北明": -1.0}, [1.0, 1.0])
        self.assertEqual(result["bull_hit_rate"], 50.0)


class WindowTest(unittest.TestCase):
    DAY = date(2026, 12, 4)

    def test_windows(self):
        self.assertEqual(consensus_window("pre_market", self.DAY), (datetime(2026, 12, 3, 15, 0), datetime(2026, 12, 4, 8, 30)))
        self.assertEqual(consensus_window("post_market", self.DAY), (datetime(2026, 12, 4, 8, 30), datetime(2026, 12, 4, 20, 0)))

    def test_target_day(self):
        self.assertEqual(target_date_of("pre_market", self.DAY, date(2026, 12, 7)), self.DAY)
        self.assertEqual(target_date_of("post_market", self.DAY, date(2026, 12, 7)), date(2026, 12, 7))
        self.assertIsNone(target_date_of("post_market", self.DAY, None))


class BriefTextTest(unittest.TestCase):
    def test_sections_are_flattened_in_order(self):
        sections = [
            {"title": "市场情绪（12-03）", "lines": ["总分 88.0，阶段「高潮」。", "涨停 37 家、封板率 57.8%。"]},
            {"title": "观点共识（盘前）", "lines": ["窗口内共 7 条已分析内容。"]},
        ]
        self.assertEqual(
            brief_text(sections),
            "【市场情绪（12-03）】\n总分 88.0，阶段「高潮」。\n涨停 37 家、封板率 57.8%。\n\n【观点共识（盘前）】\n窗口内共 7 条已分析内容。",
        )

    def test_empty(self):
        self.assertEqual(brief_text([]), "")


if __name__ == "__main__":
    unittest.main()
