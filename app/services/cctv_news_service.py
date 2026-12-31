"""新闻联播数据服务。

取数策略：主用 Tushare `cctv_news`，失败/空/无权限时自动回退 AkShare `news_cctv`。
两源统一归一化为「按条」的 items 列表落库（细粒度），再用可配置大模型逐条分析。
"""
import asyncio
import logging
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.news import CctvNewsItem
from app.services.llm_config import chat_json, load_llm_config

logger = logging.getLogger(__name__)

# 取数源优先级，可通过 .env CCTV_NEWS_SOURCE_PRIORITY 覆盖，如 "akshare,tushare"
_DEFAULT_PRIORITY = ["tushare", "akshare"]


_ANALYSIS_SYSTEM_PROMPT = """你是一位专业的财经政策分析师。请针对给定的一条《新闻联播》内容，从投资视角分析，严格返回 JSON：
1. summary: 一句话摘要（50字内）
2. keywords: 关键词列表（3-6个）
3. category: 分类（政治/经济/民生/科技/国际/军事/文化/其他）
4. sentiment: 对A股市场的情绪倾向（positive/negative/neutral）
5. sentiment_score: 情绪分数（-1.0 到 1.0）
6. market_related: 是否与资本市场/产业相关（true/false）
7. related_industries: 可能受影响的行业/板块列表（无则空列表）
8. related_concepts: 相关概念/题材列表（无则空列表）
9. policy_signal: 政策信号解读（50字内，无则空字符串）
10. importance: 重要性（high/medium/low）

只返回 JSON，不要包含任何其他文字。"""


def _source_priority() -> list[str]:
    raw = getattr(settings, "CCTV_NEWS_SOURCE_PRIORITY", "") or ""
    order = [s.strip().lower() for s in raw.split(",") if s.strip()]
    return order or _DEFAULT_PRIORITY


# ------------------------------------------------------------------ #
# 取数（阻塞式，供 asyncio.to_thread 调用）
# ------------------------------------------------------------------ #

# 数据源偶尔返回错误页文本（如"对不起，可能是网络原因或无此页面，请稍后尝试。"），需过滤
_JUNK_MARKERS = (
    "无此页面",
    "网络原因",
    "请稍后尝试",
    "对不起，可能",
)


def _is_junk(title: str, content: str) -> bool:
    """判断是否为数据源返回的错误页/无效内容。"""
    text = f"{title}{content}"
    return any(m in text for m in _JUNK_MARKERS)


def _norm_items(df: pd.DataFrame) -> list[dict]:
    """把数据源返回的 DataFrame 归一化为按条的 items 列表（过滤错误页文本）。"""
    if df is None or df.empty:
        return []
    items: list[dict] = []
    for i, row in enumerate(df.to_dict("records"), start=1):
        title = str(row.get("title") or "").strip()
        content = str(row.get("content") or "").strip()
        if not title and not content:
            continue
        if _is_junk(title, content):
            logger.info("[cctv_news] 跳过错误页内容: %s", (title or content)[:30])
            continue
        items.append({"seq": i, "title": title[:500], "content": content})
    return items


def _fetch_tushare(date_str: str) -> list[dict]:
    import tushare as ts
    ts.set_token(settings.TUSHARE_TOKEN)
    pro = ts.pro_api()
    df = pro.cctv_news(date=date_str)
    return _norm_items(df)


def _fetch_akshare(date_str: str) -> list[dict]:
    import akshare as ak
    df = ak.news_cctv(date=date_str)
    return _norm_items(df)


_FETCHERS = {"tushare": _fetch_tushare, "akshare": _fetch_akshare}


async def fetch_cctv_news(date_str: str) -> tuple[str, list[dict]]:
    """按优先级依次尝试数据源。返回 (source, items)。全部失败返回 ("", [])。"""
    last_err: Exception | None = None
    for source in _source_priority():
        fetcher = _FETCHERS.get(source)
        if not fetcher:
            continue
        try:
            items = await asyncio.to_thread(fetcher, date_str)
            if items:
                logger.info("[cctv_news] %s 命中 %s，%d 条", date_str, source, len(items))
                return source, items
            logger.info("[cctv_news] %s 源 %s 返回空，尝试下一个", date_str, source)
        except Exception as e:
            last_err = e
            logger.warning("[cctv_news] %s 源 %s 失败: %s，尝试下一个", date_str, source, e)
    if last_err:
        logger.error("[cctv_news] %s 所有数据源均失败: %s", date_str, last_err)
    return "", []


