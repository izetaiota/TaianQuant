"""X（推特）数据服务。

基于 twitterapi.io 按指定博主拉取最新推文，
统一归一化为按条记录落库（细粒度），再用可配置大模型逐条分析——
重点做「美股→A股映射」：判断是否与A股相关、关联板块/个股、映射逻辑。

取数：GET {X_API_BASE_URL}/twitter/user/last_tweets?userName=<screen_name>
鉴权：请求头 X-API-Key: <TWITTERAPI_IO_KEY>
"""
import logging
from datetime import datetime

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_field
from app.models.config import SystemConfig
from app.models.news import XPost, XWatchUser
from app.services.llm_config import chat_json, load_llm_config

logger = logging.getLogger(__name__)

# 「其他配置 → X 数据源」在 system_config 中的 key（api_key 加密存储）
X_CFG_KEY_API = "TWITTERAPI_IO_KEY"
X_CFG_KEY_BASE = "X_API_BASE_URL"
X_CFG_KEY_COUNT = "X_FETCH_COUNT"
X_CFG_KEY_ANALYSIS = "X_ENABLE_ANALYSIS"


async def load_x_settings(db: AsyncSession) -> dict:
    """加载 X 数据源配置：数据库(其他配置)优先，回退 .env / settings。"""
    rows = (await db.execute(
        select(SystemConfig).where(SystemConfig.group == "other")
    )).scalars().all()
    m = {r.key: (r.value or "") for r in rows}

    api_key = m.get(X_CFG_KEY_API, "")
    if api_key:
        try:
            api_key = decrypt_field(api_key)
        except Exception:
            api_key = ""
    api_key = api_key or (getattr(settings, "TWITTERAPI_IO_KEY", "") or "")

    base_url = m.get(X_CFG_KEY_BASE) or getattr(settings, "X_API_BASE_URL", "") or "https://api.twitterapi.io"
    try:
        fetch_count = int(m.get(X_CFG_KEY_COUNT) or getattr(settings, "X_FETCH_COUNT", 20))
    except (TypeError, ValueError):
        fetch_count = 20
    raw_analysis = m.get(X_CFG_KEY_ANALYSIS)
    if raw_analysis is None or raw_analysis == "":
        enable_analysis = bool(getattr(settings, "X_ENABLE_ANALYSIS", True))
    else:
        enable_analysis = str(raw_analysis).lower() in ("1", "true", "yes", "on")

    return {
        "api_key": api_key,
        "base_url": base_url.rstrip("/"),
        "fetch_count": fetch_count,
        "enable_analysis": enable_analysis,
    }


_X_ANALYSIS_SYSTEM_PROMPT = """你是一位专业的跨市场投研分析师，擅长把海外（美股/宏观/加密）信息映射到 A股投资机会。
请针对给定的一条 X（推特）推文，从A股投资视角分析，严格返回 JSON：
1. summary: 一句话中文摘要（50字内）
2. is_a_share_related: 是否与A股投资相关（true/false）
3. related_sectors: 可能受影响的A股板块/行业列表（无则空列表）
4. related_stocks: 可能相关的A股个股或代表公司列表（无则空列表）
5. mapping_logic: 美股/海外→A股的映射逻辑说明（如"英伟达业绩超预期→利好国内算力/光模块"，无则空字符串）
6. sentiment: 对A股相关标的的情绪倾向（positive/negative/neutral）
7. sentiment_score: 情绪分数（-1.0 到 1.0）
8. keywords: 关键词列表（3-6个，中文）
9. importance: 重要性（high/medium/low）
10. confidence: 分析置信度（0.0 到 1.0）

只返回 JSON，不要包含任何其他文字。"""


# ------------------------------------------------------------------ #
# 取数
# ------------------------------------------------------------------ #

def _to_int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _parse_time(v) -> datetime | None:
    """解析 twitterapi.io 的 createdAt，如 'Wed Oct 10 20:19:24 +0000 2018'。"""
    if not v:
        return None
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(str(v), fmt)
            return dt.replace(tzinfo=None)
        except ValueError:
            continue
    return None


