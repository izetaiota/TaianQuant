"""Wave B2 单元测试：A 股指标库校准扩充（KDJ/CCI/WR/DMI/BIAS/PSY/SuperTrend）与免费补充数据源。"""
import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.market import StockIndicator
from app.routers.auth import current_user
from app.schemas.market import StockIndicatorOut
from app.services.custom_signal_service import SIGNAL_FIELDS, compile_screener_signal_sql, enrich_bars_dataframe
from app.services.datasource import free_ashare_feeds as feeds
from app.services.indicator_service import (
    IndicatorService,
    compute_a_share_kdj,
    compute_supertrend,
)
from app.services.short_term_service import enrich_limit_reasons_with_ths


def _exec_res(*, scalar=None, scalars=None, all_rows=None):
    return SimpleNamespace(
        scalar_one_or_none=lambda: scalar,
        scalar=lambda: scalar,
        scalars=lambda: SimpleNamespace(all=lambda: (scalars or [])),
        all=lambda: (all_rows or []),
    )


class IndicatorCalibrationAndExpansionTest(unittest.TestCase):
    def test_a_share_kdj_tongdaxin_ema_recursion(self):
        # 前9日低点=10，高点=20，第9日收盘=20 => RSV=100
        # K = 2/3*50 + 1/3*100 = 66.6667, D = 2/3*50 + 1/3*66.6667 = 55.5556, J = 3K - 2D = 88.8889
        high = np.array([15, 16, 17, 18, 19, 18, 19, 19, 20, 20], dtype=float)
        low = np.array([10, 11, 11, 12, 12, 11, 12, 13, 14, 15], dtype=float)
        close = np.array([12, 13, 14, 15, 16, 15, 17, 18, 20, 15], dtype=float)
        k, d, j = compute_a_share_kdj(high, low, close)
        self.assertTrue(np.isnan(k[7]))
        self.assertAlmostEqual(k[8], 200.0 / 3.0, places=4)
        self.assertAlmostEqual(d[8], 500.0 / 9.0, places=4)
        self.assertAlmostEqual(j[8], 3 * k[8] - 2 * d[8], places=4)

        # 平盘 H == L == C 时 RSV 默认取 50，不产生 NaN/ZeroDivision
        flat = np.full(12, 10.0)
        kf, df_, jf = compute_a_share_kdj(flat, flat, flat)
        self.assertAlmostEqual(kf[-1], 50.0, places=4)
        self.assertAlmostEqual(df_[-1], 50.0, places=4)
        self.assertAlmostEqual(jf[-1], 50.0, places=4)

    def test_supertrend_no_lookahead_and_indicator_alignment(self):
        rng = np.random.default_rng(7)
        n = 60
        steps = rng.normal(0.002, 0.015, size=n)
        close = 20.0 * np.cumprod(1.0 + steps)
        open_ = close * (1.0 - rng.normal(0.0, 0.005, size=n))
        high = np.maximum(open_, close) * 1.015
        low = np.minimum(open_, close) * 0.985
        vol = rng.uniform(1e5, 5e5, size=n)

        st_base, dir_base = compute_supertrend(high, low, close)
        # 修改最后10根未来行情，检查 t=45 的结果保持逐位不变
        high_mut = high.copy()
        low_mut = low.copy()
        close_mut = close.copy()
        high_mut[46:] *= 1.5
        low_mut[46:] *= 0.6
        close_mut[46:] *= 1.4
        st_mut, dir_mut = compute_supertrend(high_mut, low_mut, close_mut)
        self.assertAlmostEqual(st_base[45], st_mut[45], places=8)
        self.assertEqual(dir_base[45], dir_mut[45])

        df = pd.DataFrame({
            "trade_date": [date(2026, 1, 1) + timedelta(days=i) for i in range(n)],
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "vol": vol,
            "amount": vol * close,
        })
        ind_df = IndicatorService().compute(df)
        sig_df = enrich_bars_dataframe(df)

        for col in ("kdj_k", "kdj_d", "kdj_j", "cci14", "wr14", "dmi_pdi", "dmi_mdi", "adx14", "bias6", "bias12", "bias24", "psy12", "supertrend", "supertrend_dir"):
            self.assertIn(col, ind_df.columns)
            self.assertIn(col, sig_df.columns)
            self.assertAlmostEqual(float(ind_df[col].iloc[-1]), float(sig_df[col].iloc[-1]), places=6)
            self.assertIn(col, SIGNAL_FIELDS)
            self.assertTrue(hasattr(StockIndicator, col))
            self.assertIn(col, StockIndicatorOut.model_fields)

        # WR14 取值区间应在 0~100 正标度内
        wr_valid = ind_df["wr14"].dropna()
        self.assertTrue((wr_valid >= 0.0).all() and (wr_valid <= 100.0).all())

    def test_screener_sql_compiles_extended_indicator_fields(self):
        clause, params, needs_ind = compile_screener_signal_sql(
            [
                {"field": "cci14", "op": "lt", "value": -100},
                {"field": "supertrend_dir", "op": "eq", "value": 1},
            ],
            "AND",
            param_prefix="w2",
        )
        self.assertTrue(needs_ind)
        self.assertIn("ind.cci14", clause)
        self.assertIn("ind.supertrend_dir", clause)
        self.assertEqual(params["w2_0"], -100.0)
        self.assertEqual(params["w2_1"], 1.0)


