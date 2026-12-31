"""市场驾驶舱公共 HTTP 连接池、常量与基础工具。"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.services.datasource.cache import get_cache
from app.services.datasource.fetcher import (
    close_shared_client as _close_fetcher_client,
    fetch_json as _fetcher_json,
    fetch_json_with_meta as _fetcher_json_with_meta,
    fetch_text as _fetcher_text,
    get_shared_client as _get_fetcher_client,
)

_TIMEOUT = 10.0
_EM_REFERER = "https://quote.eastmoney.com/"
_EM_HOST = "https://82.push2.eastmoney.com"
_EM_HOSTS = (
    "https://82.push2.eastmoney.com",
    "https://push2delay.eastmoney.com",
    "https://push2.eastmoney.com",
)
_BJ_TZ = timezone(timedelta(hours=8))
DATA_DIR = str(Path(__file__).resolve().parents[2] / "data")


def _get_client() -> httpx.AsyncClient:
    """复用数据源层统一连接池，避免每次行情代理请求都重新 TLS 握手。"""
    return _get_fetcher_client(timeout=_TIMEOUT)


async def close_shared_client() -> None:
    await _close_fetcher_client()


def _num(v) -> float:
    try:
        f = float(v)
        return f if f == f else 0.0  # NaN -> 0
    except (TypeError, ValueError):
        return 0.0


def _bj_today() -> str:
    return datetime.now(_BJ_TZ).strftime("%Y-%m-%d")


async def _get_json(url: str, referer: str | None = None, *, scope: str | None = None) -> dict:
    return await _fetcher_json(
        url,
        referer=referer,
        timeout=_TIMEOUT,
        retries=1,
        fallback_curl=True,
        scope=scope,
    )


async def _em_get_json_with_meta(
    path_and_query: str,
    *,
    scope: str = "em_push2",
    cache_key: str | None = None,
    soft_ttl: float = 20.0,
    max_age: float = 300.0,
) -> dict:
    """东财 push2 多节点容错请求（带单节点半开熔断与软/硬 TTL 过期 provenance 标注）。"""
    async def _probe_hosts() -> tuple[dict, str]:
        last_exc: Exception | None = None
        for host in _EM_HOSTS:
            try:
                res = await _fetcher_json_with_meta(
                    f"{host}{path_and_query}",
                    referer=_EM_REFERER,
                    timeout=_TIMEOUT,
                    retries=1,
                    fallback_curl=True,
                    scope=scope,
                )
                j = res.get("data")
                if isinstance(j, dict) and j.get("data") is not None:
                    return j, str(res.get("provenance") or host)
            except Exception as exc:
                last_exc = exc
        if last_exc:
            raise last_exc
        return {}, _EM_HOSTS[0]

    if not cache_key:
        j, prov = await _probe_hosts()
        return {"data": j, "is_stale": False, "provenance": prov, "age_s": 0.0, "cache_state": "live"}

    chosen_prov = {"val": _EM_HOSTS[0]}

    async def _do_cached() -> dict:
        j, prov = await _probe_hosts()
        chosen_prov["val"] = prov
        return j

    data, meta = await get_cache().cached_with_meta(
        cache_key, soft_ttl, _do_cached, max_age=max_age, source="eastmoney_push2",
    )
    if meta.get("cache_state") == "miss_live":
        meta["provenance"] = chosen_prov["val"]
        entry = get_cache()._store.get(cache_key)
        if entry is not None:
            entry.provenance = chosen_prov["val"]
    return {"data": data, **meta}


async def _em_get_json(path_and_query: str, *, scope: str = "em_push2") -> dict:
    """东财 push2 多节点容错请求（主节点熔断时 0ms 切换备用节点）。"""
    res = await _em_get_json_with_meta(path_and_query, scope=scope)
    return res["data"]


async def _get_text(url: str, referer: str | None = None, gbk: bool = False) -> str:
    return await _fetcher_text(
        url,
        encoding="gbk" if gbk else "utf-8",
        referer=referer,
        timeout=_TIMEOUT,
        retries=1,
        fallback_curl=True,
    )
