"""配置中心（模型/策略/风控）与数据中心（财务/质量检查）升级回归测试。"""
import asyncio
import json
import socket
import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.models.config import SystemConfig
from app.routers.auth import current_user, superuser_required
from app.services import inspection_service as ins
from app.services.llm_config import load_llm_config
from app.services.system_rules import load_risk_config, load_strategy_config


class _KVConfigSession:
    """按 SystemConfig.key 精确读写的轻量假异步会话（模拟单条 SystemConfig 查询与写入）。"""

    def __init__(self):
        self.rows: dict[str, SystemConfig] = {}

    async def execute(self, stmt, *args, **kwargs):
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        matched = None
        for key, row in self.rows.items():
            if f"'{key}'" in compiled:
                matched = row
                break
        return SimpleNamespace(
            scalar_one_or_none=lambda: matched,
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


class ConfigUpgradeApiTest(unittest.TestCase):
    def setUp(self):
        self.fake_db = _KVConfigSession()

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

    def test_save_llm_config_preserves_custom_models_and_role_routing(self):
        fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("app.core.security.socket.getaddrinfo", return_value=fake_dns):
            create_resp = self.client.post(
                "/api/config/llm/custom-models",
                json={
                    "vendor": "custom",
                    "name": "私有快模型",
                    "model": "qwen3-fast",
                    "baseUrl": "https://api.example.com/v1",
                    "apiKey": "sk-custom-key",
                    "setActive": False,
                },
            )
            self.assertEqual(create_resp.status_code, 200)
            cid = create_resp.json()["data"]["id"]

            # 保存预设服务商配置与 roleModels（故意不传 custom_*）
            save_resp = self.client.put(
                "/api/config/llm",
                json={
                    "active": "deepseek",
                    "configs": {
                        "deepseek": {
                            "apiKey": "sk-ds-main",
                            "baseUrl": "https://api.deepseek.com/v1",
                            "model": "deepseek-chat",
                            "maxTokens": 8192,
                        }
                    },
                    "globalParams": {"temperature": 0.5, "maxTokens": 4096, "systemPrompt": "quant"},
                    "roleModels": {"chat": "deepseek", "fast": cid},
                },
            )
        self.assertEqual(save_resp.status_code, 200)

        get_resp = self.client.get("/api/config/llm")
        data = get_resp.json()["data"]
        self.assertIn(cid, data["configs"])
        self.assertEqual(data["roleModels"]["fast"], cid)

        # 验证 load_llm_config 按 role="fast" 路由到 custom 模型
        fast_cfg = asyncio.run(load_llm_config(self.fake_db, role="fast"))
        self.assertIsNotNone(fast_cfg)
        self.assertEqual(fast_cfg.provider, cid)
        self.assertEqual(fast_cfg.model, "qwen3-fast")

    def test_fetch_models_and_verify_chat_latency(self):
        fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

        async def _handler(request: httpx.Request):
            if request.url.path.endswith("/models"):
                return httpx.Response(200, json={"data": [{"id": "deepseek-reasoner"}, {"id": "deepseek-chat"}]})
            return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

        transport = httpx.MockTransport(_handler)
        real_client = httpx.AsyncClient
        with (
            patch("app.core.security.socket.getaddrinfo", return_value=fake_dns),
            patch("app.routers.config_api.httpx.AsyncClient", lambda **kw: real_client(transport=transport, **kw)),
        ):
            fetch_resp = self.client.post(
                "/api/config/llm/fetch-models",
                json={"provider": "deepseek", "apiKey": "sk-test", "baseUrl": "https://api.deepseek.com/v1"},
            )
            test_resp = self.client.post(
                "/api/config/llm/test",
                json={
                    "provider": "deepseek",
                    "apiKey": "sk-test",
                    "baseUrl": "https://api.deepseek.com/v1",
                    "model": "deepseek-chat",
                    "verifyChat": True,
                },
            )

        self.assertEqual(fetch_resp.status_code, 200)
        self.assertEqual(fetch_resp.json()["data"]["models"], ["deepseek-chat", "deepseek-reasoner"])
        self.assertEqual(test_resp.status_code, 200)
        tdata = test_resp.json()["data"]
        self.assertTrue(tdata["success"])
        self.assertIn("latencyMs", tdata)
        self.assertIn("deepseek-chat", tdata["message"])

    def test_strategy_and_risk_config_roundtrip_and_validation(self):
        # 默认读取
        s_def = self.client.get("/api/config/strategy")
        self.assertEqual(s_def.status_code, 200)
        self.assertEqual(s_def.json()["data"]["adjust_mode"], "qfq")

        # 非法策略参数应被 400 拒绝
        bad_s = self.client.put("/api/config/strategy", json={"adjust_mode": "hfq"})
        self.assertEqual(bad_s.status_code, 400)

        # 保存新策略配置
        ok_s = self.client.put(
            "/api/config/strategy",
            json={
                "adjust_mode": "qfq",
                "fill_mode": "close",
                "initial_capital": 500_000,
                "commission_rate": 0.0003,
                "min_commission": 5.0,
                "stamp_duty_rate": 0.0005,
                "transfer_fee_rate": 0.00001,
                "slippage": 0.002,
                "min_trades": 40,
                "min_t_stat": 2.2,
                "min_sharpe": 1.0,
                "max_drawdown_limit": 0.2,
                "oos_ratio": 0.25,
                "fractal_left": 4,
                "fractal_right": 2,
                "ai_max_rounds": 5,
            },
        )
        self.assertEqual(ok_s.status_code, 200)
        loaded_s = asyncio.run(load_strategy_config(self.fake_db))
        self.assertEqual(loaded_s["fill_mode"], "close")
        self.assertEqual(loaded_s["initial_capital"], 500_000)

        # 风控默认读取 & 非法校验
        r_def = self.client.get("/api/config/risk")
        self.assertEqual(r_def.status_code, 200)
        self.assertIn("steady", r_def.json()["data"]["presets"])

        bad_r = self.client.put("/api/config/risk", json={"default_profile": "yolo"})
        self.assertEqual(bad_r.status_code, 400)

        ok_r = self.client.put(
            "/api/config/risk",
            json={
                "default_profile": "steady",
                "risk_budget_pct": 0.6,
                "default_stop_loss_pct": 5.0,
                "min_space_risk_ratio": 2.0,
                "max_chase_premium_pct": 3.0,
                "veto_gap_open_fade": True,
                "veto_limit_or_halt": True,
                "veto_event_risk": True,
                "halve_in_downturn": True,
                "max_single_pct": 18.0,
                "max_top3_pct": 45.0,
                "min_cash_pct": 35.0,
                "theme_limit_pct": 35.0,
                "max_high_risk_pct": 20.0,
                "max_short_term_pct": 20.0,
                "max_stop_risk_pct": 4.5,
                "high_vol_threshold": 55.0,
                "high_corr_threshold": 0.65,
                "deep_loss_threshold": -15.0,
                "daily_drawdown_warn_pct": 2.0,
                "total_drawdown_halt_pct": 12.0,
                "quiet_hours_enabled": True,
                "quiet_start": "23:00",
                "quiet_end": "08:30",
                "urgent_bypass_quiet": True,
            },
        )
        self.assertEqual(ok_r.status_code, 200)
        loaded_r = asyncio.run(load_risk_config(self.fake_db))
        self.assertEqual(loaded_r["default_profile"], "steady")
        self.assertEqual(loaded_r["max_single_pct"], 18.0)

    def test_inspection_score_respects_custom_rules(self):
        holdings = [
            {
                "ts_code": "000001.SZ",
                "name": "平安银行",
                "close": 10.0,
                "shares": 3500,
                "cost_price": 10.0,
                "vol_pct": 25.0,
                "drawdown_pct": -3.0,
                "signals": {},
                "grade": "无信号",
                "rating": None,
                "rating_date": None,
                "theme": "银行",
                "returns": [(i, 0.005 * ((i % 5) - 2)) for i in range(25)],
                "short_term": False,
            },
            {
                "ts_code": "600519.SH",
                "name": "贵州茅台",
                "close": 10.0,
                "shares": 2500,
                "cost_price": 10.0,
                "vol_pct": 25.0,
                "drawdown_pct": -3.0,
                "signals": {},
                "grade": "无信号",
                "rating": None,
                "rating_date": None,
                "theme": "白酒",
                "returns": [(i, -0.004 * ((i % 5) - 2)) for i in range(25)],
                "short_term": False,
            },
        ]
        default_res = ins.score(holdings, "balanced", cash_amount=40_000)
        tight_res = ins.score(
            holdings,
            "balanced",
            cash_amount=40_000,
            custom_rules={"max_single": 20.0, "max_top3": 50.0},
        )
        # 单只权重 35% 在默认 balanced (30%) 仅轻扣，收紧到 20% 后集中度扣分更明显
        self.assertLess(tight_res["scores"]["diversification"], default_res["scores"]["diversification"])


class _FinancialMockSession:
    def __init__(self):
        self._step = 0
        self._results = [
            SimpleNamespace(scalar_one_or_none=lambda: SimpleNamespace(
                ts_code="000001.SZ", name="平安银行", industry="银行", market="主板", area="深圳", list_date="19910403"
            )),
            SimpleNamespace(scalar_one_or_none=lambda: SimpleNamespace(
                trade_date=date(2026, 12, 25), close=Decimal("11.25"), turnover_rate=Decimal("0.85"),
                turnover_rate_f=Decimal("1.10"), volume_ratio=Decimal("1.05"), pe=Decimal("5.20"),
                pe_ttm=Decimal("5.10"), pb=Decimal("0.55"), ps=Decimal("1.40"), ps_ttm=Decimal("1.35"),
                dv_ratio=Decimal("5.10"), dv_ttm=Decimal("5.20"), total_mv=Decimal("21800000"), circ_mv=Decimal("21700000"),
            )),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [SimpleNamespace(
                end_date=date(2026, 9, 30), ann_date=date(2026, 10, 20), eps=Decimal("1.95"), bps=Decimal("20.10"),
                roe=Decimal("9.8"), roe_waa=Decimal("9.9"), roe_dt=Decimal("9.5"), roe_yearly=Decimal("12.8"),
                grossprofit_margin=None, netprofit_margin=Decimal("31.2"), debt_to_assets=Decimal("91.5"),
                current_ratio=None, quick_ratio=None, netprofit_yoy=Decimal("1.8"), dt_netprofit_yoy=Decimal("1.5"),
                or_yoy=Decimal("-2.1"), tr_yoy=Decimal("-2.1"), q_sales_yoy=Decimal("-1.5"),
                profit_dedt=Decimal("38000000000"), ocfps=Decimal("2.1"), ebit=None, arturn=None, invturn=None,
            )])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
        ]

    async def execute(self, stmt, *args, **kwargs):
        res = self._results[self._step]
        self._step += 1
        return res


