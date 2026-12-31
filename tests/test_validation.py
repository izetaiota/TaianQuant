"""程序校验的单元测试 — 每条规则用一个构造样例验证，不依赖数据库与模型"""
import unittest
from datetime import date

from app.services.stock_analysis.evidence import Evidence, EvidencePack, limit_percent, limit_prices
from app.services.stock_analysis.validation import (
    banned_phrases,
    parse_json,
    strip_banned,
    unsupported_numbers,
    validate_analyst,
    validate_director,
)

PRICE_TEXT = (
    "最新交易日 2026-12-04：收盘 1513.00，当日 +1.89%\n"
    "近 5 日 +2.76%、近 20 日 +4.13%、近 60 日 +16.48%\n"
    "收盘价相对 MA20（1458.68）+3.72%\n"
    "5 日均量 / 20 日均量 = 1.06\n"
    "涨停价 1664.30（距收盘 10.00%）、跌停价 1361.70\n"
)
FINA_TEXT = "2026-09-30 | 2026-10-31 | 1.96 | -0.25 | 89.58 | 24.47 | 11.90\n2026-06-30 | 2026-08-15 | 1.47 | -1.95 | 89.56\n"


def make_pack() -> EvidencePack:
    items = [
        Evidence("m-price", "metric", "行情", "日线", "2026-12-04", PRICE_TEXT),
        Evidence("f-fina", "financial", "财务指标", "fina_indicator", "2026-09-30", FINA_TEXT),
        Evidence("f-cashflow", "financial", "现金流", "cashflow", "2026-09-30", "净利润含金量 2.07"),
        Evidence("m-report-summary", "metric", "研报概况", "report_rc", "2026-11-29", "近 180 天共 128 份研报"),
        Evidence("e-report-1", "report", "研报", "某券商", "2026-11-29", "标题：Q3 利润略超预期　评级：买入"),
        Evidence("e-report-2", "report", "研报", "另一家", "2026-11-19", "标题：盈利筑底企稳　评级：买入"),
        Evidence("e-douyin-1", "post", "抖音", "某作者", "2026-12-01", "摘要：短期或有波动"),
    ]
    return EvidencePack(
        items=items,
        anchors={"last_close": 1513.00, "ma20": 1458.68, "range_high_60": 1518.51, "range_low_60": 1228.10},
        latest_trade_date=date(2026, 12, 4),
    )


def point(claim, kind="fact", sources=("m-price",), quote=None):
    entry = {"claim": claim, "kind": kind, "source_ids": list(sources), "weight": "high"}
    if quote:
        entry["quote"] = quote
    return entry


def analyst_doc(points=None, **overrides) -> dict:
    doc = {
        "stance": "bullish", "summary": "价格处于短期强势。",
        "points": points if points is not None else [
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
            {"claim": "短期或继续走强。", "kind": "inference", "source_ids": ["m-price"], "weight": "medium"},
        ],
        "risks": ["涨幅过大后可能回落。"], "gaps": [],
    }
    doc.update(overrides)
    return doc


def director_doc(**overrides) -> dict:
    doc = {
        "decision": {"status": "conditional", "rating": "买入", "stance": "bullish",
                     "horizon": "中期（1-3个月）", "thesis": "趋势向上且有业绩支撑。"},
        "factors": [
            {"claim": "收盘价 1513.00 元。", "kind": "fact", "source_ids": ["m-price"], "quote": "收盘 1513.00",
             "direction": "positive", "weight": "high"},
            {"claim": "盈利可能继续修复。", "kind": "inference", "source_ids": ["e-report-1"],
             "direction": "positive", "weight": "medium"},
        ],
        "conflicts": ["技术面偏多而估值不低。"],
        "conditions": [
            {"type": "trigger", "text": "放量突破前高。"},
            {"type": "invalidation", "text": "收盘跌破 MA20。"},
        ],
        "scenarios": [
            {"name": "乐观", "probability": "medium", "description": "延续升势。", "basis": ["m-price"]},
            {"name": "悲观", "probability": "low", "description": "冲高回落。", "basis": ["m-price"]},
        ],
        "price_plan": {
            "entry": {"anchor": "last_close", "offset_pct": 0, "note": "现价附近"},
            "target": {"anchor": "range_high_60", "offset_pct": 5},
            "stop": {"anchor": "ma20", "offset_pct": -1.5},
            "position": "轻仓",
        },
        "risks": ["市场情绪转弱。"], "gaps": ["行业同业估值数据"],
    }
    doc.update(overrides)
    return doc