def _extract_media(t: dict) -> dict | None:
    """从推文实体中提取归一化媒体：{"images": [url...], "videos": [{thumb, url}...]}。

    无媒体时返回 None。图片取 media_url_https；视频取最高码率 mp4 + 缩略图。
    """
    ent = t.get("extendedEntities") or t.get("entities") or {}
    media_list = ent.get("media") if isinstance(ent, dict) else None
    if not isinstance(media_list, list):
        return None

    images: list[str] = []
    videos: list[dict] = []
    for m in media_list:
        if not isinstance(m, dict):
            continue
        mtype = m.get("type")
        thumb = m.get("media_url_https") or m.get("media_url")
        if mtype == "photo":
            if thumb:
                images.append(thumb)
        elif mtype in ("video", "animated_gif"):
            variants = (m.get("video_info") or {}).get("variants") or []
            mp4s = [v for v in variants if v.get("content_type") == "video/mp4" and v.get("url")]
            best = None
            if mp4s:
                best = sorted(mp4s, key=lambda v: v.get("bitrate") or 0)[-1].get("url")
            videos.append({"thumb": thumb, "url": best})

    if not images and not videos:
        return None
    return {"images": images, "videos": videos}


def media_image_urls(media: dict | None) -> list[str]:
    """从归一化 media 中取出可供视觉模型使用的图片 URL（含视频缩略图）。"""
    if not isinstance(media, dict):
        return []
    urls = list(media.get("images") or [])
    for v in media.get("videos") or []:
        if isinstance(v, dict) and v.get("thumb"):
            urls.append(v["thumb"])
    return [u for u in urls if u]


def _norm_tweet(t: dict) -> dict | None:
    """把 twitterapi.io 单条推文归一化。返回 None 表示无效。"""
    tweet_id = str(t.get("id") or t.get("id_str") or "").strip()
    if not tweet_id:
        return None
    author = t.get("author") or {}
    content = t.get("text") or t.get("full_text") or ""
    media = _extract_media(t)
    return {
        "tweet_id": tweet_id,
        "screen_name": (author.get("userName") or author.get("screen_name") or "").lstrip("@"),
        "author_name": author.get("name"),
        "content": content,
        "lang": t.get("lang"),
        "media": media if isinstance(media, dict) else None,
        "url": t.get("url") or (f"https://x.com/{(author.get('userName') or '').lstrip('@')}/status/{tweet_id}"),
        "like_count": _to_int(t.get("likeCount")),
        "retweet_count": _to_int(t.get("retweetCount")),
        "reply_count": _to_int(t.get("replyCount")),
        "view_count": _to_int(t.get("viewCount")),
        "tweet_time": _parse_time(t.get("createdAt")),
        "author_id": str(author.get("id") or "") or None,
        "author_avatar": author.get("profilePicture"),
    }


def _parse_tweets_response(data: dict | None) -> list[dict]:
    """兼容多种返回结构，取出 tweets 数组。"""
    if not isinstance(data, dict):
        return []
    d = data.get("data")
    if isinstance(d, dict) and d.get("tweets"):
        return d.get("tweets") or []
    return data.get("tweets") or []


async def _get_last_tweets(client: httpx.AsyncClient, base: str, headers: dict, screen_name: str) -> list[dict]:
    """主源：/twitter/user/last_tweets（按 created_at 降序，首页最新 20 条）。"""
    resp = await client.get(
        f"{base}/twitter/user/last_tweets",
        params={"userName": screen_name.lstrip("@")},
        headers=headers,
    )
    resp.raise_for_status()
    return _parse_tweets_response(resp.json())


async def _search_recent_tweets(
    client: httpx.AsyncClient, base: str, headers: dict, screen_name: str, within_hours: int = 168
) -> list[dict]:
    """兜底源：/twitter/tweet/advanced_search，用 within_time 抓近段时间的推文。

    与 last_tweets 索引不一定同步，可捕获主源漏掉/滞后的新推。失败不抛异常。
    """
    query = f"from:{screen_name.lstrip('@')} within_time:{within_hours}h"
    resp = await client.get(
        f"{base}/twitter/tweet/advanced_search",
        params={"query": query, "queryType": "Latest"},
        headers=headers,
    )
    resp.raise_for_status()
    return _parse_tweets_response(resp.json())