class MarketFinancialApiTest(unittest.TestCase):
    def setUp(self):
        self.user = SimpleNamespace(id=1, username="zetaiota", is_active=True, is_superuser=True)
        app.dependency_overrides[current_user] = lambda: self.user
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_get_financial_endpoint_returns_valuation_and_tables(self):
        mock_db = _FinancialMockSession()

        async def _override_db():
            yield mock_db

        app.dependency_overrides[get_db] = _override_db
        resp = self.client.get("/api/v1/market/financial/000001.SZ")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()["data"]
        self.assertEqual(body["ts_code"], "000001.SZ")
        self.assertEqual(body["basic"]["name"], "平安银行")
        self.assertEqual(body["daily_basic"]["pe_ttm"], 5.1)
        self.assertEqual(len(body["fina_indicators"]), 1)
        self.assertEqual(body["fina_indicators"][0]["eps"], 1.95)


class ConfigWiringRegressionTest(unittest.TestCase):
    def test_get_storage_async_reads_db_inside_running_event_loop(self):
        from app.core.security import encrypt_field
        from app.services.storage.factory import get_storage_async

        rows = [
            SystemConfig(key="STORAGE_BACKEND", value="aliyun_oss", group="storage"),
            SystemConfig(key="ALIYUN_OSS_ACCESS_KEY_ID", value="ak_db", group="storage"),
            SystemConfig(key="ALIYUN_OSS_ACCESS_KEY_SECRET", value=encrypt_field("sk_db"), group="storage"),
            SystemConfig(key="ALIYUN_OSS_BUCKET_NAME", value="my-bucket", group="storage"),
            SystemConfig(key="ALIYUN_OSS_ENDPOINT", value="oss-cn-shanghai.aliyuncs.com", group="storage"),
            SystemConfig(key="ALIYUN_OSS_PREFIX", value="reports", group="storage"),
        ]

        class _StorageDb:
            async def execute(self, stmt, *args, **kwargs):
                return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

        captured: dict = {}

        class _FakeAliyun:
            def __init__(self, **kw):
                captured.update(kw)

        async def _run():
            with patch("app.services.storage.aliyun_oss.AliyunOSSStorage", _FakeAliyun):
                await get_storage_async(_StorageDb())

        asyncio.run(_run())
        self.assertEqual(captured["access_key_id"], "ak_db")
        self.assertEqual(captured["access_key_secret"], "sk_db")
        self.assertEqual(captured["bucket_name"], "my-bucket")
        self.assertEqual(captured["prefix"], "reports")

    def test_notify_dispatch_respects_risk_config_quiet_hours_and_bypass_flag(self):
        from app.services import notify_service as ns

        notify_row = SystemConfig(
            key="NOTIFY_CONFIG",
            value=json.dumps({
                "feishu": {"webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/abc", "secret": ""},
                "events": {"inspection": True},
                "quiet_hours": {"enabled": False, "start": "23:00", "end": "08:30"},
            }),
            group="notify",
        )
        risk_row = SystemConfig(
            key="RISK_CONFIG",
            value=json.dumps({
                "quiet_hours_enabled": True,
                "quiet_start": "23:00",
                "quiet_end": "08:30",
                "urgent_bypass_quiet": False,
            }),
            group="risk",
        )

        class _QuietDb:
            def __init__(self):
                self.logs = []

            async def execute(self, stmt, *args, **kwargs):
                compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
                row = risk_row if "RISK_CONFIG" in compiled else notify_row
                return SimpleNamespace(scalar_one_or_none=lambda: row)

            def add(self, obj):
                self.logs.append(obj)

            async def commit(self):
                pass

        with patch("app.services.notify_service.in_quiet_hours", return_value=True):
            res = asyncio.run(ns.dispatch(_QuietDb(), "inspection", "标题", "正文", urgency="urgent"))
        self.assertEqual(res[0]["status"], "skipped")
        self.assertIn("静默时段", res[0]["error"])

    def test_inspection_score_uses_custom_vol_and_loss_thresholds(self):
        holdings = [
            {
                "ts_code": "000001.SZ",
                "name": "平安银行",
                "close": 9.0,
                "shares": 1000,
                "cost_price": 10.0,
                "vol_pct": 35.0,
                "drawdown_pct": -5.0,
                "signals": {},
                "grade": "无信号",
                "rating": None,
                "rating_date": None,
                "theme": "银行",
                "returns": [(i, 0.005 * ((i % 5) - 2)) for i in range(25)],
                "short_term": False,
            }
        ]
        default_res = ins.score(holdings, "balanced")
        self.assertFalse(default_res["holdings"][0]["high_risk"])

        strict_res = ins.score(
            holdings,
            "balanced",
            custom_rules={"high_vol_threshold": 30.0, "deep_loss_threshold": -8.0},
        )
        self.assertTrue(strict_res["holdings"][0]["high_risk"])
        self.assertTrue(any("波动率" in r for r in strict_res["holdings"][0]["risk_reasons"]))
        self.assertTrue(any("浮动亏损" in r for r in strict_res["holdings"][0]["risk_reasons"]))

    def test_rule_based_critique_uses_strategy_config_thresholds(self):
        from app.services.ai_strategy_service import rule_based_critique

        metrics = {"trade_count": 12, "t_stat": 2.1, "sharpe_ratio": 1.1, "max_drawdown": -18.0}
        # 默认阈值下（min_trades=8, t=2.0, dd=25%）通过；按更严 STRATEGY_CONFIG（min_trades=30, dd=15%）触发质疑
        loose = rule_based_critique(
            strategy_name="S", strategy_type="ma_cross", params={}, metrics=metrics, quality_report={}
        )
        strict = rule_based_critique(
            strategy_name="S", strategy_type="ma_cross", params={}, metrics=metrics, quality_report={},
            min_trades=30, min_t_stat=2.0, max_drawdown_pct=15.0,
        )
        self.assertEqual(loose["verdict"], "PASS")
        self.assertEqual(strict["verdict"], "REJECT")


