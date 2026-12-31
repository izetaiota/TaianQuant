"""基础数据拉取与数据源层单测 / 路由测试（不访问外部网络与真实数据库）。"""
import ast
import json
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pandas as pd
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user
from app.services.datasource import HealthStatus, SourceDisabledError, fetcher, get_cache, get_registry
from app.services.datasource.adapters.institution import InstitutionSource


class FetcherTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app.services.datasource import get_circuit_breaker

        get_cache().invalidate_prefix("test_fetcher:")
        get_circuit_breaker().reset()

    async def test_fetch_text_retries_then_succeeds(self):
        calls = 0

        async def _handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(503, text="busy")
            return httpx.Response(200, text="ok-body")

        client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        with patch.object(fetcher, "get_shared_client", return_value=client):
            text = await fetcher.fetch_text("https://example.com/data", retries=1, fallback_curl=False)
        await client.aclose()
        self.assertEqual(calls, 2)
        self.assertEqual(text, "ok-body")

    async def test_fetch_text_falls_back_to_curl_on_transport_error(self):
        async def _handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("tls reset", request=request)

        client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        with (
            patch.object(fetcher, "get_shared_client", return_value=client),
            patch.object(fetcher, "_curl_fetch_bytes", new=AsyncMock(return_value=b'{"ok":true}')) as m_curl,
        ):
            data = await fetcher.fetch_json(
                "https://example.com/api", retries=0, fallback_curl=True
            )
        await client.aclose()
        self.assertEqual(data, {"ok": True})
        m_curl.assert_awaited_once()

    async def test_disabled_source_raises_and_zero_ttl_bypasses_cache(self):
        reg = get_registry()
        src = reg.get("realtime_quote")
        assert src is not None
        prev_enabled = src.enabled
        try:
            src.enabled = False
            with self.assertRaises(SourceDisabledError):
                await fetcher.fetch_text("https://example.com/q", source_id="realtime_quote")

            src.enabled = True
            calls = 0

            async def _handler(request: httpx.Request) -> httpx.Response:
                nonlocal calls
                calls += 1
                return httpx.Response(200, text=f"v{calls}")

            client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
            with patch.object(fetcher, "get_shared_client", return_value=client):
                t1 = await fetcher.fetch_text(
                    "https://example.com/nocache",
                    cache_key="test_fetcher:nocache",
                    cache_ttl=0,
                )
                t2 = await fetcher.fetch_text(
                    "https://example.com/nocache",
                    cache_key="test_fetcher:nocache",
                    cache_ttl=0,
                )
            await client.aclose()
            self.assertEqual((t1, t2), ("v1", "v2"))
        finally:
            src.enabled = prev_enabled


class _FakeConfigDB:
    def __init__(self):
        self.store: dict[str, object] = {}

    async def execute(self, stmt, *args, **kwargs):
        # 简单模拟 SystemConfig 查询
        val = self.store.get("DATASOURCE_OVERRIDES")
        return SimpleNamespace(scalar_one_or_none=lambda: val)

    def add(self, obj):
        self.store[obj.key] = obj

    async def commit(self):
        pass

    async def rollback(self):
        pass


