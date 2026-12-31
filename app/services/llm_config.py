"""可配置大模型辅助层。

统一从 SystemConfig(LLM_CONFIG) 读取用户在「大模型配置」页维护的 provider 配置
（apiKey 加密存储），构建 OpenAI 兼容客户端，供各分析功能复用，避免把模型/密钥写死。
读不到 DB 配置时回退到 .env 的 ANALYSIS_LLM_* / DOUBAO_* 配置。
"""
import json
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_field
from app.models.config import SystemConfig

logger = logging.getLogger(__name__)

_LLM_KEY = "LLM_CONFIG"


@dataclass
class LlmConfig:
    provider: str
    api_key: str
    base_url: str
    model: str
    temperature: float = 0.3
    max_tokens: int = 2048
    system_prompt: str = ""
    thinking_mode: bool = False
    supports_vision: bool = False
    supports_tools: bool = True

    @property
    def available(self) -> bool:
        return bool(self.api_key and self.model)


async def load_llm_config(
    db: AsyncSession,
    provider_id: str | None = None,
    *,
    role: str | None = None,
) -> LlmConfig:
    """加载大模型配置。

    优先级：显式 provider_id → roleModels[role] → active；DB 无有效配置时回退到 .env。
    """
    provider = provider_id or ""
    api_key = base_url = model = ""
    temperature, max_tokens, system_prompt = 0.3, 2048, ""
    thinking_mode, supports_vision, supports_tools = False, False, True

    row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == _LLM_KEY))
    ).scalar_one_or_none()
    if row and row.value:
        try:
            data = json.loads(row.value)
            role_models = data.get("roleModels") or {}
            pid = provider_id or (role_models.get(role) if role else None) or data.get("active") or ""
            pcfg = (data.get("configs") or {}).get(pid, {})
            raw_key = pcfg.get("apiKey", "")
            api_key = decrypt_field(raw_key) if raw_key else ""
            base_url = pcfg.get("baseUrl", "") or ""
            model = pcfg.get("model", "") or ""
            gp = data.get("globalParams") or {}
            temperature = float(gp.get("temperature", 0.3))
            max_tokens = int(pcfg.get("maxTokens") or gp.get("maxTokens", 2048))
            system_prompt = gp.get("systemPrompt", "") or ""
            thinking_mode = bool(pcfg.get("thinkingMode", False))
            supports_vision = bool(pcfg.get("supportsVision", False))
            supports_tools = bool(pcfg.get("supportsTools", True))
            provider = pid
        except Exception as e:
            logger.warning("解析 LLM_CONFIG 失败，将回退 .env 配置: %s", e)

    # .env 兜底
    if not api_key:
        api_key = settings.ANALYSIS_LLM_API_KEY or settings.DOUBAO_API_KEY
        base_url = base_url or settings.ANALYSIS_LLM_BASE_URL or settings.DOUBAO_BASE_URL
        model = model or settings.ANALYSIS_LLM_FAST_MODEL or settings.DOUBAO_MODEL
        provider = provider or "env"

    return LlmConfig(
        provider=provider, api_key=api_key, base_url=base_url, model=model,
        temperature=temperature, max_tokens=max_tokens, system_prompt=system_prompt,
        thinking_mode=thinking_mode, supports_vision=supports_vision, supports_tools=supports_tools,
    )


async def chat_json(
    cfg: LlmConfig,
    system_prompt: str,
    user_content: str,
    max_tokens: int | None = None,
    image_urls: list[str] | None = None,
) -> dict:
    """用配置好的大模型做一次对话，解析返回 JSON dict。配置缺失或解析失败时抛异常。

    image_urls 非空时按 OpenAI 多模态格式发送；若所选模型不支持视觉，
    会自动降级为纯文本重试一次，而不是整条分析失败。
    """
    if not cfg.available:
        raise RuntimeError(
            "大模型未配置：请在「大模型配置」页填写有效的 API Key / 模型，"
            "或在 .env 配置 ANALYSIS_LLM_API_KEY 等参数"
        )

    from openai import AsyncOpenAI

    images = [u for u in (image_urls or []) if u]

    def _build(with_images: bool) -> object:
        if not with_images:
            # 纯文本模型：把图片降级为文字说明，至少保住文本分析结果
            note = f"\n\n（该内容附带 {len(images)} 张图片，但当前模型不支持视觉，未能解析图片）" if images else ""
            return user_content + note
        return [
            {"type": "text", "text": user_content},
            *[{"type": "image_url", "image_url": {"url": u}} for u in images],
        ]

    client = AsyncOpenAI(api_key=cfg.api_key, base_url=cfg.base_url or None)

    async def _call(with_images: bool):
        return await client.chat.completions.create(
            model=cfg.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": _build(with_images)},
            ],
            temperature=cfg.temperature,
            max_tokens=max_tokens or cfg.max_tokens,
        )

    try:
        resp = await _call(bool(images))
    except Exception as e:
        # 纯文本模型（如 deepseek-chat）收到 image_url 会返回 400
        # unknown variant `image_url`；此时自动降级为纯文本重试一次，
        # 避免「有图的内容 100% 分析失败」。
        msg = str(e)
        if images and ("image_url" in msg or "invalid_request_error" in msg):
            logger.warning(
                "模型 %s 不支持视觉输入，已降级为纯文本重试（丢弃 %d 张图片）",
                cfg.model, len(images),
            )
            resp = await _call(False)
        else:
            raise
    text = (resp.choices[0].message.content or "").strip()
    # 去除可能的 markdown ```json 包裹
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return json.loads(text)
