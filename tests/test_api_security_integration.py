"""FastAPI 路由级安全与权限集成测试（无需外部 PostgreSQL/Redis）。"""
import unittest
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.routers.auth import current_user


class _DummySession:
    async def execute(self, *args, **kwargs):
        raise AssertionError("DB should not be queried when blocked by auth/validation")

    async def commit(self):
        pass

    async def rollback(self):
        pass


async def _override_get_db():
    yield _DummySession()


def _viewer_user():
    return SimpleNamespace(
        id=99,
        username="viewer_test",
        is_active=True,
        is_superuser=False,
        password_hash="",
        roles=[SimpleNamespace(code="R_VIEWER")],
    )


class ApiSecurityIntegrationTest(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_unauthenticated_protected_routes_return_401(self):
        endpoints = [
            ("GET", "/api/v1/market/moneyflow"),
            ("GET", "/api/v1/backtest/strategies"),
            ("GET", "/api/v1/institution/northbound"),
            ("GET", "/api/v1/data/sync-logs"),
            ("POST", "/api/v1/tasks/sync/stock-basic"),
            ("GET", "/api/config/llm"),
            ("GET", "/api/config/storage"),
            ("GET", "/api/config/other"),
        ]
        for method, path in endpoints:
            resp = self.client.request(method, path)
            self.assertEqual(resp.status_code, 401, msg=f"{method} {path} should require auth")

    def test_viewer_cannot_access_superuser_endpoints_403(self):
        app.dependency_overrides[current_user] = _viewer_user
        admin_endpoints = [
            ("GET", "/api/config/llm"),
            ("GET", "/api/config/storage"),
            ("GET", "/api/config/other"),
            ("POST", "/api/v1/tasks/sync/stock-basic"),
        ]
        for method, path in admin_endpoints:
            resp = self.client.request(method, path)
            self.assertEqual(resp.status_code, 403, msg=f"{method} {path} should forbid non-superuser")

    def test_northbound_rejects_sqli_market_param_422(self):
        app.dependency_overrides[current_user] = _viewer_user
        resp = self.client.get("/api/v1/institution/northbound", params={"market": "SH' OR '1'='1"})
        self.assertEqual(resp.status_code, 422)

    def test_attachment_and_avatar_block_html_and_svg_400(self):
        app.dependency_overrides[current_user] = _viewer_user

        resp_html = self.client.post(
            "/api/attachment/upload",
            files={"file": ("xss.html", b"<script>alert(1)</script>", "text/html")},
        )
        self.assertEqual(resp_html.status_code, 400)

        resp_svg = self.client.post(
            "/api/attachment/upload",
            files={"file": ("xss.svg", b"<svg onload=alert(1)/>", "image/svg+xml")},
        )
        self.assertEqual(resp_svg.status_code, 400)

        resp_avatar_svg = self.client.post(
            "/api/user/avatar",
            files={"file": ("avatar.svg", b"<svg onload=alert(1)/>", "image/svg+xml")},
        )
        self.assertEqual(resp_avatar_svg.status_code, 400)

    def test_change_password_rejects_short_password_400(self):
        app.dependency_overrides[current_user] = _viewer_user
        resp = self.client.post(
            "/api/user/change-password",
            json={"old_password": "oldpassword", "new_password": "123"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_static_uploads_include_security_headers(self):
        resp = self.client.get("/static/uploads/nonexistent_probe.txt")
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("sandbox", resp.headers.get("content-security-policy", ""))

    def test_request_id_header_generated_and_propagated(self):
        r1 = self.client.get("/health")
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(len(r1.headers.get("x-request-id", "")) >= 8)

        r2 = self.client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
        self.assertEqual(r2.headers.get("x-request-id"), "trace-abc-123")

    def test_readiness_probe_healthy_and_degraded(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        class _OkSessionCtx:
            async def __aenter__(self):
                s = AsyncMock()
                s.execute.return_value = MagicMock()
                return s

            async def __aexit__(self, *args):
                return False

        fake_redis = AsyncMock()
        fake_redis.ping.return_value = True

        with patch("app.main.AsyncSessionLocal", return_value=_OkSessionCtx()), patch(
            "app.services.cache_service.get_redis", return_value=fake_redis
        ):
            r_ok = self.client.get("/ready")
            self.assertEqual(r_ok.status_code, 200)
            body = r_ok.json()
            self.assertEqual(body["status"], "ready")
            self.assertEqual(body["checks"], {"postgres": "ok", "redis": "ok"})

        fake_redis_bad = AsyncMock()
        fake_redis_bad.ping.side_effect = ConnectionError("redis down")
        with patch("app.main.AsyncSessionLocal", return_value=_OkSessionCtx()), patch(
            "app.services.cache_service.get_redis", return_value=fake_redis_bad
        ):
            r_deg = self.client.get("/ready")
            self.assertEqual(r_deg.status_code, 503)
            self.assertEqual(r_deg.json()["status"], "degraded")
            self.assertIn("error", r_deg.json()["checks"]["redis"])


if __name__ == "__main__":
    unittest.main()