class FreeAshareFeedsTest(unittest.IsolatedAsyncioTestCase):
    async def test_big_deals_and_ths_limit_reason_fallback(self):
        mock_ticks = {
            "data": {
                "details": [
                    "14:55:00,100.00,100,2,2",   # 100 * 100 * 100 / 1e4 = 100万 主买
                    "14:55:10,100.00,20,1,1",    # 20万 < 50万 过滤
                    "14:55:20,100.00,60,3,1",    # 60万 主卖
                ]
            }
        }
        with patch("app.services.datasource.free_ashare_feeds._em_get_json", new=AsyncMock(return_value=mock_ticks)):
            bd = await feeds.fetch_stock_big_deals("600519.SH", min_amount_wan=50.0)
        self.assertEqual(bd["big_deal_count"], 2)
        self.assertEqual(bd["buy_count"], 1)
        self.assertEqual(bd["sell_count"], 1)
        self.assertAlmostEqual(bd["net_amount_wan"], 40.0, places=2)

        with patch(
            "app.services.datasource.free_ashare_feeds.get_ths_limit_reason_map",
            new=AsyncMock(return_value={"603232.SH": {"reason_type": "AI安全", "limit_up_type": "换手板"}}),
        ):
            enriched = await enrich_limit_reasons_with_ths([{"ts_code": "603232.SH", "lu_desc": "", "theme": ""}])
        self.assertEqual(enriched[0]["lu_desc"], "AI安全")
        self.assertEqual(enriched[0]["limit_up_type"], "换手板")

    async def test_call_auction_rush_falls_back_to_local_daily(self):
        today = date(2026, 12, 25)
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[
            _exec_res(scalar=today),
            _exec_res(all_rows=[
                (
                    SimpleNamespace(
                        ts_code="000001.SZ",
                        open=Decimal("11.00"),
                        close=Decimal("11.20"),
                        pre_close=Decimal("10.00"),
                        pct_chg=Decimal("12.00"),
                        amount=Decimal("250000"),  # 千元 = 2.5亿
                    ),
                    "平安银行",
                    Decimal("3.20"),
                    Decimal("4.50"),
                )
            ]),
        ])
        with (
            patch("app.services.datasource.free_ashare_feeds._em_get_json", new=AsyncMock(side_effect=RuntimeError("502"))),
            patch("app.services.datasource.free_ashare_feeds._get_json", new=AsyncMock(side_effect=RuntimeError("timeout"))),
        ):
            res = await feeds.fetch_call_auction_rush(db, limit=10)
        self.assertEqual(res["source"], "local_daily")
        self.assertTrue(res["is_stale"])
        self.assertEqual(res["count"], 1)
        self.assertAlmostEqual(res["items"][0]["gap_pct"], 10.0, places=2)


class WaveB2RouterTest(unittest.TestCase):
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

    def test_short_term_supplement_endpoints(self):
        with (
            patch("app.services.short_term_service.get_call_auction_rush_snapshot", new=AsyncMock(return_value={"trade_date": "2026-12-25", "count": 1, "items": [{"ts_code": "600519.SH"}], "source": "local_daily", "is_stale": True})),
            patch("app.services.datasource.free_ashare_feeds.fetch_ths_limit_up_pool", new=AsyncMock(return_value=[{"ts_code": "603232.SH", "reason_type": "AI安全"}])),
            patch("app.services.datasource.free_ashare_feeds.fetch_stock_dzjy", new=AsyncMock(return_value={"ts_code": "600519.SH", "count": 1, "items": [{"premium_pct": -2.5}]})),
            patch("app.services.datasource.free_ashare_feeds.fetch_stock_dividend_em", new=AsyncMock(return_value={"ts_code": "600519.SH", "count": 1, "items": [{"plan_profile": "10派256.00元"}]})),
            patch("app.services.datasource.free_ashare_feeds.fetch_stock_big_deals", new=AsyncMock(return_value={"ts_code": "600519.SH", "big_deal_count": 3, "net_amount_wan": 120.5})),
        ):
            self.assertEqual(self.client.get("/api/v1/short-term/auction-rush").json()["data"]["count"], 1)
            self.assertEqual(self.client.get("/api/v1/short-term/ths-limit-pool").json()["data"]["count"], 1)
            self.assertEqual(self.client.get("/api/v1/short-term/dzjy/600519.SH").json()["data"]["count"], 1)
            self.assertEqual(self.client.get("/api/v1/short-term/dividend/600519.SH").json()["data"]["count"], 1)
            self.assertEqual(self.client.get("/api/v1/short-term/big-deals/600519.SH").json()["data"]["big_deal_count"], 3)


if __name__ == "__main__":
    unittest.main()
