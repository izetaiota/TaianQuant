"""
豆包大模型语义分析服务

依赖:
  pip install openai   (豆包 API 兼容 OpenAI SDK)

配置 .env:
  DOUBAO_API_KEY=your_api_key
  DOUBAO_MODEL=doubao-pro-32k   (可选，默认 doubao-pro-32k)
"""
import json
import logging
import asyncio

from app.core.config import settings

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """你是一位专业的财经新闻分析师。请对以下抖音视频内容进行分析，返回 JSON 格式结果。

分析维度:
1. summary: 一句话摘要 (50字以内)
2. keywords: 关键词列表 (3-5个)
3. sentiment: 情感倾向 (positive/negative/neutral)
4. sentiment_score: 情感分数 (-1.0 到 1.0)
5. finance_related: 是否财经相关 (true/false)
6. finance_topics: 涉及的财经话题 (如: A股/基金/房产/消费/政策 等)
7. investment_signal: 投资信号摘要 (如有，50字以内；无则为空字符串)
8. risk_level: 信息可信度 (high/medium/low)

请严格按 JSON 格式返回，不要包含其他文字。"""


async def analyze_text(text: str, title: str = "", author: str = "") -> dict | None:
    """调用豆包大模型分析文本内容

    Args:
        text: 视频文案或 ASR 转写文本
        title: 视频标题
        author: 作者名

    Returns:
        分析结果字典，或 None (失败时)
    """
    api_key = getattr(settings, "DOUBAO_API_KEY", "")
    if not api_key:
        logger.warning("DOUBAO_API_KEY 未配置，跳过AI分析")
        return None

    model = getattr(settings, "DOUBAO_MODEL", "doubao-pro-32k")
    base_url = getattr(settings, "DOUBAO_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")

    user_content = f"作者: {author}\n标题: {title}\n\n内容:\n{text[:4000]}"

    try:
        from openai import AsyncOpenAI

        async with AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=60.0) as client:
            resp = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                temperature=0.1,
                max_tokens=1024,
            )

        content = resp.choices[0].message.content.strip()
        # 提取 JSON (处理可能的 markdown 包裹)
        if content.startswith("```"):
            content = content.split("\n", 1)[-1].rsplit("```", 1)[0]
        result = json.loads(content)
        logger.info("AI 分析完成: %s", result.get("summary", "")[:50])
        return result

    except ImportError:
        logger.error("openai 库未安装: pip install openai")
        return None
    except json.JSONDecodeError as e:
        logger.error("AI 返回非 JSON: %s", e)
        return None
    except Exception as e:
        logger.error("AI 分析失败: %s", e)
        return None