class _MenuKVSession(_KVConfigSession):
    def __init__(self):
        super().__init__()
        self.deleted_keys: set[str] = set()

    async def execute(self, stmt, *args, **kwargs):
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        if "SELECT count(" in compiled:
            return SimpleNamespace(scalar_one=lambda: 0)
        matched = None
        for key, row in self.rows.items():
            if f"'{key}'" in compiled:
                matched = row
                break
        return SimpleNamespace(
            scalar_one_or_none=lambda: matched,
            scalars=lambda: SimpleNamespace(all=lambda: []),
        )

    async def delete(self, obj):
        if isinstance(obj, SystemConfig) and obj.key in self.rows:
            self.deleted_keys.add(obj.key)
            del self.rows[obj.key]


class RbacAndMenuApiTest(unittest.TestCase):
    def setUp(self):
        self.fake_db = _MenuKVSession()

        async def _override_db():
            yield self.fake_db

        app.dependency_overrides[get_db] = _override_db
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_viewer_blocked_from_backtest_sync_user_and_menu_mutations(self):
        viewer = SimpleNamespace(
            id=9,
            username="viewer_u",
            is_active=True,
            is_superuser=False,
            roles=[
                SimpleNamespace(
                    code="R_VIEWER",
                    is_active=True,
                    permissions=[SimpleNamespace(code="B_STOCK_READ", is_active=True, type="button")],
                )
            ],
        )
        app.dependency_overrides[current_user] = lambda: viewer

        r_strat = self.client.post(
            "/api/v1/backtest/strategies",
            json={"name": "s1", "strategy_type": "ma_cross", "params": {}},
        )
        self.assertEqual(r_strat.status_code, 403)

        r_sync = self.client.post("/api/v1/data/trigger/indicators")
        self.assertEqual(r_sync.status_code, 403)

        r_users = self.client.get("/api/user/list")
        self.assertEqual(r_users.status_code, 403)

        r_menus = self.client.put("/api/system/menus", json={"menus": []})
        self.assertEqual(r_menus.status_code, 403)

    def test_admin_with_user_manage_allowed_list_but_blocked_granting_r_super(self):
        admin_u = SimpleNamespace(
            id=2,
            username="admin_u",
            is_active=True,
            is_superuser=False,
            roles=[
                SimpleNamespace(
                    code="R_ADMIN",
                    is_active=True,
                    permissions=[SimpleNamespace(code="B_USER_MANAGE", is_active=True, type="button")],
                )
            ],
        )
        app.dependency_overrides[current_user] = lambda: admin_u

        r_list = self.client.get("/api/user/list")
        self.assertEqual(r_list.status_code, 200)

        r_esc = self.client.post(
            "/api/user/create",
            json={"userName": "new_super", "password": "123456", "roleIds": ["R_SUPER"], "isSuper": False},
        )
        self.assertEqual(r_esc.status_code, 403)

    def test_system_menus_crud_roundtrip_and_build_user_info(self):
        from app.services.auth_service import build_user_info

        super_u = SimpleNamespace(
            id=1,
            username="zetaiota",
            email="z@local",
            avatar=None,
            nickname="泰安管理员",
            is_active=True,
            is_superuser=True,
            roles=[
                SimpleNamespace(
                    code="R_SUPER",
                    is_active=True,
                    permissions=[SimpleNamespace(code="B_MENU_MANAGE", is_active=True, type="button")],
                )
            ],
        )
        app.dependency_overrides[current_user] = lambda: super_u

        r_empty = self.client.get("/api/system/menus")
        self.assertEqual(r_empty.status_code, 200)
        self.assertIsNone(r_empty.json()["data"])

        sample_menus = [{"path": "/dashboard", "name": "Dashboard", "meta": {"title": "工作台", "roles": ["R_SUPER"]}}]
        r_save = self.client.put("/api/system/menus", json={"menus": sample_menus})
        self.assertEqual(r_save.status_code, 200)

        r_get = self.client.get("/api/system/menus")
        self.assertEqual(r_get.json()["data"], sample_menus)

        r_del = self.client.delete("/api/system/menus")
        self.assertEqual(r_del.status_code, 200)
        self.assertIsNone(self.client.get("/api/system/menus").json()["data"])

        info = build_user_info(super_u)
        self.assertIn("*", info.buttons)
        self.assertIn("add", info.buttons)
        self.assertIn("B_MENU_MANAGE", info.buttons)

    def test_user_profile_serialization_password_guard_and_builtin_role_guard(self):
        from datetime import datetime
        from app.models.auth import LoginLog, Permission, Role, User, UserProfile
        from app.routers.system import _role_to_dict, _user_to_dict

        u = SimpleNamespace(
            id=10,
            username="alice",
            nickname="爱丽丝",
            email="a@local",
            avatar="",
            is_active=True,
            is_superuser=False,
            created_at=datetime(2026, 12, 1, 10, 0, 0),
            roles=[SimpleNamespace(code="R_NORMAL", name="普通用户")],
            profile=SimpleNamespace(mobile="13800138000", gender="女"),
        )
        ud = _user_to_dict(u)
        self.assertEqual(ud["userPhone"], "13800138000")
        self.assertEqual(ud["userGender"], "女")
        self.assertEqual(ud["roleNames"], ["普通用户"])

        r = SimpleNamespace(
            id=1,
            name="超级管理员",
            code="R_SUPER",
            description="desc",
            is_active=True,
            permissions=[SimpleNamespace(code="B_USER_MANAGE"), SimpleNamespace(code="B_ROLE_MANAGE")],
            created_at=datetime(2026, 12, 1, 10, 0, 0),
        )
        rd = _role_to_dict(r)
        self.assertEqual(rd["permCount"], 2)
        self.assertEqual(rd["permCodes"], ["B_USER_MANAGE", "B_ROLE_MANAGE"])

        super_u = SimpleNamespace(id=1, username="zetaiota", is_active=True, is_superuser=True, roles=[])
        app.dependency_overrides[current_user] = lambda: super_u

        # 短密码应返回 400
        r_short_pwd = self.client.post("/api/user/changePassword", json={"id": 10, "newPassword": "123"})
        self.assertEqual(r_short_pwd.status_code, 400)

        # 内置角色编码禁止修改
        class _RoleUpdateDb(_MenuKVSession):
            async def get(self, model, ident):
                if model is Role:
                    return Role(id=1, code="R_SUPER", name="超级管理员", is_active=True)
                return None

        async def _override_role_db():
            yield _RoleUpdateDb()

        app.dependency_overrides[get_db] = _override_role_db
        r_rename_builtin = self.client.put(
            "/api/role/update",
            json={"roleId": 1, "roleName": "超管", "roleCode": "R_HACKED", "enabled": True},
        )
        self.assertEqual(r_rename_builtin.status_code, 400)

        # 登录失败对已知用户记录 failed LoginLog
        added_logs: list = []

        class _FailLoginDb(_MenuKVSession):
            def add(self, obj):
                added_logs.append(obj)

        async def _override_login_db():
            yield _FailLoginDb()

        app.dependency_overrides[get_db] = _override_login_db
        fake_candidate = SimpleNamespace(id=7, username="bob")

        async def _fake_get_redis():
            class _FakeRedis:
                async def eval(self, *args, **kwargs):
                    return 1
            return _FakeRedis()

        with (
            patch("app.services.cache_service.get_redis", side_effect=_fake_get_redis),
            patch("app.routers.auth.authenticate", return_value=None),
            patch("app.routers.auth.get_user_by_username", return_value=fake_candidate),
        ):
            r_login = self.client.post("/api/auth/login", json={"userName": "bob", "password": "wrong"})
        self.assertEqual(r_login.status_code, 401)
        self.assertTrue(any(isinstance(x, LoginLog) and x.status == "failed" and x.user_id == 7 for x in added_logs))