def codes(report, severity=None) -> list[str]:
    return [i.code for i in report.issues if severity is None or i.severity == severity]


# ───────────────────────── 基础工具 ─────────────────────────

class ParseJsonTest(unittest.TestCase):
    def test_plain_object(self):
        self.assertEqual(parse_json('{"a": 1}'), {"a": 1})

    def test_fenced_and_surrounded(self):
        text = '好的，以下是结果：\n```json\n{"a": [1, 2],}\n```\n以上仅供参考。'
        self.assertEqual(parse_json(text), {"a": [1, 2]})

    def test_invalid(self):
        for bad in ("", "   ", "没有 json", "[1, 2]", "{not json}"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_json(bad)


class BannedPhraseTest(unittest.TestCase):
    def test_detects_promises(self):
        for text in ("该股必涨", "胜率 80%", "稳赚不赔", "预计收益率 30%", "目标价 20 元",
                     "股价有望翻倍", "市值可能翻番", "一定会涨", "十倍股"):
            with self.subTest(text=text):
                self.assertTrue(banned_phrases(text), text)

    def test_allows_normal_wording(self):
        for text in ("上涨概率较高", "可能有一定涨幅", "目标参考价由锚点换算", "成交额翻倍", "净利润同比翻番"):
            with self.subTest(text=text):
                self.assertEqual(banned_phrases(text), [], text)

    def test_strip(self):
        self.assertNotIn("必涨", strip_banned("后市必涨，建议关注。"))


class NumberCheckTest(unittest.TestCase):
    def test_number_must_come_from_evidence(self):
        # 末位舍入可以接受，编造的数字不行
        self.assertEqual(unsupported_numbers("收盘价 1513 元", PRICE_TEXT), [])
        self.assertEqual(unsupported_numbers("当日上涨 1.9%", PRICE_TEXT), [])
        self.assertEqual(unsupported_numbers("当日上涨 2.5%", PRICE_TEXT), [2.5])
        self.assertEqual(unsupported_numbers("收盘价 1465 元", PRICE_TEXT), [1465])

    def test_thousands_separator_is_one_number(self):
        self.assertEqual(unsupported_numbers("收盘价 1,513.00 元", PRICE_TEXT), [])
        self.assertEqual(unsupported_numbers("市值 18,913.73 亿元", PRICE_TEXT), [18913.73])

    def test_small_counts_are_not_checked(self):
        # 「近 5 日」「3 连板」这类计数在证据里到处都是，核对没有意义
        self.assertEqual(unsupported_numbers("近 5 日上涨，3 连板", PRICE_TEXT), [])

    def test_percentage_integer_is_checked(self):
        self.assertEqual(unsupported_numbers("涨幅 50%", PRICE_TEXT), [50.0])
        self.assertEqual(unsupported_numbers("涨幅 16.48%", PRICE_TEXT), [])


class NumberContextTest(unittest.TestCase):
    """数字核对要分语境：大段证据里几乎任何小数都能碰上，不分语境等于没查。"""

    TABLE = "日期 | 收盘 | 涨跌% | 量(万手)\n2026-11-17 | 1457.70 | 0.26 | 3.5\n当日 +1.89%\n"

    def test_percent_only_matches_percent_context(self):
        # 成交量 3.5 万手不能给「上涨 3.5%」作证
        self.assertEqual(unsupported_numbers("当日上涨 3.5%。", self.TABLE), [3.5])
        self.assertEqual(unsupported_numbers("当日上涨 1.9%。", self.TABLE), [])
        self.assertEqual(unsupported_numbers("当日上涨 0.3%。", self.TABLE), [])   # 表头含 % 的那一列
        self.assertEqual(unsupported_numbers("当日上涨 0.4%。", self.TABLE), [0.4])

    def test_table_header_units_apply_to_that_column_only(self):
        text = "报告期 | 公告日 | 营收同比%\n2026-09-30 | 2026-10-31 | 1.96\n成交量 3.5 万手\n"
        self.assertEqual(unsupported_numbers("营收同比 2%。", text), [])
        self.assertEqual(unsupported_numbers("营收同比 3%。", text), [3.0])
        # 不带 % 的数字仍然在全部数字里找
        self.assertEqual(unsupported_numbers("收盘价 1457.7 元", text), [1457.7])

    def test_separator_line_keeps_the_header(self):
        # 证据里的财务表在表头和数据之间有一行短横线，不能把它当成表格结束
        text = ("报告期 | 公告日 | 营收同比% | 归母净利同比%\n" + "-" * 40 + "\n"
                "2026-09-30 | 2026-10-31 | 1.96 | -0.25\n" + "-" * 40 + "\n口径说明：均为累计口径。\n")
        self.assertEqual(unsupported_numbers("2026-09-30 报告期营收同比 1.96%。", text), [])
        self.assertEqual(unsupported_numbers("归母净利润同比 -0.3%。", text), [])
        self.assertEqual(unsupported_numbers("归母净利润同比 -0.4%。", text), [0.4])
        self.assertEqual(unsupported_numbers("营收同比 1.96%。", "口径说明：均为累计口径。"), [1.96])   # 表格之外的文字没有表头

    def test_rounding_must_be_correct(self):
        # 3.5 不是 3.38 的四舍五入
        self.assertEqual(unsupported_numbers("上涨 3.4%。", "当日 +3.38%"), [])
        self.assertEqual(unsupported_numbers("上涨 3.5%。", "当日 +3.38%"), [3.5])

    def test_fullwidth_percent_sign(self):
        self.assertEqual(unsupported_numbers("涨幅 1.9％", "当日 +1.89%"), [])
        self.assertEqual(unsupported_numbers("涨幅 3.5％", "当日 +1.89%"), [3.5])

    def test_downgrade_reaches_the_analyst_result(self):
        pack = make_pack()
        text = pack.by_id["m-price"].content + "\n日期 | 收盘 | 涨跌% | 量(万手)\n2026-11-17 | 1457.70 | 0.26 | 3.5\n"
        pack.items[0] = Evidence("m-price", "metric", "行情", "日线", "2026-12-04", text)
        doc = analyst_doc(points=[
            point("当日上涨 3.5%。", quote="当日 +1.89%"),
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("近 20 日上涨 4.13%。", quote="近 20 日 +4.13%"),
        ])
        clean, report = validate_analyst(doc, pack.by_id, "market")
        self.assertEqual(clean["points"][0]["kind"], "inference")
        self.assertIn("number_mismatch", codes(report, "fixed"))


class SourceIdFixTest(unittest.TestCase):
    def test_numbered_evidence_requires_exact_match(self):
        doc = analyst_doc(points=[
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
            point("某机构给出买入评级。", sources=["e-report-3"]),   # 只有两份研报
        ])
        _, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertIn("unknown_source", codes(report))
        self.assertEqual(report.stats.dropped, 1)

    def test_unnumbered_typo_is_corrected(self):
        doc = analyst_doc(points=[
            point("收盘价 1513.00 元。", sources=["m-prices"], quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertIn("source_typo", codes(report, "fixed"))
        self.assertEqual(clean["points"][0]["source_ids"], ["m-price"])


# ───────────────────────── 分析师输出 ─────────────────────────

class AnalystValidationTest(unittest.TestCase):
    def test_valid_output_passes(self):
        clean, report = validate_analyst(analyst_doc(), make_pack().by_id, "market")
        self.assertTrue(report.ok, report.issues)
        self.assertEqual(report.stats.kept, 3)
        self.assertEqual(report.stats.downgraded, 0)
        self.assertEqual(report.stats.kinds, {"fact": 2, "inference": 1})

    def test_fact_citing_only_opinions_becomes_opinion(self):
        doc = analyst_doc(points=[
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
            point("该股被机构看好。", sources=["e-report-1"], quote="评级：买入"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertIn("fact_on_opinion", codes(report, "fixed"))
        self.assertEqual(clean["points"][2]["kind"], "opinion")

    def test_fabricated_number_is_downgraded(self):
        doc = analyst_doc(points=[
            point("当日上涨 3.5%。", quote="当日 +1.89%"),
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("近 20 日上涨 4.13%。", quote="近 20 日 +4.13%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertIn("number_mismatch", codes(report, "fixed"))
        self.assertEqual(clean["points"][0]["kind"], "inference")
        self.assertIsNone(clean["points"][0]["quote"])
        self.assertEqual(report.stats.downgraded, 1)

    def test_number_must_be_in_the_cited_evidence(self):
        # 财务数字确实存在，但引的是行情证据，同样不能算 fact
        doc = analyst_doc(points=[
            point("毛利率 89.58%。", sources=["m-price"]),
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertEqual(clean["points"][0]["kind"], "inference")

    def test_wrong_quote_removes_quote_and_downgrades(self):
        doc = analyst_doc(points=[
            point("收盘价 1513.00 元。", quote="收盘价突破所有均线"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
            point("近 20 日上涨 4.13%。", quote="近 20 日 +4.13%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertIn("quote_mismatch", codes(report, "fixed"))
        self.assertEqual(clean["points"][0]["kind"], "inference")
        self.assertIsNone(clean["points"][0]["quote"])

    def test_quote_ignores_whitespace_and_fullwidth_punctuation(self):
        doc = analyst_doc(points=[
            point("收盘价 1513.00 元。", quote="收盘1513.00，当日+1.89%"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
            point("近 20 日上涨 4.13%。", quote="近 20 日 +4.13%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertEqual(clean["points"][0]["kind"], "fact")

    def test_fact_without_source_is_downgraded(self):
        doc = analyst_doc(points=[
            {"claim": "公司是行业龙头。", "kind": "fact", "weight": "high"},
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
            point("当日上涨 1.89%。", quote="当日 +1.89%"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertEqual(clean["points"][0]["kind"], "inference")
        self.assertIn("no_source", codes(report, "fixed"))

    def test_inference_and_opinion_do_not_need_fact_checks(self):
        doc = analyst_doc(points=[
            point("预计还有 20% 的空间。", kind="inference"),
            point("市场普遍看好。", kind="opinion", sources=["e-report-1"]),
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
        ])
        clean, report = validate_analyst(doc, make_pack().by_id, "market")
        self.assertEqual([p["kind"] for p in clean["points"]], ["inference", "opinion", "fact"])

    def test_structural_problems_are_errors(self):
        clean, report = validate_analyst(analyst_doc(summary="", risks=[], points=[
            point("收盘价 1513.00 元。", quote="收盘 1513.00"),
        ]), make_pack().by_id, "market")
        self.assertFalse(report.ok)
        self.assertIn("empty_summary", codes(report))
        self.assertIn("no_risks", codes(report))
        self.assertIn("few_facts", codes(report))

    def test_banned_phrase_is_error_and_stripped(self):
        clean, report = validate_analyst(analyst_doc(summary="后市必涨。"), make_pack().by_id, "market")
        self.assertIn("banned_phrase", codes(report))
        self.assertEqual(clean["summary"], "后市〔违规表述已删除〕。")

    def test_malformed_points_do_not_crash(self):
        for bad in ("不是数组", [None, 42, {"kind": "fact"}, {"claim": "  "}]):
            with self.subTest(bad=bad):
                clean, report = validate_analyst(analyst_doc(points=bad), make_pack().by_id, "market")
                self.assertFalse(report.ok)
                self.assertEqual(clean["points"], [])


# ───────────────────────── 研究总监输出 ─────────────────────────

class DirectorValidationTest(unittest.TestCase):
    def test_valid_conditional_plan(self):
        clean, report = validate_director(director_doc(), make_pack())
        self.assertTrue(report.ok, [i.to_dict() for i in report.issues])
        plan = clean["price_plan"]
        self.assertEqual(plan["entry"]["price"], 1513.00)
        self.assertEqual(plan["target"]["price"], round(1518.51 * 1.05, 2))
        self.assertEqual(plan["stop"]["price"], round(1458.68 * 0.985, 2))
        # 盈亏比由程序计算，不取模型给的数
        self.assertAlmostEqual(plan["reward_risk"], (1594.44 - 1513.00) / (1513.00 - 1436.80), places=2)
        self.assertEqual(clean["decision"]["status"], "conditional")
        self.assertIn(report.evidence_level, ("strong", "moderate", "weak"))

    def test_plan_order_is_enforced(self):
        doc = director_doc()
        doc["price_plan"]["stop"] = {"anchor": "range_high_60", "offset_pct": 0}   # 止损高于入场
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_order", codes(report))
        self.assertIsNone(clean["price_plan"])

    def test_plan_anchor_must_exist(self):
        doc = director_doc()
        doc["price_plan"]["entry"] = {"anchor": "year_high", "offset_pct": 0}
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_anchor", codes(report))
        self.assertIsNone(clean["price_plan"])

    def test_plan_offset_out_of_range(self):
        doc = director_doc()
        doc["price_plan"]["target"] = {"anchor": "last_close", "offset_pct": 80}
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_offset_range", codes(report))

    def test_conditional_requires_invalidation_and_trigger(self):
        doc = director_doc()
        doc["conditions"] = [{"type": "trigger", "text": "放量突破前高。"}]
        _, report = validate_director(doc, make_pack())
        self.assertIn("no_invalidation", codes(report))

        doc["conditions"] = [{"type": "invalidation", "text": "收盘跌破 MA20。"}]
        _, report = validate_director(doc, make_pack())
        self.assertIn("no_trigger", codes(report))

    def test_condition_type_inferred_from_wording(self):
        doc = director_doc()
        doc["conditions"] = [
            {"text": "是否放量突破前高。"},     # 「是否」不应被误判成失效条件
            {"text": "方案失效：跌破 MA20。"},
        ]
        clean, _ = validate_director(doc, make_pack())
        self.assertEqual([c["type"] for c in clean["conditions"]], ["trigger", "invalidation"])

    def test_conditional_requires_price_plan(self):
        doc = director_doc()
        doc["price_plan"] = None
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_missing", codes(report))

    def test_plan_dropped_when_not_conditional(self):
        doc = director_doc()
        doc["decision"].update(status="no_plan", rating="观望")
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_not_allowed", codes(report, "fixed"))
        self.assertIsNone(clean["price_plan"])

    def test_no_plan_for_sell_rating(self):
        doc = director_doc()
        doc["decision"].update(status="conditional", rating="减仓", stance="bearish")
        clean, report = validate_director(doc, make_pack())
        self.assertIn("plan_not_allowed", codes(report, "fixed"))
        self.assertIsNone(clean["price_plan"])

    def test_buy_requires_conditional_plan(self):
        doc = director_doc()
        doc["decision"].update(status="observe", price_plan=None)
        doc["price_plan"] = None
        _, report = validate_director(doc, make_pack())
        self.assertIn("buy_without_plan", codes(report))

    def test_rating_alias_and_unknown_rating(self):
        doc = director_doc()
        doc["decision"]["rating"] = "增持"
        clean, report = validate_director(doc, make_pack())
        self.assertTrue(report.ok, [i.to_dict() for i in report.issues])
        self.assertEqual(clean["decision"]["rating"], "买入")

        doc["decision"]["rating"] = "梭哈"
        clean, report = validate_director(doc, make_pack())
        self.assertIn("bad_rating", codes(report))
        self.assertEqual(clean["decision"]["rating"], "观望")

    def test_stance_must_match_rating(self):
        doc = director_doc()
        doc["decision"]["stance"] = "bearish"
        _, report = validate_director(doc, make_pack())
        self.assertIn("stance_conflict", codes(report))

    def test_scenarios_and_factors_required(self):
        doc = director_doc()
        doc["scenarios"] = [{"name": "乐观", "description": "上涨。"}]
        doc["factors"] = []
        _, report = validate_director(doc, make_pack())
        self.assertIn("few_scenarios", codes(report))
        self.assertIn("no_factors", codes(report))

    def test_factor_direction_is_carried_or_defaulted(self):
        doc = director_doc()
        doc["factors"][1].pop("direction")
        clean, _ = validate_director(doc, make_pack())
        self.assertEqual([f.get("direction") for f in clean["factors"]], ["positive", "uncertain"])

    def test_banned_phrase_anywhere_is_error(self):
        for field, value in (("conflicts", ["后市必涨。"]), ("risks", ["胜率 90%"]),
                             ("thesis", "一定 会涨的。")):
            with self.subTest(field=field):
                doc = director_doc()
                if field == "thesis":
                    doc["decision"]["thesis"] = value
                else:
                    doc[field] = value
                _, report = validate_director(doc, make_pack())
                self.assertIn("banned_phrase", codes(report))

    def test_evidence_level_weakened_by_stale_price(self):
        pack = make_pack()
        _, fresh = validate_director(director_doc(), pack)
        pack.price_lag_days = 6
        _, stale = validate_director(director_doc(), pack)
        self.assertEqual(stale.evidence_level, "weak")
        self.assertNotEqual(fresh.evidence_level, "weak")

    def test_evidence_level_weak_without_price_data(self):
        pack = make_pack()
        pack.latest_trade_date = None
        pack.items = [i for i in pack.items if i.id != "m-price"]
        _, report = validate_director(director_doc(), pack)
        self.assertEqual(report.evidence_level, "weak")

    def test_downgrades_lower_evidence_level(self):
        doc = director_doc()
        doc["factors"] = [
            {"claim": f"收盘价 1513.00 元，第 {i} 点。", "kind": "fact", "source_ids": ["m-price"],
             "quote": "收盘 1513.00", "direction": "positive", "weight": "high"}
            for i in range(8)
        ] + [
            {"claim": "涨幅达到 99%。", "kind": "fact", "source_ids": ["m-price"], "direction": "positive"},
        ]
        _, report = validate_director(doc, make_pack())
        self.assertEqual(report.stats.downgraded, 1)
        self.assertNotEqual(report.evidence_level, "strong")

    def test_malformed_director_output_does_not_crash(self):
        for bad in ({}, {"decision": "x", "factors": 3, "conditions": "abc", "scenarios": None, "price_plan": []},
                    {"decision": {"rating": None, "status": None}, "price_plan": {"entry": "last_close"}}):
            with self.subTest(bad=bad):
                clean, report = validate_director(bad, make_pack())
                self.assertFalse(report.ok)
                self.assertEqual(clean["decision"]["rating"], "观望")


# ───────────────────────── 涨跌停规则 ─────────────────────────

class PriceLimitTest(unittest.TestCase):
    def test_limit_percent_by_board(self):
        self.assertEqual(limit_percent("600519.SH"), 10.0)
        self.assertEqual(limit_percent("000001.SZ"), 10.0)
        self.assertEqual(limit_percent("300750.SZ"), 20.0)
        self.assertEqual(limit_percent("688981.SH"), 20.0)
        self.assertEqual(limit_percent("920008.BJ"), 30.0)
        self.assertEqual(limit_percent("430047.BJ"), 30.0)

    def test_limit_price_rounds_half_up_to_cent(self):
        self.assertEqual(limit_prices(1513.00, "600519.SH"), (1664.30, 1361.70))
        self.assertEqual(limit_prices(10.05, "000001.SZ")[0], 11.06)   # 不能用银行家舍入
        self.assertEqual(limit_prices(10.01, "000001.SZ")[0], 11.01)


if __name__ == "__main__":
    unittest.main()
