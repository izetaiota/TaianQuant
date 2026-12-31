"""巨潮资讯（cninfo.com.cn）A 股上市公司公告检索与 PDF 摘要抽取器

仅针对沪深北 A 股标的：
- 通过巨潮 `szse_stock.json` 解析股票对应的 `orgId`（带进程内缓存）；
- 调用 `hisAnnouncement/query` 获取近期正式公司公告清单与 PDF 直链；
- 可选下载前 N 份公告 PDF 并复用 `extract_pdf_text` 提取正文首段摘要，供投研工具台与证据目录 `e-notice` 使用。
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from app.services.datasource.cninfo_etf_holders import extract_pdf_text

logger = logging.getLogger(__name__)

_CNINFO_STOCK_LIST_URL = "https://www.cninfo.com.cn/new/data/szse_stock.json"
_CNINFO_QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
_CNINFO_STATIC_BASE = "https://static.cninfo.com.cn/"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.cninfo.com.cn/",
}

_stock_org_cache: dict[str, str] | None = None
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_title(raw: str) -> str:
    return _HTML_TAG_RE.sub("", raw or "").strip()


async def _get_stock_org_map(client: httpx.AsyncClient) -> dict[str, str]:
    global _stock_org_cache
    if _stock_org_cache is not None:
        return _stock_org_cache
    try:
        r = await client.get(_CNINFO_STOCK_LIST_URL, headers=_HEADERS)
        r.raise_for_status()
        rows = r.json().get("stockList") or []
        _stock_org_cache = {
            str(x.get("code")): str(x.get("orgId"))
            for x in rows
            if x.get("code") and x.get("orgId")
        }
    except Exception as exc:
        logger.debug("[cninfo_notices] szse_stock.json 加载失败: %s", exc)
        _stock_org_cache = {}
    return _stock_org_cache


async def fetch_cninfo_stock_notices(
    ts_code: str,
    *,
    days: int = 90,
    limit: int = 8,
    keyword: str | None = None,
    fetch_pdf_excerpt: bool = False,
    excerpt_limit: int = 2,
    excerpt_chars: int = 800,
    timeout: float = 10.0,
) -> list[dict[str, Any]]:
    """检索单只 A 股近期巨潮公告列表；可选拉取最新几份 PDF 正文片段。"""
    code = ts_code.strip().upper().split(".")[0]
    if not code or not code.isdigit():
        return []

    end_dt = date.today()
    start_dt = end_dt - timedelta(days=max(1, days))
    se_date = f"{start_dt.isoformat()}~{end_dt.isoformat()}"

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            org_map = await _get_stock_org_map(client)
            org_id = org_map.get(code)
            if not org_id:
                return []

            payload = {
                "pageNum": 1,
                "pageSize": min(30, max(10, limit * 2)),
                "column": "szse",
                "tabName": "fulltext",
                "stock": f"{code},{org_id}",
                "searchkey": (keyword or "").strip(),
                "seDate": se_date,
                "isHLtitle": "false",
            }
            resp = await client.post(_CNINFO_QUERY_URL, data=payload, headers=_HEADERS)
            resp.raise_for_status()
            anns = resp.json().get("announcements") or []

            items: list[dict[str, Any]] = []
            for a in anns:
                title = _clean_title(str(a.get("announcementTitle") or ""))
                adj_url = str(a.get("adjunctUrl") or "").lstrip("/")
                if not title or not adj_url:
                    continue
                ann_ms = a.get("announcementTime")
                ann_dt = (
                    datetime.fromtimestamp(int(ann_ms) / 1000).strftime("%Y-%m-%d")
                    if ann_ms else str(end_dt)
                )
                pdf_url = f"{_CNINFO_STATIC_BASE}{adj_url}"
                excerpt: str | None = None
                if fetch_pdf_excerpt and len(items) < excerpt_limit and pdf_url.lower().endswith(".pdf"):
                    try:
                        pdf_r = await client.get(pdf_url, headers=_HEADERS)
                        if pdf_r.status_code == 200 and pdf_r.content:
                            raw_txt = " ".join(extract_pdf_text(pdf_r.content).split())
                            excerpt = raw_txt[:excerpt_chars] if raw_txt else None
                    except Exception as exc:
                        logger.debug("[cninfo_notices] PDF 正文抽取失败 %s: %s", pdf_url, exc)

                items.append({
                    "ts_code": ts_code.strip().upper(),
                    "title": title,
                    "ann_date": ann_dt,
                    "category": str(a.get("announcementTypeName") or ""),
                    "pdf_url": pdf_url,
                    "excerpt": excerpt,
                })
                if len(items) >= limit:
                    break
            return items
    except Exception as exc:
        logger.debug("[cninfo_notices] 检索 %s 失败: %s", ts_code, exc)
        return []
