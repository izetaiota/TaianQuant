"""国家队与宽基 ETF 追踪模块单元测试"""
import unittest

from datetime import date

from app.main import app
from app.services.datasource.cninfo_etf_holders import (
    _infer_period_from_title,
    parse_top10_holders_from_text,
)
from app.services.etf_observer_service import DEFAULT_ETF_POOL, _build_holder_upserts
from app.services.institution_service import is_national_team_holder


class TestNationalTeamAndEtf(unittest.TestCase):
    def test_national_team_holder_matcher(self):
        self.assertTrue(is_national_team_holder("中央汇金资产管理有限责任公司"))
        self.assertTrue(is_national_team_holder("中央汇金投资有限责任公司"))
        self.assertTrue(is_national_team_holder("中国证券金融股份有限公司"))
        self.assertTrue(is_national_team_holder("国新投资有限公司"))
        self.assertTrue(is_national_team_holder("梧桐树投资平台有限责任公司"))
        self.assertFalse(is_national_team_holder("易方达基金管理有限公司"))
        self.assertFalse(is_national_team_holder("香港中央结算有限公司"))
        self.assertFalse(is_national_team_holder(None))

    def test_default_etf_pool_core_22(self):
        codes = [x["ts_code"] for x in DEFAULT_ETF_POOL]
        self.assertEqual(len(codes), len(set(codes)))
        core_22 = [x for x in DEFAULT_ETF_POOL if x["is_core_22"]]
        self.assertEqual(len(core_22), 22)

    def test_parse_cninfo_holders_text_wan_unit(self):
        sample = """
        期末前十名场内基金份额持有人（单位：万份）
        1 中央汇金投资有限责任公司 1,234,567.89 45.12%
        2 中央汇金资产管理有限责任公司 345,678.00 12.63%
        3 中国人寿保险股份有限公司 56,789.10 2.08%
        """
        rows = parse_top10_holders_from_text(sample)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["rank"], 1)
        self.assertTrue(rows[0]["is_national"])
        self.assertAlmostEqual(rows[0]["hold_share"], 1234567.89, places=2)
        self.assertAlmostEqual(rows[0]["hold_ratio"], 45.12, places=2)
        self.assertTrue(rows[1]["is_national"])
        self.assertFalse(rows[2]["is_national"])

    def test_parse_cninfo_holders_text_share_unit(self):
        sample = """
        9.2 期末上市基金前十名持有人 ................................... 75
        其他无关目录
        9.2 期末上市基金前十名持有人
        序号 持有人名称 持有份额（份） 占上市总份额比例（%）
        1 中央汇金资产管理有 限责任公司 37,858,474,974.00 42.62
        2
        北京诚旸投资有限公
        司－诚旸灵活配置私
        募证券投资基金
        179,399,890.00 0.20
        3 某证券股份有限公司 20,000,000.00 3.10
        """
        rows = parse_top10_holders_from_text(sample)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["holder_name"], "中央汇金资产管理有限责任公司")
        self.assertAlmostEqual(rows[0]["hold_share"], 3785847.4974, places=4)
        self.assertTrue(rows[0]["is_national"])
        self.assertIn("北京诚旸投资有限公司", rows[1]["holder_name"])
        self.assertAlmostEqual(rows[1]["hold_ratio"], 0.20, places=2)
        self.assertFalse(rows[2]["is_national"])

    def test_infer_period_from_title_handles_chinese_numerals(self):
        self.assertEqual(
            _infer_period_from_title("富国中证1000ETF二0二五年年度报告", date(2026, 3, 31)),
            date(2025, 12, 31),
        )
        self.assertEqual(
            _infer_period_from_title("某ETF二〇二四年年度报告", date(2025, 3, 31)),
            date(2024, 12, 31),
        )
        self.assertEqual(
            _infer_period_from_title("某ETF二零二六年中期报告", date(2026, 8, 30)),
            date(2026, 6, 30),
        )

    def test_institution_national_team_routes_registered(self):
        paths = {r.path for r in app.routes}
        self.assertIn("/api/v1/institution/national-team/etf-flow", paths)
        self.assertIn("/api/v1/institution/national-team/etf-holders", paths)
        self.assertIn("/api/v1/institution/national-team/stocks", paths)
        self.assertIn("/api/v1/institution/sync/etf-share", paths)
        self.assertIn("/api/v1/institution/sync/etf-share/status", paths)
        self.assertIn("/api/v1/institution/sync/etf-holders", paths)
        self.assertIn("/api/v1/institution/sync/etf-holders/status", paths)

    def test_build_holder_upserts_merges_duplicate_names(self):
        rep = {
            "period": date(2024, 12, 31),
            "ann_date": date(2025, 3, 31),
            "source_url": "https://example.com",
            "holders": [
                {"rank": 1, "holder_name": "中央汇金投资有限责任公司", "is_national": True, "hold_share": 100.0, "hold_ratio": 40.0},
                {"rank": 2, "holder_name": "中国人寿保险股份有限公司", "is_national": False, "hold_share": 30.0, "hold_ratio": 7.28},
                {"rank": 6, "holder_name": "中国人寿保险股份有限公司", "is_national": False, "hold_share": 10.0, "hold_ratio": 1.41},
            ],
        }
        upserts, cur_map = _build_holder_upserts("512500.SH", rep, {"中国人寿保险股份有限公司": 25.0})
        self.assertEqual(len(upserts), 2)
        self.assertEqual(upserts[1]["rank"], 2)
        self.assertAlmostEqual(upserts[1]["hold_share"], 40.0, places=4)
        self.assertAlmostEqual(upserts[1]["hold_ratio"], 8.69, places=4)
        self.assertAlmostEqual(upserts[1]["share_change"], 15.0, places=4)
        self.assertAlmostEqual(cur_map["中国人寿保险股份有限公司"], 40.0, places=4)


if __name__ == "__main__":
    unittest.main()
