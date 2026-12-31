"""安全校验、本地存储路径修复、路由鉴权及回测引擎单元测试。"""
import unittest

import pandas as pd

from app.core.security import (
    decrypt_field,
    decrypt_field_or_plain,
    encrypt_field,
    validate_outbound_url,
)
from app.services.backtest_service import BacktestEngine
from app.services.storage.local import LocalStorage


class SecurityAndStorageTest(unittest.TestCase):
    def test_validate_outbound_url_blocks_private_and_metadata(self):
        for bad in (
            "http://127.0.0.1:8000",
            "https://127.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data/",
            "https://10.0.0.1/internal",
            "https://192.168.1.1/router",
            "https://localhost/secret",
            "file:///etc/passwd",
            "http://api.openai.com/v1",  # allow_http=False by default
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                validate_outbound_url(bad)

        # allow_http=True 仅允许公网地址，仍阻断内网
        with self.assertRaises(ValueError):
            validate_outbound_url("http://127.0.0.1:8080", allow_http=True)

        self.assertEqual(
            validate_outbound_url("https://8.8.8.8/v1/"),
            "https://8.8.8.8/v1",
        )

    def test_encrypt_and_decrypt_field_or_plain(self):
        token = encrypt_field("sk-test-secret-123")
        self.assertTrue(token.startswith("gAAAAA"))
        self.assertEqual(decrypt_field(token), "sk-test-secret-123")
        self.assertEqual(decrypt_field_or_plain(token), "sk-test-secret-123")
        # 兼容历史明文
        self.assertEqual(decrypt_field_or_plain("legacy-plain-secret"), "legacy-plain-secret")

    def test_pyjwt_and_native_bcrypt_roundtrip(self):
        from app.core.security import create_access_token, decode_token, hash_password, verify_password

        hashed = hash_password("MyStrongPwd!2026")
        self.assertTrue(hashed.startswith("$2b$"))
        self.assertTrue(verify_password("MyStrongPwd!2026", hashed))
        self.assertFalse(verify_password("wrong", hashed))
        self.assertFalse(verify_password("anything", "not-a-bcrypt-hash"))

        tok = create_access_token(subject=42, extra={"role": "R_SUPER"})
        payload = decode_token(tok)
        self.assertEqual(payload["sub"], "42")
        self.assertEqual(payload["type"], "access")
        self.assertEqual(payload["role"], "R_SUPER")

    def test_local_storage_get_url_preserves_prefix_chars(self):
        storage = LocalStorage()
        # 文件名以 u/p/l/o/a/d/s 开头时，不应被 lstrip 误截断
        self.assertEqual(
            storage.get_url("uploads/ultra_report.pdf"),
            "/static/uploads/ultra_report.pdf",
        )


class BacktestEngineTest(unittest.TestCase):
    def setUp(self):
        self.engine = BacktestEngine()

    def test_signals_to_positions_holds_until_exit(self):
        idx = pd.date_range("2025-01-01", periods=6, freq="B")
        signals = pd.Series([0, 1, 0, 0, -1, 0], index=idx)
        pos = self.engine._signals_to_positions(signals)
        self.assertEqual(pos.tolist(), [0.0, 1.0, 1.0, 1.0, 0.0, 0.0])

    def test_trade_alignment_and_costs(self):
        idx = pd.date_range("2025-01-01", periods=5, freq="B")
        df = pd.DataFrame({"close": [10.0, 10.0, 11.0, 12.1, 12.1]}, index=idx)
        # 第 2 天（索引 1，价格 10.0）买入，第 4 天（索引 3，价格 12.1）卖出
        signals = pd.Series([0, 1, 0, -1, 0], index=idx)
        res = self.engine._run_backtest(
            df,
            signals,
            initial_capital=100000.0,
            commission_rate=0.0,
            stamp_duty_rate=0.0,
            slippage=0.0,
        )
        self.assertEqual(res["trade_count"], 1)
        trade = res["trades"][0]
        self.assertAlmostEqual(trade["entry_price"], 10.0, places=4)
        self.assertAlmostEqual(trade["exit_price"], 12.1, places=4)
        self.assertAlmostEqual(trade["pnl_pct"], 21.0, places=2)
        self.assertAlmostEqual(res["total_return"], 21.0, places=2)

    def test_zero_price_and_short_window_no_crash(self):
        idx = pd.date_range("2025-01-01", periods=3, freq="B")
        df = pd.DataFrame({"close": [10.0, 20.0, 40.0]}, index=idx)
        signals = pd.Series([1, 0, -1], index=idx)
        res = self.engine._run_backtest(df, signals, initial_capital=10000.0)
        self.assertLessEqual(res["annual_return"], 99999.0)
        self.assertGreaterEqual(res["annual_return"], -99999.0)

    def test_limit_up_limit_down_and_suspension_block_execution(self):
        idx = pd.date_range("2025-01-01", periods=5, freq="B")
        df = pd.DataFrame(
            {
                "open": [11.0, 11.0, 10.0, 9.0, 9.0],
                "high": [11.0, 11.5, 10.0, 9.0, 9.5],
                "low": [11.0, 10.8, 10.0, 9.0, 8.9],
                "close": [11.0, 11.2, 10.0, 9.0, 9.2],
                "vol": [1000.0, 1000.0, 0.0, 1000.0, 1000.0],
                "up_limit": [11.0, 12.1, 12.3, 11.0, 9.9],
                "down_limit": [9.0, 9.9, 10.1, 9.0, 8.1],
            },
            index=idx,
        )
        # bar 0 一字涨停买不进；bar 1 正常买入；bar 2 停牌卖不出；bar 3 一字跌停卖不出；bar 4 正常卖出
        signals = pd.Series([1, 1, -1, -1, -1], index=idx)
        pos = self.engine._signals_to_positions(signals, df)
        self.assertEqual(pos.tolist(), [0.0, 1.0, 1.0, 1.0, 0.0])

    def test_apply_qfq_adjusts_prices(self):
        idx = pd.date_range("2025-01-01", periods=2, freq="B")
        df = pd.DataFrame(
            {"close": [20.0, 10.0], "open": [20.0, 10.0], "adj_factor": [1.0, 2.0]},
            index=idx,
        )
        qfq = self.engine._apply_qfq(df)
        self.assertAlmostEqual(float(qfq["close"].iloc[0]), 10.0, places=4)
        self.assertAlmostEqual(float(qfq["close"].iloc[1]), 10.0, places=4)
        self.assertEqual(qfq.attrs.get("adjusted_mode"), "qfq")

        raw = self.engine._apply_qfq(pd.DataFrame({"close": [10.0]}, index=idx[:1]))
        self.assertEqual(raw.attrs.get("adjusted_mode"), "unadjusted_warning")


class RouterAuthGuardTest(unittest.TestCase):
    def test_protected_routers_declare_dependencies(self):
        from app.routers import (
            backtest,
            data,
            datasource,
            indicator,
            institution,
            market,
            monitor,
            news,
            task,
        )

        for mod in (backtest, data, datasource, indicator, institution, market, monitor, news, task):
            self.assertTrue(
                len(mod.router.dependencies) > 0,
                msg=f"{mod.__name__}.router should declare auth dependencies",
            )

    def test_cockpit_feeds_package_exports_and_routes(self):
        from pathlib import Path
        from app.services import cockpit_feeds
        from app.main import app

        self.assertTrue(Path(cockpit_feeds.DATA_DIR).name == "data")
        for fn_name in (
            "fetch_moneyflow",
            "fetch_futures",
            "fetch_finance_main",
            "fetch_ai_infra",
            "handle_chain_parse",
        ):
            self.assertTrue(callable(getattr(cockpit_feeds, fn_name)))

        paths = {r.path for r in app.routes}
        self.assertIn("/api/v1/market/moneyflow", paths)
        self.assertIn("/api/v1/market/ai-infra", paths)
        self.assertIn("/api/v1/market/chain-parse", paths)

    def test_distributed_task_lock_acquire_conflict_and_fallback(self):
        import asyncio
        from unittest.mock import AsyncMock, patch
        from app.services.cache_service import distributed_task_lock

        async def _run():
            # 1. 成功加锁并释放
            fake_redis = AsyncMock()
            fake_redis.set.return_value = True
            fake_redis.eval.return_value = 1
            with patch("app.services.cache_service.aioredis.from_url", return_value=fake_redis):
                async with distributed_task_lock("demo_lock", ttl_seconds=60) as ok_acq:
                    self.assertTrue(ok_acq)
            fake_redis.eval.assert_awaited_once()
            fake_redis.aclose.assert_awaited_once()

            # 2. 已被占用时不释放他人锁
            fake_redis2 = AsyncMock()
            fake_redis2.set.return_value = False
            with patch("app.services.cache_service.aioredis.from_url", return_value=fake_redis2):
                async with distributed_task_lock("demo_lock", ttl_seconds=60) as ok_acq:
                    self.assertFalse(ok_acq)
            fake_redis2.eval.assert_not_awaited()

            # 3. Redis 异常时降级放行
            with patch("app.services.cache_service.aioredis.from_url", side_effect=ConnectionError("down")):
                async with distributed_task_lock("demo_lock", ttl_seconds=60) as ok_acq:
                    self.assertTrue(ok_acq)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