class DatasourcePatchApiTest(unittest.TestCase):
    def setUp(self):
        self.fake_db = _FakeConfigDB()

        async def _override_db():
            yield self.fake_db

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=1, username="admin", is_active=True, is_superuser=True
        )
        self.client = TestClient(app, raise_server_exceptions=False)
        self.reg = get_registry()
        self.reg.apply_overrides({})
        self.reg._overrides_loaded = True

    def tearDown(self):
        self.reg.apply_overrides({})
        self.reg._overrides_loaded = False
        app.dependency_overrides.clear()

    def test_patch_datasource_enable_disable_and_ttl(self):
        from app.services.datasource.base import HealthResult

        mocked_ok = HealthResult(status=HealthStatus.OK, message="mock ok")
        with patch.object(type(self.reg.get("realtime_quote")), "_check", new=AsyncMock(return_value=mocked_ok)):
            resp = self.client.patch(
                "/api/v1/datasource/realtime_quote",
                json={"enabled": False, "ttl": 45},
            )
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["code"], 200)
            self.assertFalse(body["data"]["enabled"])
            self.assertEqual(body["data"]["effective_ttl"], 45)
            self.assertEqual(body["data"]["health"]["status"], HealthStatus.DISABLED.value)

            # 停用状态下不允许预览
            prev_resp = self.client.get("/api/v1/datasource/realtime_quote/preview")
            self.assertEqual(prev_resp.json()["code"], 400)

            # 持久化到 SystemConfig
            saved = json.loads(self.fake_db.store["DATASOURCE_OVERRIDES"].value)
            self.assertEqual(saved["realtime_quote"], {"enabled": False, "ttl": 45})

            # 重新启用并恢复默认 TTL
            r2 = self.client.patch(
                "/api/v1/datasource/realtime_quote",
                json={"enabled": True, "reset_ttl": True},
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.json()["data"]
            self.assertTrue(d2["enabled"])
            self.assertEqual(d2["effective_ttl"], d2["default_ttl"])
            self.assertEqual(d2["health"]["status"], HealthStatus.OK.value)

    def test_patch_unknown_source_returns_404_code(self):
        resp = self.client.patch("/api/v1/datasource/nonexistent_src", json={"enabled": False})
        self.assertEqual(resp.json()["code"], 404)


class InstitutionAndScheduleHealthTest(unittest.IsolatedAsyncioTestCase):
    async def test_institution_source_uses_quarterly_holdings_as_primary(self):
        src = InstitutionSource()
        db = MagicMock()
        recent_period = date.today()
        # execute 依次返回 latest_nb=None, latest_period=recent_period, nb_count=0, inst_count=5200
        db.execute = AsyncMock(side_effect=[
            SimpleNamespace(scalar=lambda: None),
            SimpleNamespace(scalar=lambda: recent_period),
            SimpleNamespace(scalar=lambda: 0),
            SimpleNamespace(scalar=lambda: 5200),
        ])
        res = await src._check(db)
        self.assertEqual(res.status, HealthStatus.OK)
        self.assertIn("机构季报持仓", res.message)
        self.assertEqual(res.extra["institution_rows"], 5200)

    def test_celery_schedule_has_no_northbound_and_no_duplicate_tasks(self):
        from app.tasks.celery_app import celery_app

        self.assertNotIn("sync-northbound-daily", celery_app.conf.beat_schedule)
        self.assertIn("sync-hsgt-flow-daily", celery_app.conf.beat_schedule)

        src_path = Path(__file__).resolve().parents[1] / "app" / "tasks" / "institution_tasks.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        fn_names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(len(fn_names), len(set(fn_names)), f"存在重复函数定义: {fn_names}")


class TushareSyncHardeningTest(unittest.IsolatedAsyncioTestCase):
    async def test_write_sync_log_recovers_from_aborted_transaction(self):
        from app.services.tushare_service import TushareService

        svc = TushareService()
        db = MagicMock()
        db.rollback = AsyncMock()
        # 首次 commit 抛异常，第二次成功
        db.commit = AsyncMock(side_effect=[RuntimeError("InFailedSQLTransactionError"), None])
        db.add = MagicMock()

        await svc.write_sync_log(db, "sync_daily_all", "failed", message="boom")
        self.assertEqual(db.commit.await_count, 2)
        self.assertGreaterEqual(db.rollback.await_count, 2)

    async def test_trading_days_or_weekdays_filters_holidays_and_weekends(self):
        from app.services.tushare_service import TushareService

        svc = TushareService()
        db = MagicMock()
        # 2026-12-18 (Fri) open=1, 2026-12-19 (Sat) open=0, 2026-12-20 (Sun) open=0, 2026-12-21 (Mon) unrecorded weekday
        db.execute = AsyncMock(return_value=SimpleNamespace(
            all=lambda: [
                (date(2026, 12, 18), 1),
                (date(2026, 12, 19), 0),
                (date(2026, 12, 20), 0),
            ]
        ))
        days = await svc.trading_days_or_weekdays(db, date(2026, 12, 18), date(2026, 12, 21))
        self.assertEqual(days, [date(2026, 12, 18), date(2026, 12, 21)])

    async def test_sync_daily_offloads_to_thread_and_upserts(self):
        from app.services.tushare_service import TushareService

        svc = TushareService()
        db = MagicMock()
        sample_df = pd.DataFrame([{"ts_code": "000001.SZ", "trade_date": "20261218", "close": 11.2}])
        with (
            patch.object(svc, "fetch_daily", return_value=sample_df) as m_fetch,
            patch("app.services.tushare_service.upsert_model", new=AsyncMock(return_value=1)) as m_up,
        ):
            cnt = await svc.sync_daily(db, trade_date="20261218")
        self.assertEqual(cnt, 1)
        m_fetch.assert_called_once()
        self.assertTrue(m_up.await_args.kwargs.get("update"))


class CircuitBreakerAndDualTtlTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        get_cache().invalidate_prefix("test_a3:")
        from app.services.datasource import get_circuit_breaker
        get_circuit_breaker().reset()

    async def test_soft_hard_ttl_stale_fallback_and_hard_expiry(self):
        import asyncio
        cache = get_cache()
        calls = 0

        async def _ok_fn():
            nonlocal calls
            calls += 1
            return {"price": 12.34}

        data, meta = await cache.cached_with_meta(
            "test_a3:quote", ttl=0.05, fn=_ok_fn, max_age=0.25, source="82.push2.eastmoney.com",
        )
        self.assertEqual(data["price"], 12.34)
        self.assertFalse(meta["is_stale"])
        self.assertEqual(meta["provenance"], "82.push2.eastmoney.com")

        # 超过软 TTL(0.05s) 且未超硬 TTL(0.25s) 时，若上游失败则返回旧数据并明确标 is_stale=True
        await asyncio.sleep(0.07)

        async def _fail_fn():
            raise RuntimeError("upstream timeout")

        stale_data, stale_meta = await cache.cached_with_meta(
            "test_a3:quote", ttl=0.05, fn=_fail_fn, max_age=0.25, source="82.push2.eastmoney.com",
        )
        self.assertEqual(stale_data["price"], 12.34)
        self.assertTrue(stale_meta["is_stale"])
        self.assertEqual(stale_meta["cache_state"], "stale_fallback")
        self.assertEqual(stale_meta["provenance"], "82.push2.eastmoney.com")

        # 超过硬 TTL(0.25s) 后，即使仍在退避窗口也拒绝返回过期数据
        await asyncio.sleep(0.22)
        with self.assertRaises(Exception):
            await cache.cached_with_meta(
                "test_a3:quote", ttl=0.05, fn=_fail_fn, max_age=0.25, source="82.push2.eastmoney.com",
            )
        self.assertGreaterEqual(cache.stats.hard_expired, 1)

    async def test_scoped_half_open_circuit_breaker_allows_single_probe(self):
        import asyncio
        from app.services.datasource import CircuitOpenError, ScopedCircuitBreaker

        br = ScopedCircuitBreaker()
        key = "82.push2.eastmoney.com:em_push2"
        # 1) 失败一次进入 OPEN 退避窗口 -> 直接快速失败
        br.record_failure(key)
        with self.assertRaises(CircuitOpenError):
            br.acquire(key)

        # 2) 模拟冷却时间到期 -> 进入 HALF_OPEN，仅放行 1 个探测请求，第 2 个并发立即拒之门外
        br._states[key].opened_at -= 10.0
        is_probe_1 = br.acquire(key)
        self.assertTrue(is_probe_1)
        self.assertEqual(br.snapshot()[key]["state"], "probing")
        with self.assertRaises(CircuitOpenError):
            br.acquire(key)

        # 3) 探测成功 -> 恢复 CLOSED 状态
        br.record_success(key)
        self.assertNotIn(key, br.snapshot())
        self.assertFalse(br.acquire(key))

    async def test_em_get_json_with_meta_failover_and_provenance(self):
        from app.services.cockpit_feeds import common
        from app.services.datasource import get_circuit_breaker

        get_circuit_breaker().reset()

        async def _handler(request: httpx.Request) -> httpx.Response:
            if "82.push2.eastmoney.com" in str(request.url):
                raise httpx.ConnectError("node 1 down", request=request)
            return httpx.Response(200, json={"data": {"diff": [{"f14": "半导体"}]}})

        client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        with (
            patch.object(fetcher, "get_shared_client", return_value=client),
            patch.object(fetcher, "_curl_fetch_bytes", new=AsyncMock(side_effect=RuntimeError("curl node 1 down"))),
        ):
            res = await common._em_get_json_with_meta("/api/qt/clist/get", scope="em_test")
        await client.aclose()

        self.assertEqual(res["data"]["data"]["diff"][0]["f14"], "半导体")
        self.assertEqual(res["provenance"], "push2delay.eastmoney.com")
        self.assertFalse(res["is_stale"])
        self.assertIn("82.push2.eastmoney.com:em_test", get_circuit_breaker().snapshot())


if __name__ == "__main__":
    unittest.main()