# ------------------------------------------------------------------ #
# 落库
# ------------------------------------------------------------------ #

async def sync_cctv_news(db: AsyncSession, date_str: str) -> tuple[str, int]:
    """拉取并落库指定日期的新闻联播（按条）。返回 (source, 落库条数)。"""
    news_date = datetime.strptime(date_str, "%Y%m%d").date()
    source, items = await fetch_cctv_news(date_str)
    if not items:
        return source, 0

    records = [
        {
            "news_date": news_date,
            "seq": it["seq"],
            "title": it["title"],
            "content": it["content"],
            "source": source,
            "status": "pending",
        }
        for it in items
    ]
    stmt = insert(CctvNewsItem).values(records)
    # 已存在的条目仅更新标题/正文/来源，不覆盖已有分析与状态
    stmt = stmt.on_conflict_do_update(
        constraint="uq_cctv_news_item",
        set_={
            "title": stmt.excluded.title,
            "content": stmt.excluded.content,
            "source": stmt.excluded.source,
            "updated_at": datetime.utcnow(),
        },
    )
    await db.execute(stmt)
    await db.commit()
    return source, len(records)


async def sync_cctv_news_range(db: AsyncSession, start_date: str, end_date: str) -> int:
    """区间回补历史新闻联播。返回累计落库条数。"""
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    total = 0
    d = start
    while d <= end:
        try:
            _, n = await sync_cctv_news(db, d.strftime("%Y%m%d"))
            total += n
        except Exception as e:
            logger.warning("[cctv_news] 回补 %s 失败: %s", d, e)
        await asyncio.sleep(0.3)  # 限频
        d += timedelta(days=1)
    return total


# ------------------------------------------------------------------ #
# AI 分析（可配置大模型）
# ------------------------------------------------------------------ #

async def analyze_pending_items(
    db: AsyncSession, news_date: date | None = None, provider_id: str | None = None
) -> int:
    """对待分析（pending）的条目逐条调用可配置大模型分析。返回成功分析条数。

    provider_id 为空则使用「大模型配置」中的 active 提供商。
    """
    if not getattr(settings, "CCTV_NEWS_ENABLE_ANALYSIS", True):
        return 0

    cfg = await load_llm_config(db, provider_id)
    if not cfg.available:
        logger.warning("[cctv_news] 大模型未配置，跳过分析")
        return 0

    q = select(CctvNewsItem).where(CctvNewsItem.status == "pending")
    if news_date:
        q = q.where(CctvNewsItem.news_date == news_date)
    q = q.order_by(CctvNewsItem.news_date.desc(), CctvNewsItem.seq.asc())
    items = (await db.execute(q)).scalars().all()

    done = 0
    for item in items:
        item.status = "analyzing"
        await db.commit()
        try:
            user_content = f"日期: {item.news_date}\n标题: {item.title}\n\n内容:\n{(item.content or '')[:4000]}"
            result = await chat_json(cfg, _ANALYSIS_SYSTEM_PROMPT, user_content, max_tokens=1024)
            item.analysis = result
            item.status = "done"
            item.error_msg = None
            done += 1
        except Exception as e:
            item.status = "failed"
            item.error_msg = str(e)[:500]
            logger.warning("[cctv_news] 分析失败 %s#%s: %s", item.news_date, item.seq, e)
        await db.commit()
    return done


async def sync_and_analyze(db: AsyncSession, date_str: str, provider_id: str | None = None) -> dict:
    """拉取 + 落库 + 分析一条龙。"""
    source, count = await sync_cctv_news(db, date_str)
    analyzed = 0
    if count:
        news_date = datetime.strptime(date_str, "%Y%m%d").date()
        analyzed = await analyze_pending_items(db, news_date, provider_id)
    return {"date": date_str, "source": source, "synced": count, "analyzed": analyzed}
