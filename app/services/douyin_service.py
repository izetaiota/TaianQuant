"""
抖音数据采集服务 — 基于 DouYin_Spider 核心逻辑封装

依赖:
  pip install httpx
  
配置 .env:
  DOUYIN_COOKIE=your_douyin_cookie_here
"""
import re
import json
import logging
import asyncio
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse, parse_qs

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# 媒体文件存放目录
MEDIA_DIR = Path(__file__).resolve().parent.parent / "media" / "douyin"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

# 抖音 API 基础配置
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://www.douyin.com/",
    "Accept": "application/json, text/plain, */*",
}

# 视频详情 API
_DETAIL_API = "https://www.douyin.com/aweme/v1/web/aweme/detail/"


class DouyinService:
    """抖音视频采集服务"""

    def __init__(self):
        self._cookie = getattr(settings, "DOUYIN_COOKIE", "")

    # ------------------------------------------------------------------ #
    #  公开方法
    # ------------------------------------------------------------------ #

    async def extract_video_id(self, url: str) -> str | None:
        """从各种格式的抖音链接中提取 aweme_id (视频ID)

        支持:
          - https://www.douyin.com/video/7xxxxx
          - https://v.douyin.com/xxxxx (短链接，需要跟随重定向)
          - https://www.douyin.com/discover?modal_id=7xxxxx
        """
        # 直接 video_id 格式
        m = re.search(r"/video/(\d+)", url)
        if m:
            return m.group(1)

        # modal_id 格式
        m = re.search(r"modal_id=(\d+)", url)
        if m:
            return m.group(1)

        # note 格式
        m = re.search(r"/note/(\d+)", url)
        if m:
            return m.group(1)

        # 短链接 — 跟随 302 拿到真实 URL
        if "v.douyin.com" in url or "iesdouyin.com" in url:
            try:
                async with httpx.AsyncClient(follow_redirects=True, timeout=10) as c:
                    resp = await c.get(url, headers=_HEADERS)
                    return await self.extract_video_id(str(resp.url))
            except Exception as e:
                logger.warning("短链接解析失败: %s -> %s", url, e)
                return None

        return None

    async def get_video_detail(self, video_id: str) -> dict | None:
        """通过 aweme_id 获取视频详情

        返回格式化后的字典:
        {
            video_id, url, title, desc, author, author_id,
            cover_url, duration, play_count, like_count,
            comment_count, share_count, publish_time
        }
        """
        params = {"aweme_id": video_id, "aid": "6383"}
        headers = {**_HEADERS}
        if self._cookie:
            headers["Cookie"] = self._cookie

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(_DETAIL_API, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json()
        except Exception as e:
            logger.error("获取视频详情失败 [%s]: %s", video_id, e)
            return None

        aweme = data.get("aweme_detail")
        if not aweme:
            logger.warning("视频详情为空 [%s]: %s", video_id, data.get("status_msg", ""))
            return None

        stats = aweme.get("statistics", {})
        author_info = aweme.get("author", {})
        video_info = aweme.get("video", {})

        # 封面
        cover = ""
        cover_obj = video_info.get("cover", {}) or video_info.get("origin_cover", {})
        if cover_obj and cover_obj.get("url_list"):
            cover = cover_obj["url_list"][0]

        # 发布时间
        create_time = aweme.get("create_time")
        publish_time = datetime.fromtimestamp(create_time) if create_time else None

        return {
            "video_id": str(aweme.get("aweme_id", video_id)),
            "url": f"https://www.douyin.com/video/{video_id}",
            "title": aweme.get("desc", "")[:200],
            "desc": aweme.get("desc", ""),
            "author": author_info.get("nickname", ""),
            "author_id": str(author_info.get("uid", "")),
            "cover_url": cover,
            "duration": (video_info.get("duration", 0) or 0) // 1000,  # ms -> s
            "play_count": stats.get("play_count", 0),
            "like_count": stats.get("digg_count", 0),
            "comment_count": stats.get("comment_count", 0),
            "share_count": stats.get("share_count", 0),
            "publish_time": publish_time,
        }

    async def download_video(self, video_id: str) -> Path | None:
        """下载无水印视频，返回本地文件路径"""
        detail = await self._get_raw_detail(video_id)
        if not detail:
            return None

        play_addr = detail.get("video", {}).get("play_addr", {})
        url_list = play_addr.get("url_list", [])
        if not url_list:
            logger.warning("无法获取视频下载地址 [%s]", video_id)
            return None

        download_url = url_list[0].replace("playwm", "play")

        out_path = MEDIA_DIR / f"{video_id}.mp4"
        if out_path.exists():
            return out_path

        try:
            headers = {**_HEADERS}
            if self._cookie:
                headers["Cookie"] = self._cookie
            async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
                resp = await client.get(download_url, headers=headers)
                resp.raise_for_status()
                out_path.write_bytes(resp.content)
            logger.info("视频下载完成: %s (%.1f MB)", out_path, out_path.stat().st_size / 1e6)
            return out_path
        except Exception as e:
            logger.error("视频下载失败 [%s]: %s", video_id, e)
            return None

    async def search_videos(self, keyword: str, count: int = 20) -> list[dict]:
        """按关键词搜索视频，返回列表"""
        api = "https://www.douyin.com/aweme/v1/web/general/search/single/"
        params = {
            "keyword": keyword,
            "search_channel": "aweme_video_web",
            "count": count,
            "aid": "6383",
        }
        headers = {**_HEADERS}
        if self._cookie:
            headers["Cookie"] = self._cookie

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(api, params=params, headers=headers)
                data = resp.json()
        except Exception as e:
            logger.error("搜索失败 [%s]: %s", keyword, e)
            return []

        results = []
        for item in data.get("data", []):
            aweme = item.get("aweme_info")
            if not aweme:
                continue
            stats = aweme.get("statistics", {})
            author_info = aweme.get("author", {})
            results.append({
                "video_id": str(aweme.get("aweme_id", "")),
                "desc": aweme.get("desc", ""),
                "author": author_info.get("nickname", ""),
                "author_id": str(author_info.get("uid", "")),
                "play_count": stats.get("play_count", 0),
                "like_count": stats.get("digg_count", 0),
            })
        return results

    async def get_user_videos(self, user_id: str, count: int = 20) -> list[dict]:
        """获取指定用户的最新作品列表"""
        api = "https://www.douyin.com/aweme/v1/web/aweme/post/"
        params = {
            "sec_user_id": user_id,
            "count": count,
            "max_cursor": 0,
            "aid": "6383",
        }
        headers = {**_HEADERS}
        if self._cookie:
            headers["Cookie"] = self._cookie

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(api, params=params, headers=headers)
                data = resp.json()
        except Exception as e:
            logger.error("获取用户作品失败 [%s]: %s", user_id, e)
            return []

        results = []
        for aweme in data.get("aweme_list", []):
            stats = aweme.get("statistics", {})
            results.append({
                "video_id": str(aweme.get("aweme_id", "")),
                "desc": aweme.get("desc", ""),
                "play_count": stats.get("play_count", 0),
                "create_time": aweme.get("create_time"),
            })
        return results

    # ------------------------------------------------------------------ #
    #  私有方法
    # ------------------------------------------------------------------ #

    async def _get_raw_detail(self, video_id: str) -> dict | None:
        """获取原始 aweme_detail"""
        params = {"aweme_id": video_id, "aid": "6383"}
        headers = {**_HEADERS}
        if self._cookie:
            headers["Cookie"] = self._cookie
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(_DETAIL_API, params=params, headers=headers)
                return resp.json().get("aweme_detail")
        except Exception:
            return None
