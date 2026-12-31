"""系统配置中心 API"""
import asyncio
import json
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.core.security import (
    decrypt_field,
    decrypt_field_or_plain,
    encrypt_field,
    validate_outbound_url,
)
from app.models.auth import User
from app.models.chat import AiChatSession, AiChatMessage
from app.models.config import SystemConfig
from app.routers.auth import current_user, superuser_required

router = APIRouter(tags=["配置中心"])

# 敏感字段掩码占位（保存时若原样返回则视为未修改）
_MASK = "********"

# 存储配置的所有 key
_STORAGE_KEYS = [
    "STORAGE_BACKEND",
    "ALIYUN_OSS_ACCESS_KEY_ID",
    "ALIYUN_OSS_ACCESS_KEY_SECRET",
    "ALIYUN_OSS_BUCKET_NAME",
    "ALIYUN_OSS_ENDPOINT",
    "ALIYUN_OSS_CDN_URL",
    "ALIYUN_OSS_PREFIX",
    "QINIU_ACCESS_KEY",
    "QINIU_SECRET_KEY",
    "QINIU_BUCKET_NAME",
    "QINIU_DOMAIN",
    "QINIU_PREFIX",
]


async def _get_config_map(db: AsyncSession) -> dict[str, str]:
    """从数据库读取配置，返回 key→value 字典"""
    rows = (
        await db.execute(select(SystemConfig).where(SystemConfig.group == "storage"))
    ).scalars().all()
    return {r.key: (r.value or "") for r in rows}


async def _set_config(db: AsyncSession, key: str, value: str) -> None:
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == key))).scalar_one_or_none()
    if row:
        row.value = value
    else:
        db.add(SystemConfig(key=key, value=value, group="storage"))


# ------------------------------------------------------------------ #
# 读取存储配置
# ------------------------------------------------------------------ #