async def fetch_user_tweets(
    screen_name: str,
    count: int | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> list[dict]:
    """拉取指定博主最新推文，返回归一化后的 items 列表。

    并用 last_tweets（主源）+ advanced_search（兜底源）并集去重，
    以缓解 twitterapi.io 单一索引滞后导致的漏抓/停更。
    """
    key = api_key if api_key is not None else (getattr(settings, "TWITTERAPI_IO_KEY", "") or "")
    if not key:
        raise RuntimeError("未配置 TWITTERAPI_IO_KEY，请在「配置中心 → 其他配置」填写 twitterapi.io 密钥")

    base = (base_url or getattr(settings, "X_API_BASE_URL", "") or "https://api.twitterapi.io").rstrip("/")
    headers = {"X-API-Key": key}
    limit = count or getattr(settings, "X_FETCH_COUNT", 20)

    async with httpx.AsyncClient(timeout=20) as client:
        # 主源必须成功
        primary = await _get_last_tweets(client, base, headers, screen_name)
        # 兜底源失败不影响主流程
        try:
            secondary = await _search_recent_tweets(client, base, headers, screen_name)
        except Exception as e:
            logger.warning("[x_news] advanced_search 兜底失败 %s: %s", screen_name, e)
            secondary = []

    # 并集去重（按 tweet_id），归一化并按 id 降序取最新 limit 条
    by_id: dict[str, dict] = {}
    for t in [*primary, *secondary]:
        norm = _norm_tweet(t)
        if not norm or not (norm["content"] or norm["media"]):
            continue
        by_id[norm["tweet_id"]] = norm

    items = sorted(by_id.values(), key=lambda n: _to_int(n["tweet_id"]) or 0, reverse=True)
    return items[:limit]


# ------------------------------------------------------------------ #
# 落库
# ------------------------------------------------------------------ #

async def sync_user_posts(db: AsyncSession, screen_name: str, source: str = "auto_scan") -> int:
    """拉取并落库某博主最新推文（增量，去重）。返回新入库条数。"""
    screen_name = screen_name.lstrip("@")
    watch = (await db.execute(
        select(XWatchUser).where(XWatchUser.screen_name == screen_name)
    )).scalar_one_or_none()

    last_id = _to_int(watch.last_tweet_id) if watch and watch.last_tweet_id else None

    xcfg = await load_x_settings(db)
    items = await fetch_user_tweets(
        screen_name,
        count=xcfg["fetch_count"],
        api_key=xcfg["api_key"],
        base_url=xcfg["base_url"],
    )
    if not items:
        if watch:
            watch.last_scan_at = datetime.utcnow()
            await db.commit()
        return 0

    # 增量：只保留比 last_tweet_id 更新的推文（tweet_id 为雪花ID，单调递增）
    fresh = [it for it in items if last_id is None or (_to_int(it["tweet_id"]) or 0) > last_id]

    if fresh:
        records = [{
            "tweet_id": it["tweet_id"],
            "screen_name": it["screen_name"] or screen_name,
            "author_name": it["author_name"],
            "content": it["content"],
            "lang": it["lang"],
            "media": it["media"],
            "url": it["url"],
            "like_count": it["like_count"],
            "retweet_count": it["retweet_count"],
            "reply_count": it["reply_count"],
            "view_count": it["view_count"],
            "tweet_time": it["tweet_time"],
            "status": "pending",
            "source": source,
        } for it in fresh]
        stmt = insert(XPost).values(records)
        # 已存在推文只更新互动数，不覆盖分析与状态
        stmt = stmt.on_conflict_do_update(
            index_elements=["tweet_id"],
            set_={
                "like_count": stmt.excluded.like_count,
                "retweet_count": stmt.excluded.retweet_count,
                "reply_count": stmt.excluded.reply_count,
                "view_count": stmt.excluded.view_count,
                "updated_at": datetime.utcnow(),
            },
        )
        await db.execute(stmt)

    # 更新博主游标 + 元信息
    max_id = max((_to_int(it["tweet_id"]) or 0) for it in items)
    if watch:
        if max_id:
            watch.last_tweet_id = str(max_id)
        watch.last_scan_at = datetime.utcnow()
        # 回填博主元信息
        head = items[0]
        if not watch.user_id and head.get("author_id"):
            watch.user_id = head["author_id"]
        if not watch.display_name and head.get("author_name"):
            watch.display_name = head["author_name"]
        if not watch.avatar_url and head.get("author_avatar"):
            watch.avatar_url = head["author_avatar"]

    await db.commit()
    return len(fresh)


# ------------------------------------------------------------------ #
# AI 分析
# ------------------------------------------------------------------ #

async def analyze_pending_posts(
    db: AsyncSession,
    screen_name: str | None = None,
    provider_id: str | None = None,
    include_failed: bool = False,
) -> int:
    """对待分析（pending）的推文逐条调用可配置大模型分析。返回成功分析条数。

    include_failed=True 时一并重试 status='failed' 的推文——因为失败往往源于
    模型/配置类可修复问题（如文本模型收到图片报 400），修好后应能重跑，
    否则这批数据将永久搞在 failed 状态。
    """
    xcfg = await load_x_settings(db)
    if not xcfg["enable_analysis"]:
        return 0

    cfg = await load_llm_config(db, provider_id)
    vision_cfg = await load_llm_config(db, None, role="vision") if provider_id is None else cfg
    if not cfg.available and not vision_cfg.available:
        logger.warning("[x_news] 大模型未配置，跳过分析")
        return 0

    wanted = ["pending", "failed"] if include_failed else ["pending"]
    q = select(XPost).where(XPost.status.in_(wanted))
    if screen_name:
        q = q.where(XPost.screen_name == screen_name.lstrip("@"))
    q = q.order_by(XPost.tweet_time.desc().nullslast())
    posts = (await db.execute(q)).scalars().all()

    done = 0
    for post in posts:
        post.status = "analyzing"
        await db.commit()
        try:
            img_urls = media_image_urls(post.media)[:4]
            active_cfg = vision_cfg if (img_urls and vision_cfg.available) else cfg
            if not active_cfg.available:
                raise RuntimeError("大模型未配置，无法执行分析")
            text_body = (post.content or "").strip() or "（本推文无文字，仅含图片/视频，请结合所附图片分析）"
            img_note = f"\n\n该推文附带 {len(img_urls)} 张图片，请结合图片内容分析。" if img_urls else ""
            user_content = (
                f"作者: @{post.screen_name} ({post.author_name or ''})\n"
                f"时间: {post.tweet_time or ''}\n\n"
                f"推文内容:\n{text_body[:3000]}{img_note}"
            )
            result = await chat_json(
                active_cfg, _X_ANALYSIS_SYSTEM_PROMPT, user_content,
                max_tokens=1024, image_urls=img_urls or None,
            )
            post.analysis = result
            post.status = "done"
            post.error_msg = None
            done += 1
        except Exception as e:
            post.status = "failed"
            post.error_msg = str(e)[:500]
            logger.warning("[x_news] 分析失败 %s: %s", post.tweet_id, e)
        await db.commit()
    return done


async def sync_and_analyze_user(db: AsyncSession, screen_name: str, provider_id: str | None = None) -> dict:
    """单博主：拉取 + 落库 + 分析一条龙。"""
    synced = await sync_user_posts(db, screen_name)
    analyzed = 0
    if synced:
        analyzed = await analyze_pending_posts(db, screen_name, provider_id)
    return {"screen_name": screen_name.lstrip("@"), "synced": synced, "analyzed": analyzed}


async def scan_all_watch_users(db: AsyncSession, provider_id: str | None = None) -> dict:
    """遍历所有启用的关注博主，逐个拉取+分析。"""
    users = (await db.execute(
        select(XWatchUser).where(XWatchUser.is_active == True)  # noqa: E712
    )).scalars().all()

    total_synced = total_analyzed = 0
    details = []
    for u in users:
        try:
            r = await sync_and_analyze_user(db, u.screen_name, provider_id)
            total_synced += r["synced"]
            total_analyzed += r["analyzed"]
            details.append(r)
        except Exception as e:
            logger.warning("[x_news] 扫描博主 %s 失败: %s", u.screen_name, e)
            details.append({"screen_name": u.screen_name, "error": str(e)[:200]})
    return {"users": len(users), "synced": total_synced, "analyzed": total_analyzed, "details": details}
