"""自定义大模型配置、连通性测试与 AI 助手多轮对话测试。"""
import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.config import SystemConfig
from app.routers.auth import current_user, superuser_required


class _FakeConfigSession:
    def __init__(self):
        self.rows: dict[str, SystemConfig] = {}

    async def execute(self, stmt, *args, **kwargs):
        row = self.rows.get("LLM_CONFIG")
        return SimpleNamespace(
            scalar_one_or_none=lambda: row,
            scalars=lambda: SimpleNamespace(all=lambda: []),
        )

    def add(self, obj):
        if isinstance(obj, SystemConfig):
            self.rows[obj.key] = obj

    async def flush(self):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        pass


class CustomLlmApiTest(unittest.TestCase):
    def setUp(self):
        self.fake_db = _FakeConfigSession()

        async def _override_db():
            yield self.fake_db

        self.super_user = SimpleNamespace(
            id=1, username="zetaiota", is_active=True, is_superuser=True,
            roles=[SimpleNamespace(code="R_SUPER")],
        )
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[current_user] = lambda: self.super_user
        app.dependency_overrides[superuser_required] = lambda: self.super_user
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_upsert_list_and_delete_custom_model(self):
        fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("app.core.security.socket.getaddrinfo", return_value=fake_dns):
            resp = self.client.post(
                "/api/config/llm/custom-models",
                json={
                    "vendor": "custom",
                    "name": "我的 R1",
                    "model": "deepseek-reasoner",
                    "baseUrl": "https://api.example.com/v1/chat/completions",
                    "apiKey": "sk-secret-123456",
                    "supportsTools": True,
                    "thinkingMode": True,
                    "maxTokens": 4096,
                    "setActive": True,
                },
            )
        self.assertEqual(resp.status_code, 200)
        created = resp.json()["data"]
        cid = created["id"]
        self.assertTrue(cid.startswith("custom_"))
        self.assertEqual(created["baseUrl"], "https://api.example.com/v1")
        self.assertTrue(created["thinkingMode"])
        self.assertTrue(created["isActive"])

        # providers 列表绝不泄露 apiKey，且返回丰富元信息
        prov_resp = self.client.get("/api/config/llm/providers")
        items = prov_resp.json()["data"]
        self.assertEqual(len(items), 1)
        self.assertNotIn("apiKey", items[0])
        self.assertEqual(items[0]["name"], "我的 R1")
        self.assertTrue(items[0]["thinkingMode"])

        # 持久化库里密钥已加密，不是明文
        stored = json.loads(self.fake_db.rows["LLM_CONFIG"].value)
        self.assertNotEqual(stored["configs"][cid]["apiKey"], "sk-secret-123456")

        # 删除自定义模型
        del_resp = self.client.delete(f"/api/config/llm/custom-models/{cid}")
        self.assertEqual(del_resp.json()["code"], 200)
        self.assertEqual(self.client.get("/api/config/llm/providers").json()["data"], [])

    def test_test_llm_connection_falls_back_to_chat_endpoint(self):
        async def _handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/models"):
                return httpx.Response(404, text="not supported")
            return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})

        fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        mock_client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        with (
            patch("app.core.security.socket.getaddrinfo", return_value=fake_dns),
            patch("app.routers.config_api.httpx.AsyncClient", return_value=mock_client),
        ):
            r = self.client.post(
                "/api/config/llm/test",
                json={
                    "provider": "custom",
                    "apiKey": "sk-test",
                    "baseUrl": "https://api.example.com/v1/chat/completions",
                    "model": "gpt-4o",
                },
            )
        self.assertTrue(r.json()["data"]["success"])
        self.assertIn("对话端点", r.json()["data"]["message"])

    def test_custom_model_blocks_loopback_ssrf(self):
        r = self.client.post(
            "/api/config/llm/custom-models",
            json={
                "vendor": "custom",
                "baseUrl": "http://127.0.0.1:11434/v1",
                "apiKey": "sk-local",
                "model": "qwen2.5",
            },
        )
        self.assertEqual(r.status_code, 400)

    def test_custom_model_requires_superuser(self):
        app.dependency_overrides.pop(superuser_required, None)
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(
            id=9, username="viewer", is_active=True, is_superuser=False,
            roles=[SimpleNamespace(code="R_VIEWER")],
        )
        r = self.client.post(
            "/api/config/llm/custom-models",
            json={"baseUrl": "https://api.example.com/v1", "apiKey": "k", "model": "m"},
        )
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