@router.get("/api/config/storage", summary="读取存储配置")
async def get_storage_config(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    from app.core.config import settings

    db_map = await _get_config_map(db)

    def val(key: str) -> str:
        """DB 优先，fallback 到 env"""
        return db_map.get(key, getattr(settings, key, "") or "")

    def masked_secret(key: str) -> str:
        raw = decrypt_field_or_plain(val(key))
        return _MASK if raw else ""

    return ok({
        "storage_backend": val("STORAGE_BACKEND") or "local",
        "aliyun": {
            "access_key_id":     val("ALIYUN_OSS_ACCESS_KEY_ID"),
            "access_key_secret": masked_secret("ALIYUN_OSS_ACCESS_KEY_SECRET"),
            "bucket_name":       val("ALIYUN_OSS_BUCKET_NAME"),
            "endpoint":          val("ALIYUN_OSS_ENDPOINT") or "oss-cn-hangzhou.aliyuncs.com",
            "cdn_url":           val("ALIYUN_OSS_CDN_URL"),
            "prefix":            val("ALIYUN_OSS_PREFIX") or "uploads",
        },
        "qiniu": {
            "access_key":  val("QINIU_ACCESS_KEY"),
            "secret_key":  masked_secret("QINIU_SECRET_KEY"),
            "bucket_name": val("QINIU_BUCKET_NAME"),
            "domain":      val("QINIU_DOMAIN"),
            "prefix":      val("QINIU_PREFIX") or "uploads",
        },
    })


# ------------------------------------------------------------------ #
# 保存存储配置
# ------------------------------------------------------------------ #

class StorageConfigBody(BaseModel):
    storage_backend: str = "local"
    aliyun_access_key_id: str = ""
    aliyun_access_key_secret: str = ""
    aliyun_bucket_name: str = ""
    aliyun_endpoint: str = "oss-cn-hangzhou.aliyuncs.com"
    aliyun_cdn_url: str = ""
    aliyun_prefix: str = "uploads"
    qiniu_access_key: str = ""
    qiniu_secret_key: str = ""
    qiniu_bucket_name: str = ""
    qiniu_domain: str = ""
    qiniu_prefix: str = "uploads"


@router.put("/api/config/storage", summary="保存存储配置")
async def save_storage_config(
    body: StorageConfigBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    mapping = {
        "STORAGE_BACKEND":              body.storage_backend,
        "ALIYUN_OSS_ACCESS_KEY_ID":     body.aliyun_access_key_id,
        "ALIYUN_OSS_BUCKET_NAME":       body.aliyun_bucket_name,
        "ALIYUN_OSS_ENDPOINT":          body.aliyun_endpoint,
        "ALIYUN_OSS_CDN_URL":           body.aliyun_cdn_url,
        "ALIYUN_OSS_PREFIX":            body.aliyun_prefix,
        "QINIU_ACCESS_KEY":             body.qiniu_access_key,
        "QINIU_BUCKET_NAME":            body.qiniu_bucket_name,
        "QINIU_DOMAIN":                 body.qiniu_domain,
        "QINIU_PREFIX":                 body.qiniu_prefix,
    }
    for k, v in mapping.items():
        await _set_config(db, k, v)
    if body.aliyun_access_key_secret and body.aliyun_access_key_secret != _MASK:
        await _set_config(db, "ALIYUN_OSS_ACCESS_KEY_SECRET", encrypt_field(body.aliyun_access_key_secret))
    if body.qiniu_secret_key and body.qiniu_secret_key != _MASK:
        await _set_config(db, "QINIU_SECRET_KEY", encrypt_field(body.qiniu_secret_key))
    await db.commit()

    # 清除存储工厂缓存，使新配置立即生效
    from app.services.storage.factory import get_storage
    get_storage.cache_clear()

    return ok({"ok": True})


# ------------------------------------------------------------------ #
# 连接测试
# ------------------------------------------------------------------ #

class TestConnBody(BaseModel):
    backend: str  # aliyun_oss | qiniu


@router.post("/api/config/storage/test", summary="测试存储连接")
async def test_storage_connection(
    body: TestConnBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    db_map = await _get_config_map(db)
    from app.core.config import settings

    def val(key: str) -> str:
        return db_map.get(key, getattr(settings, key, "") or "")

    try:
        if body.backend == "aliyun_oss":
            import oss2
            endpoint_url = validate_outbound_url(f"https://{val('ALIYUN_OSS_ENDPOINT')}")
            secret = decrypt_field_or_plain(val("ALIYUN_OSS_ACCESS_KEY_SECRET"))
            auth = oss2.Auth(val("ALIYUN_OSS_ACCESS_KEY_ID"), secret)
            bucket = oss2.Bucket(auth, endpoint_url, val("ALIYUN_OSS_BUCKET_NAME"))
            await asyncio.to_thread(bucket.get_bucket_info)
            return ok({"success": True, "message": "阿里云 OSS 连接成功"})

        elif body.backend == "qiniu":
            from qiniu import Auth, BucketManager
            secret = decrypt_field_or_plain(val("QINIU_SECRET_KEY"))
            q = Auth(val("QINIU_ACCESS_KEY"), secret)
            mgr = BucketManager(q)
            ret, info = await asyncio.to_thread(mgr.stat, val("QINIU_BUCKET_NAME"), "probe_nonexist_key")
            if info.status_code in (200, 612):
                return ok({"success": True, "message": "七牛云连接成功"})
            raise RuntimeError(f"HTTP {info.status_code}")

        return ok({"success": False, "message": "不支持的后端类型"})

    except Exception as e:
        return ok({"success": False, "message": str(e)})


# ================================================================== #
# 大模型配置                                                            #
# ================================================================== #

_LLM_KEY   = "LLM_CONFIG"
_LLM_GROUP = "llm"


class _ProviderCfg(BaseModel):
    apiKey: str = ""
    model: str = ""
    baseUrl: str = ""
    name: str = ""
    vendor: str = ""
    isCustom: bool = False
    supportsTools: bool = True
    supportsVision: bool = False
    thinkingMode: bool = False
    customProtocol: bool = False
    maxInputTokens: int | None = None
    maxTokens: int | None = None


class _GlobalParams(BaseModel):
    temperature:  float = 0.7
    maxTokens:    int   = 2048
    systemPrompt: str   = ""


class LlmConfigBody(BaseModel):
    active:       str                       = "deepseek"
    configs:      dict[str, _ProviderCfg]   = {}
    globalParams: _GlobalParams             = _GlobalParams()
    roleModels:   dict[str, str]            = {}


async def _get_llm_row(db: AsyncSession) -> SystemConfig | None:
    return (
        await db.execute(select(SystemConfig).where(SystemConfig.key == _LLM_KEY))
    ).scalar_one_or_none()


@router.get("/api/config/llm", summary="读取大模型配置")
async def get_llm_config(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    row = await _get_llm_row(db)
    if not row or not row.value:
        return ok({"active": "deepseek", "configs": {}, "globalParams": {}})

    data = json.loads(row.value)
    data.setdefault("roleModels", {})
    for cfg in data.get("configs", {}).values():
        if cfg.get("apiKey"):
            has_key = bool(decrypt_field(cfg["apiKey"]))
            cfg["apiKey"] = _MASK if has_key else ""
    return ok(data)


@router.get("/api/config/llm/providers", summary="获取已配置的 LLM 提供商列表（供分析与 AI 助手选择模型）")
async def get_configured_providers(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    """返回已填写 API Key + 模型 + Base URL 的提供商与自定义模型（apiKey 绝不暴露）。"""
    row = await _get_llm_row(db)
    if not row or not row.value:
        return ok([])
    data = json.loads(row.value)
    active = data.get("active", "")
    configs_map = data.get("configs") or {}
    result = []
    for provider_id, cfg in configs_map.items():
        if cfg.get("apiKey") and cfg.get("model") and cfg.get("baseUrl"):
            result.append({
                "id": provider_id,
                "name": cfg.get("name") or "",
                "vendor": cfg.get("vendor") or "",
                "model": cfg["model"],
                "baseUrl": cfg["baseUrl"],
                "isActive": provider_id == active,
                "isCustom": bool(cfg.get("isCustom")) or provider_id.startswith("custom_"),
                "supportsTools": bool(cfg.get("supportsTools", True)),
                "supportsVision": bool(cfg.get("supportsVision", False)),
                "thinkingMode": bool(cfg.get("thinkingMode", False)),
                "customProtocol": bool(cfg.get("customProtocol", False)),
                "maxInputTokens": cfg.get("maxInputTokens"),
                "maxTokens": cfg.get("maxTokens"),
            })
    return ok(result)


@router.put("/api/config/llm", summary="保存大模型配置")
async def save_llm_config(
    body: LlmConfigBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    row = await _get_llm_row(db)
    existing_data = json.loads(row.value) if (row and row.value) else {}
    existing_configs = existing_data.get("configs", {})

    data = body.model_dump()
    for provider_id, cfg in data["configs"].items():
        if cfg.get("baseUrl"):
            try:
                cfg["baseUrl"] = validate_outbound_url(cfg["baseUrl"], allow_http=True)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        raw_key = cfg.get("apiKey") or ""
        if raw_key == _MASK:
            cfg["apiKey"] = existing_configs.get(provider_id, {}).get("apiKey", "")
        elif raw_key:
            cfg["apiKey"] = encrypt_field(raw_key)

    # 保留既有自定义模型（防止配置中心页仅提交预设服务商时误删通过 AI 助手添加的 custom_* 模型）
    for pid, old_cfg in existing_configs.items():
        if pid not in data["configs"] and (old_cfg.get("isCustom") or pid.startswith("custom_")):
            data["configs"][pid] = old_cfg

    value = json.dumps(data, ensure_ascii=False)
    if row:
        row.value = value
    else:
        db.add(SystemConfig(key=_LLM_KEY, value=value, group=_LLM_GROUP))
    await db.commit()
    return ok({"ok": True})


class LlmTestBody(BaseModel):
    provider: str = "custom"
    apiKey: str = ""
    baseUrl: str = ""
    model: str = ""
    verifyChat: bool = False


class LlmFetchModelsBody(BaseModel):
    provider: str = "custom"
    apiKey: str = ""
    baseUrl: str = ""


class CustomModelUpsertBody(BaseModel):
    id: str | None = None
    name: str = ""
    vendor: str = "custom"
    baseUrl: str
    apiKey: str = ""
    model: str
    supportsTools: bool = True
    supportsVision: bool = False
    thinkingMode: bool = False
    customProtocol: bool = False
    maxInputTokens: int | None = None
    maxTokens: int | None = None
    setActive: bool = True


def _normalize_chat_endpoint(base_url: str) -> tuple[str, str]:
    """给定 baseUrl（支持 .../v1 或 .../v1/chat/completions），返回 (base_root, chat_endpoint)。"""
    clean = (base_url or "").strip().rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean[: -len("/chat/completions")], clean
    return clean, f"{clean}/chat/completions"


@router.post("/api/config/llm/custom-models", summary="新增或更新自定义模型配置")
async def upsert_custom_model(
    body: CustomModelUpsertBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    import re
    import uuid

    row = await _get_llm_row(db)
    data = json.loads(row.value) if (row and row.value) else {"active": "deepseek", "configs": {}, "globalParams": {}}
    configs = data.setdefault("configs", {})

    model_name = body.model.strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="请填写模型名称")
    try:
        safe_url, _ = _normalize_chat_endpoint(validate_outbound_url(body.baseUrl.strip(), allow_http=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    provider_id = (body.id or "").strip()
    if not provider_id:
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", model_name).strip("-").lower()[:24] or "model"
        provider_id = f"custom_{slug}_{uuid.uuid4().hex[:6]}"

    existing_cfg = configs.get(provider_id, {})
    raw_key = (body.apiKey or "").strip()
    if raw_key == _MASK or not raw_key:
        enc_key = existing_cfg.get("apiKey", "")
    else:
        enc_key = encrypt_field(raw_key)

    if not enc_key:
        raise HTTPException(status_code=400, detail="请填写 API Key")

    display_name = (body.name or "").strip() or model_name
    configs[provider_id] = {
        "name": display_name,
        "vendor": (body.vendor or "custom").strip(),
        "model": model_name,
        "baseUrl": safe_url,
        "apiKey": enc_key,
        "isCustom": True,
        "supportsTools": body.supportsTools,
        "supportsVision": body.supportsVision,
        "thinkingMode": body.thinkingMode,
        "customProtocol": body.customProtocol,
        "maxInputTokens": body.maxInputTokens,
        "maxTokens": body.maxTokens,
    }
    if body.setActive:
        data["active"] = provider_id

    value = json.dumps(data, ensure_ascii=False)
    if row:
        row.value = value
    else:
        db.add(SystemConfig(key=_LLM_KEY, value=value, group=_LLM_GROUP))
    await db.commit()

    return ok({
        "id": provider_id,
        "name": display_name,
        "vendor": configs[provider_id]["vendor"],
        "model": model_name,
        "baseUrl": safe_url,
        "isActive": data.get("active") == provider_id,
        "isCustom": True,
        "supportsTools": body.supportsTools,
        "supportsVision": body.supportsVision,
        "thinkingMode": body.thinkingMode,
        "customProtocol": body.customProtocol,
        "maxInputTokens": body.maxInputTokens,
        "maxTokens": body.maxTokens,
    })


@router.delete("/api/config/llm/custom-models/{provider_id}", summary="删除自定义模型")
async def delete_custom_model(
    provider_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    row = await _get_llm_row(db)
    if not row or not row.value:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    data = json.loads(row.value)
    configs = data.get("configs") or {}
    target = configs.get(provider_id)
    if not target:
        raise HTTPException(status_code=404, detail="模型不存在")
    if not (target.get("isCustom") or provider_id.startswith("custom_")):
        raise HTTPException(status_code=400, detail="内置服务商请在模型配置中心修改，不可直接删除")

    del configs[provider_id]
    if data.get("active") == provider_id:
        data["active"] = next(iter(configs.keys()), "deepseek")
    row.value = json.dumps(data, ensure_ascii=False)
    await db.commit()
    return ok({"deleted": provider_id, "active": data.get("active")})


@router.post("/api/config/llm/fetch-models", summary="拉取服务商可用模型列表")
async def fetch_llm_models(
    body: LlmFetchModelsBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    row = await _get_llm_row(db)
    existing_cfg = (json.loads(row.value).get("configs", {}) if (row and row.value) else {}).get(body.provider, {})
    api_key = decrypt_field(existing_cfg.get("apiKey", "")) if (not body.apiKey or body.apiKey == _MASK) else body.apiKey
    base_url = (body.baseUrl or existing_cfg.get("baseUrl") or "").rstrip("/")

    if not api_key or not base_url:
        return ok({"success": False, "models": [], "message": "请先填写 API Key 和接口地址"})
    try:
        safe_base = validate_outbound_url(base_url, allow_http=True)
    except ValueError as exc:
        return ok({"success": False, "models": [], "message": str(exc)})

    base_root, _ = _normalize_chat_endpoint(safe_base)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{base_root}/models", headers={"Authorization": f"Bearer {api_key}"})
        if not resp.is_success:
            return ok({"success": False, "models": [], "message": f"接口返回 HTTP {resp.status_code}"})
        payload = resp.json()
        raw_items = payload.get("data") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
        models = sorted({
            str(item.get("id")).strip()
            for item in (raw_items or [])
            if isinstance(item, dict) and item.get("id")
        })
        return ok({"success": True, "models": models[:200], "message": f"已获取 {len(models)} 个模型"})
    except Exception as exc:
        return ok({"success": False, "models": [], "message": f"拉取失败：{str(exc)}"})


@router.post("/api/config/llm/test", summary="服务端测试大模型连通性")
async def test_llm_connection(
    body: LlmTestBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    import time

    row = await _get_llm_row(db)
    existing_cfg = (json.loads(row.value).get("configs", {}) if (row and row.value) else {}).get(body.provider, {})
    api_key = decrypt_field(existing_cfg.get("apiKey", "")) if (not body.apiKey or body.apiKey == _MASK) else body.apiKey
    base_url = (body.baseUrl or existing_cfg.get("baseUrl") or "").rstrip("/")
    model_name = (body.model or existing_cfg.get("model") or "").strip()

    if not api_key or not base_url:
        return ok({"success": False, "message": "请先填写 API Key 和 接口地址"})
    try:
        safe_base = validate_outbound_url(base_url, allow_http=True)
    except ValueError as exc:
        return ok({"success": False, "message": str(exc)})

    base_root, chat_endpoint = _normalize_chat_endpoint(safe_base)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if body.verifyChat and model_name:
                c_resp = await client.post(
                    chat_endpoint,
                    headers=headers,
                    json={"model": model_name, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 8},
                )
                ms = int((time.monotonic() - t0) * 1000)
                if c_resp.is_success:
                    return ok({"success": True, "latencyMs": ms, "message": f"对话端点连通性测试通过（{model_name}，{ms}ms）"})
                detail = c_resp.text[:160] if c_resp.text else f"HTTP {c_resp.status_code}"
                return ok({"success": False, "latencyMs": ms, "message": f"对话测试失败：HTTP {c_resp.status_code} {detail}"})

            resp = await client.get(f"{base_root}/models", headers={"Authorization": f"Bearer {api_key}"})
            if resp.is_success:
                ms = int((time.monotonic() - t0) * 1000)
                return ok({"success": True, "latencyMs": ms, "message": f"API 连通性测试通过（{ms}ms）"})
            # 部分兼容网关不开放 /models 但支持 /chat/completions
            if model_name and resp.status_code in (404, 405, 501):
                c_resp = await client.post(
                    chat_endpoint,
                    headers=headers,
                    json={"model": model_name, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 8},
                )
                ms = int((time.monotonic() - t0) * 1000)
                if c_resp.is_success:
                    return ok({"success": True, "latencyMs": ms, "message": f"对话端点连通性测试通过（{ms}ms）"})
                return ok({"success": False, "latencyMs": ms, "message": f"HTTP {c_resp.status_code}"})
        ms = int((time.monotonic() - t0) * 1000)
        return ok({"success": False, "latencyMs": ms, "message": f"HTTP {resp.status_code}"})
    except Exception as exc:
        return ok({"success": False, "message": f"连接异常：{str(exc)}"})


class LlmChatBody(BaseModel):
    message: str
    provider: str | None = None
    session_id: int | None = None
    context_ts_code: str | None = None


class ChatSessionCreateBody(BaseModel):
    title: str = "新对话"


async def _load_session_messages(db: AsyncSession, session_id: int, user_id: int) -> list[AiChatMessage]:
    rows = (
        await db.execute(
            select(AiChatMessage)
            .join(AiChatSession, AiChatSession.id == AiChatMessage.session_id)
            .where(AiChatMessage.session_id == session_id, AiChatSession.user_id == user_id)
            .order_by(AiChatMessage.created_at.asc(), AiChatMessage.id.asc())
        )
    ).scalars().all()
    return rows


async def _get_chat_session(db: AsyncSession, session_id: int, user_id: int) -> AiChatSession | None:
    return (
        await db.execute(
            select(AiChatSession).where(AiChatSession.id == session_id, AiChatSession.user_id == user_id)
        )
    ).scalar_one_or_none()


@router.get("/api/config/llm/chat/sessions", summary="读取聊天会话列表")
async def get_chat_sessions(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    sessions = (
        await db.execute(
            select(AiChatSession)
            .where(AiChatSession.user_id == user.id)
            .order_by(AiChatSession.updated_at.desc(), AiChatSession.id.desc())
        )
    ).scalars().all()
    return ok([
        {
            "id": s.id,
            "title": s.title,
            "provider": s.provider,
            "model": s.model,
            "messageCount": s.message_count,
            "updatedAt": s.updated_at.isoformat() if s.updated_at else None,
            "createdAt": s.created_at.isoformat() if s.created_at else None,
        }
        for s in sessions
    ])


@router.post("/api/config/llm/chat/sessions", summary="创建聊天会话")
async def create_chat_session(
    body: ChatSessionCreateBody,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    title = (body.title or "新对话").strip() or "新对话"
    session = AiChatSession(user_id=user.id, title=title, message_count=0)
    db.add(session)
    await db.flush()
    return ok({
        "id": session.id,
        "title": session.title,
        "provider": session.provider,
        "model": session.model,
        "messageCount": session.message_count,
        "updatedAt": session.updated_at.isoformat() if session.updated_at else None,
        "createdAt": session.created_at.isoformat() if session.created_at else None,
    })


@router.get("/api/config/llm/chat/sessions/{session_id}", summary="读取聊天会话详情")
async def get_chat_session_detail(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    session = await _get_chat_session(db, session_id, user.id)
    if not session:
        return ok({"success": False, "message": "会话不存在"})
    messages = await _load_session_messages(db, session_id, user.id)
    return ok({
        "id": session.id,
        "title": session.title,
        "provider": session.provider,
        "model": session.model,
        "messageCount": session.message_count,
        "updatedAt": session.updated_at.isoformat() if session.updated_at else None,
        "createdAt": session.created_at.isoformat() if session.created_at else None,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "message": m.content,
                "provider": m.provider,
                "model": m.model,
                "createdAt": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
    })


@router.delete("/api/config/llm/chat/sessions/{session_id}", summary="删除聊天会话")
async def delete_chat_session(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from sqlalchemy import delete as sa_delete

    session = await _get_chat_session(db, session_id, user.id)
    if not session:
        return ok({"success": False, "message": "会话不存在"})
    await db.execute(sa_delete(AiChatMessage).where(AiChatMessage.session_id == session_id))
    await db.delete(session)
    await db.commit()
    return ok({"deleted": session_id})


async def _build_stock_chat_context(db: AsyncSession, raw_code: str) -> str:
    """为 AI 助手构建本地股票上下文：近期量价 + 估值财务 + 因果价格结构窄带与 Space/Risk。"""
    from app.services.stock_analysis.data_fetcher import fetch_fundamentals_data, fetch_price_data
    from app.services.stock_analysis.research_tools import normalize_ts_code
    from app.services.structure_engine import (
        analyze_stock_structure,
        format_structure_summary,
        load_qfq_daily_frame,
    )

    code = normalize_ts_code(raw_code)
    if not code:
        return ""
    price_txt = await fetch_price_data(db, code, days=15)
    fund_txt = await fetch_fundamentals_data(db, code)
    struct_txt = ""
    try:
        df = await load_qfq_daily_frame(db, code, limit=180)
        if not df.empty:
            snap = analyze_stock_structure(df)
            struct_txt = format_structure_summary(snap, code)
    except Exception:
        struct_txt = ""
    parts = [f"[已关联本地股票快照 {code}]", price_txt[:1500], fund_txt[:1100]]
    if struct_txt:
        parts.append(struct_txt)
    return "\n\n" + "\n".join(parts)


@router.post("/api/config/llm/chat", summary="大模型聊天")
async def llm_chat(
    body: LlmChatBody,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    message = body.message.strip()
    if not message:
        return ok({"success": False, "message": "消息不能为空"})

    row = await _get_llm_row(db)
    if not row or not row.value:
        return ok({"success": False, "message": "请先配置至少一个可用模型（点击模型选择器底部「配置自定义模型」）"})

    data = json.loads(row.value)
    role_models = data.get("roleModels") or {}
    provider_id = body.provider or role_models.get("chat") or data.get("active") or "deepseek"
    provider_cfg = (data.get("configs") or {}).get(provider_id) or {}
    api_key = provider_cfg.get("apiKey") or ""
    if api_key:
        api_key = decrypt_field(api_key)

    model = provider_cfg.get("model") or ""
    base_url = (provider_cfg.get("baseUrl") or "").rstrip("/")
    global_params = data.get("globalParams") or {}
    system_prompt = global_params.get("systemPrompt") or "你是泰安量化 AI 助手，专注于 A 股市场分析与量化投研。"
    temperature = global_params.get("temperature", 0.7)
    max_tokens = provider_cfg.get("maxTokens") or global_params.get("maxTokens") or 2048

    if not api_key or not model or not base_url:
        return ok({"success": False, "message": "当前模型未完成配置，请点击「配置自定义模型」填写 API Key、模型和接口地址"})

    try:
        safe_base = validate_outbound_url(base_url, allow_http=True)
    except ValueError as exc:
        return ok({"success": False, "message": str(exc)})

    _, endpoint = _normalize_chat_endpoint(safe_base)

    # 若关联了股票代码，自动注入本地行情、估值与因果价格结构（支撑阻力窄带 / Space-Risk / 7要素参考）
    context_note = ""
    if body.context_ts_code:
        try:
            context_note = await _build_stock_chat_context(db, body.context_ts_code)
        except Exception:
            context_note = ""

    session = None
    history_msgs: list[dict[str, str]] = []
    if body.session_id:
        session = await _get_chat_session(db, body.session_id, user.id)
        if session:
            prev_rows = await _load_session_messages(db, session.id, user.id)
            for pm in prev_rows[-10:]:
                if pm.role in ("user", "assistant") and pm.content:
                    history_msgs.append({"role": pm.role, "content": pm.content})

    if not session:
        session = AiChatSession(
            user_id=user.id,
            title=message[:18] + ("..." if len(message) > 18 else ""),
            provider=provider_id,
            model=model,
            message_count=0,
        )
        db.add(session)
        await db.flush()

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt + context_note},
            *history_msgs,
            {"role": "user", "content": message},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(endpoint, json=payload, headers=headers)
        resp.raise_for_status()
        result = resp.json()
        choices = result.get("choices") or []
        content = ""
        reasoning = ""
        if choices:
            message_obj = choices[0].get("message") or {}
            content = message_obj.get("content") or ""
            reasoning = message_obj.get("reasoning_content") or message_obj.get("reasoning") or ""
        if not content:
            return ok({"success": False, "message": "模型返回内容为空"})

        session.title = session.title or (message[:18] + ("..." if len(message) > 18 else ""))
        session.provider = provider_id
        session.model = model
        session.updated_at = datetime.utcnow()
        db.add(AiChatMessage(session_id=session.id, role="user", content=message, provider=provider_id, model=model))
        db.add(AiChatMessage(session_id=session.id, role="assistant", content=content, provider=provider_id, model=model))
        session.message_count = int(session.message_count or 0) + 2
        await db.flush()

        return ok({
            "content": content,
            "reasoning": reasoning or None,
            "provider": provider_id,
            "model": model,
            "sessionId": session.id,
        })
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:500] if e.response is not None else str(e)
        return ok({"success": False, "message": f"模型接口调用失败：{detail}"})
    except Exception as e:
        return ok({"success": False, "message": f"模型接口调用异常：{str(e)}"})


# ================================================================== #
# 其他配置（X/推特数据源等）                                            #
# ================================================================== #

_OTHER_GROUP = "other"
_X_KEY_API = "TWITTERAPI_IO_KEY"
_X_KEY_BASE = "X_API_BASE_URL"
_X_KEY_COUNT = "X_FETCH_COUNT"
_X_KEY_ANALYSIS = "X_ENABLE_ANALYSIS"


async def _get_other_map(db: AsyncSession) -> dict[str, str]:
    rows = (
        await db.execute(select(SystemConfig).where(SystemConfig.group == _OTHER_GROUP))
    ).scalars().all()
    return {r.key: (r.value or "") for r in rows}


async def _set_other(db: AsyncSession, key: str, value: str) -> None:
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == key))).scalar_one_or_none()
    if row:
        row.value = value
        row.group = _OTHER_GROUP
    else:
        db.add(SystemConfig(key=key, value=value, group=_OTHER_GROUP))


@router.get("/api/config/other", summary="读取其他配置")
async def get_other_config(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    from app.core.config import settings

    m = await _get_other_map(db)

    # api_key: 数据库有则解密并掩码返回（不暴露明文），否则看 env 是否已配
    raw_key = m.get(_X_KEY_API, "")
    has_key = False
    if raw_key:
        try:
            has_key = bool(decrypt_field(raw_key))
        except Exception:
            has_key = False
    if not has_key and getattr(settings, "TWITTERAPI_IO_KEY", ""):
        has_key = True

    def _to_bool(v: str, default: bool) -> bool:
        if v is None or v == "":
            return default
        return str(v).lower() in ("1", "true", "yes", "on")

    return ok({
        "x": {
            "api_key": _MASK if has_key else "",
            "has_key": has_key,
            "api_base_url": m.get(_X_KEY_BASE) or getattr(settings, "X_API_BASE_URL", "") or "https://api.twitterapi.io",
            "fetch_count": int(m.get(_X_KEY_COUNT) or getattr(settings, "X_FETCH_COUNT", 20)),
            "enable_analysis": _to_bool(m.get(_X_KEY_ANALYSIS), bool(getattr(settings, "X_ENABLE_ANALYSIS", True))),
        }
    })


class XOtherBody(BaseModel):
    api_key: str = ""            # 传 _MASK 或空表示不修改；其他值表示更新
    api_base_url: str = "https://api.twitterapi.io"
    fetch_count: int = 20
    enable_analysis: bool = True


class OtherConfigBody(BaseModel):
    x: XOtherBody = XOtherBody()


@router.put("/api/config/other", summary="保存其他配置")
async def save_other_config(
    body: OtherConfigBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    x = body.x
    if x.api_base_url:
        try:
            safe_base = validate_outbound_url(x.api_base_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        safe_base = ""
    # api_key：仅当传入了新值（非掩码、非空）时才更新，避免覆盖为掩码
    if x.api_key and x.api_key != _MASK:
        await _set_other(db, _X_KEY_API, encrypt_field(x.api_key))
    await _set_other(db, _X_KEY_BASE, safe_base)
    await _set_other(db, _X_KEY_COUNT, str(x.fetch_count or 20))
    await _set_other(db, _X_KEY_ANALYSIS, "true" if x.enable_analysis else "false")
    await db.commit()
    return ok({"ok": True})


class XTestBody(BaseModel):
    screen_name: str = "elonmusk"


@router.post("/api/config/other/x/test", summary="测试 twitterapi.io 连接")
async def test_x_connection(
    body: XTestBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    from app.services.x_service import load_x_settings

    xcfg = await load_x_settings(db)
    if not xcfg["api_key"]:
        return ok({"success": False, "message": "未配置 API Key，请先填写并保存"})

    try:
        safe_base = validate_outbound_url(xcfg["base_url"])
    except ValueError as exc:
        return ok({"success": False, "message": str(exc)})

    url = f"{safe_base}/twitter/user/last_tweets"
    headers = {"X-API-Key": xcfg["api_key"]}
    params = {"userName": (body.screen_name or "elonmusk").lstrip("@")}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        tweets = []
        if isinstance(data, dict):
            d = data.get("data")
            if isinstance(d, dict):
                tweets = d.get("tweets") or []
            if not tweets:
                tweets = data.get("tweets") or []
        return ok({"success": True, "message": f"连接成功，获取到 @{params['userName']} 的 {len(tweets)} 条推文"})
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:300] if e.response is not None else str(e)
        return ok({"success": False, "message": f"连接失败：HTTP {e.response.status_code if e.response else '?'} {detail}"})
    except Exception as e:
        return ok({"success": False, "message": f"连接异常：{str(e)}"})


# ================================================================== #
# 策略配置 & 风控配置                                                    #
# ================================================================== #

class StrategyConfigBody(BaseModel):
    adjust_mode: str = "qfq"
    fill_mode: str = "next_open"
    initial_capital: float = 1_000_000
    commission_rate: float = 0.00025
    min_commission: float = 5.0
    stamp_duty_rate: float = 0.0005
    transfer_fee_rate: float = 0.00001
    slippage: float = 0.001
    min_trades: int = 30
    min_t_stat: float = 2.0
    min_sharpe: float = 0.8
    max_drawdown_limit: float = 0.25
    oos_ratio: float = 0.20
    fractal_left: int = 3
    fractal_right: int = 2
    ai_max_rounds: int = 4


class RiskConfigBody(BaseModel):
    default_profile: str = "balanced"
    risk_budget_pct: float = 1.0
    default_stop_loss_pct: float = 8.0
    min_space_risk_ratio: float = 1.5
    max_chase_premium_pct: float = 5.0
    veto_gap_open_fade: bool = True
    veto_limit_or_halt: bool = True
    veto_event_risk: bool = True
    halve_in_downturn: bool = True
    max_single_pct: float = 30.0
    max_top3_pct: float = 70.0
    min_cash_pct: float = 20.0
    theme_limit_pct: float = 50.0
    max_high_risk_pct: float = 40.0
    max_short_term_pct: float = 40.0
    max_stop_risk_pct: float = 8.0
    high_vol_threshold: float = 60.0
    high_corr_threshold: float = 0.70
    deep_loss_threshold: float = -20.0
    daily_drawdown_warn_pct: float = 2.5
    total_drawdown_halt_pct: float = 15.0
    quiet_hours_enabled: bool = True
    quiet_start: str = "23:00"
    quiet_end: str = "08:30"
    urgent_bypass_quiet: bool = True


@router.get("/api/config/strategy", summary="读取策略默认口径与验收门槛配置")
async def get_strategy_config(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    from app.services.system_rules import load_strategy_config

    return ok(await load_strategy_config(db))


@router.put("/api/config/strategy", summary="保存策略配置")
async def save_strategy_config(
    body: StrategyConfigBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    from app.services.system_rules import STRATEGY_CONFIG_GROUP, STRATEGY_CONFIG_KEY

    if body.adjust_mode not in ("qfq", "raw"):
        raise HTTPException(status_code=400, detail="adjust_mode 仅支持 qfq 或 raw")
    if body.fill_mode not in ("next_open", "close"):
        raise HTTPException(status_code=400, detail="fill_mode 仅支持 next_open 或 close")
    if body.initial_capital < 10_000:
        raise HTTPException(status_code=400, detail="初始资金不得低于 10,000 元")
    if not (0.05 <= body.oos_ratio <= 0.5):
        raise HTTPException(status_code=400, detail="样本外比例须在 5%~50% 之间")
    if not (1 <= body.fractal_left <= 10 and 1 <= body.fractal_right <= 5):
        raise HTTPException(status_code=400, detail="分形窗口超出合理范围")

    value = json.dumps(body.model_dump(), ensure_ascii=False)
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == STRATEGY_CONFIG_KEY))).scalar_one_or_none()
    if row:
        row.value = value
        row.group = STRATEGY_CONFIG_GROUP
    else:
        db.add(SystemConfig(key=STRATEGY_CONFIG_KEY, value=value, group=STRATEGY_CONFIG_GROUP))
    await db.commit()
    return ok({"ok": True})


@router.get("/api/config/risk", summary="读取风控配置与风格预设")
async def get_risk_config(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    from app.services.system_rules import RISK_PROFILE_PRESETS, load_risk_config

    cfg = await load_risk_config(db)
    return ok({"config": cfg, "presets": RISK_PROFILE_PRESETS})


@router.put("/api/config/risk", summary="保存风控配置")
async def save_risk_config(
    body: RiskConfigBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    from app.services.system_rules import RISK_CONFIG_GROUP, RISK_CONFIG_KEY

    if body.default_profile not in ("steady", "balanced", "aggressive"):
        raise HTTPException(status_code=400, detail="default_profile 仅支持 steady/balanced/aggressive")
    if not (0.1 <= body.risk_budget_pct <= 5.0):
        raise HTTPException(status_code=400, detail="单笔风险预算须在 0.1%~5.0% 之间")
    if not (0.0 <= body.min_cash_pct <= 90.0):
        raise HTTPException(status_code=400, detail="最低现金比例须在 0%~90% 之间")
    if not (5.0 <= body.max_single_pct <= 100.0 and body.max_single_pct <= body.max_top3_pct <= 100.0):
        raise HTTPException(status_code=400, detail="前三大持仓上限不能低于单只持仓上限")

    value = json.dumps(body.model_dump(), ensure_ascii=False)
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == RISK_CONFIG_KEY))).scalar_one_or_none()
    if row:
        row.value = value
        row.group = RISK_CONFIG_GROUP
    else:
        db.add(SystemConfig(key=RISK_CONFIG_KEY, value=value, group=RISK_CONFIG_GROUP))
    await db.commit()
    return ok({"ok": True})
