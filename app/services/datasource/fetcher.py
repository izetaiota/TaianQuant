"""统一网络抓取通道 — 共享 httpx 连接池 + 退避重试 + curl 兜底。

设计目标：
1. 全局复用 httpx.AsyncClient 连接池，避免每次请求重新 TLS 握手；
2. 针对瞬态网络故障 / 429 / 5xx 提供有界指数退避重试；
3. 当目标站点因 TLS 指纹或连接重置导致 httpx 失败（且开启 fallback_curl=True）时，
   通过 subprocess exec 调用本机 curl（严格使用参数列表，不使用 shell）进行兜底；
4. 可选透传 cache_key / cache_ttl 走进程内 TTLCache，享受 in-flight 合并与负缓存退避。
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import shutil
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.datasource.cache import UpstreamDegraded, backoff_of, get_cache

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 10.0
_DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}

_SHARED_CLIENT: httpx.AsyncClient | None = None


class SourceDisabledError(RuntimeError):
    """数据源已被停用时抛出的异常"""


class CircuitOpenError(UpstreamDegraded):
    """作用域熔断器开启或已有半开探测在途时抛出的快速失败异常"""


@dataclass
class _BreakerState:
    fail_count: int = 0
    opened_at: float | None = None
    probing: bool = False


class ScopedCircuitBreaker:
    """按 (source_id / host, scope) 维度独立退避并每次仅放行 1 个半开探测请求。"""

    def __init__(self) -> None:
        self._states: dict[str, _BreakerState] = {}

    def acquire(self, scope_key: str) -> bool:
        """申请进入请求作用域。返回是否为半开探测请求；熔断或已有探测在途时抛 CircuitOpenError。"""
        st = self._states.get(scope_key)
        if st is None or st.fail_count <= 0 or st.opened_at is None:
            return False
        cooldown = backoff_of(st.fail_count)
        elapsed = time.monotonic() - st.opened_at
        if elapsed < cooldown:
            raise CircuitOpenError(f"熔断退避中（{scope_key}，剩余 {cooldown - elapsed:.1f}s）")
        if st.probing:
            raise CircuitOpenError(f"半开探测已占锁，拒绝并发穿透（{scope_key}）")
        st.probing = True
        return True

    def record_success(self, scope_key: str) -> None:
        self._states.pop(scope_key, None)

    def record_failure(self, scope_key: str) -> None:
        st = self._states.get(scope_key)
        if st is None:
            st = _BreakerState()
            self._states[scope_key] = st
        st.fail_count += 1
        st.opened_at = time.monotonic()
        st.probing = False

    def release_probe(self, scope_key: str) -> None:
        st = self._states.get(scope_key)
        if st is not None:
            st.probing = False

    def reset(self, scope_key: str | None = None) -> None:
        if scope_key is None:
            self._states.clear()
        else:
            self._states.pop(scope_key, None)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        out: dict[str, dict[str, Any]] = {}
        for k, st in self._states.items():
            cooldown = backoff_of(st.fail_count)
            elapsed = (now - st.opened_at) if st.opened_at is not None else cooldown
            rem = max(0.0, cooldown - elapsed)
            state = "probing" if st.probing else ("open" if rem > 0 else "half_open")
            out[k] = {
                "state": state,
                "fail_count": st.fail_count,
                "cooldown_remaining_s": round(rem, 1),
            }
        return out


_BREAKER = ScopedCircuitBreaker()


def get_circuit_breaker() -> ScopedCircuitBreaker:
    return _BREAKER


def _scope_key(url: str, *, source_id: str | None, scope: str | None) -> str:
    host = urlparse(url).netloc or "default"
    return f"{source_id or host}:{scope or 'default'}"


def get_shared_client(timeout: float = _DEFAULT_TIMEOUT) -> httpx.AsyncClient:
    """获取进程内复用的 httpx.AsyncClient。"""
    global _SHARED_CLIENT
    if _SHARED_CLIENT is None or _SHARED_CLIENT.is_closed:
        _SHARED_CLIENT = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
            headers={"User-Agent": _DEFAULT_UA},
            follow_redirects=True,
        )
    return _SHARED_CLIENT


async def close_shared_client() -> None:
    """停机时优雅关闭共享连接池。"""
    global _SHARED_CLIENT
    if _SHARED_CLIENT is not None and not _SHARED_CLIENT.is_closed:
        await _SHARED_CLIENT.aclose()
    _SHARED_CLIENT = None


def _ensure_source_enabled(source_id: str | None) -> None:
    if not source_id:
        return
    from app.services.datasource.registry import get_registry

    if not get_registry().is_enabled(source_id):
        raise SourceDisabledError(f"数据源 {source_id} 已被停用")


def _build_headers(headers: dict[str, str] | None, referer: str | None) -> dict[str, str]:
    merged: dict[str, str] = {"User-Agent": _DEFAULT_UA}
    if headers:
        merged.update(headers)
    if referer and "Referer" not in merged and "referer" not in merged:
        merged["Referer"] = referer
    return merged


async def _curl_fetch_bytes(
    url: str,
    *,
    headers: dict[str, str],
    timeout: float,
) -> bytes:
    """通过本机 curl 兜底抓取（严格使用 exec 参数列表，避免命令注入）。"""
    curl_bin = shutil.which("curl")
    if not curl_bin:
        raise RuntimeError("系统未安装 curl，无法执行兜底抓取")

    cmd: list[str] = [
        curl_bin,
        "-sS",
        "-L",
        "--fail-with-body",
        "--max-time",
        str(max(1, int(round(timeout)))),
    ]
    for k, v in headers.items():
        cmd.extend(["-H", f"{k}: {v}"])
    cmd.append(url)

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout + 2.0)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise TimeoutError(f"curl 抓取超时（>{timeout}s）: {url}")

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace").strip()[:200]
        raise RuntimeError(f"curl 返回非零状态 {proc.returncode}: {err_msg or url}")
    return stdout


async def _fetch_bytes_once(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str],
    timeout: float,
    retries: int,
    fallback_curl: bool,
    breaker_key: str | None = None,
) -> bytes:
    if breaker_key:
        _BREAKER.acquire(breaker_key)
    client = get_shared_client()
    last_exc: Exception | None = None

    try:
        for attempt in range(retries + 1):
            try:
                resp = await client.get(url, params=params, headers=headers, timeout=timeout)
                if resp.status_code in _RETRYABLE_STATUS and attempt < retries:
                    last_exc = httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}", request=resp.request, response=resp
                    )
                else:
                    resp.raise_for_status()
                    if breaker_key:
                        _BREAKER.record_success(breaker_key)
                    return resp.content
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in _RETRYABLE_STATUS:
                    break

            if attempt < retries:
                delay = min(4.0, 0.35 * (2 ** attempt)) + random.uniform(0.05, 0.2)
                await asyncio.sleep(delay)

        if fallback_curl:
            target_url = str(httpx.URL(url, params=params)) if params else url
            try:
                logger.debug("[fetcher] httpx 失败，切换 curl 兜底: %s (%s)", target_url, last_exc)
                out = await _curl_fetch_bytes(target_url, headers=headers, timeout=timeout)
                if breaker_key:
                    _BREAKER.record_success(breaker_key)
                return out
            except Exception as curl_exc:
                if breaker_key:
                    _BREAKER.record_failure(breaker_key)
                raise RuntimeError(
                    f"httpx 与 curl 均抓取失败（httpx={last_exc}; curl={curl_exc}）"
                ) from curl_exc

        if breaker_key:
            _BREAKER.record_failure(breaker_key)
        assert last_exc is not None
        raise last_exc
    except asyncio.CancelledError:
        if breaker_key:
            _BREAKER.release_probe(breaker_key)
        raise


async def fetch_bytes(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    referer: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    retries: int = 1,
    fallback_curl: bool = False,
    source_id: str | None = None,
    scope: str | None = None,
    cache_key: str | None = None,
    cache_ttl: float | None = None,
    max_age: float | None = None,
) -> bytes:
    """统一抓取原始字节。"""
    _ensure_source_enabled(source_id)
    merged_headers = _build_headers(headers, referer)
    b_key = _scope_key(url, source_id=source_id, scope=scope)
    prov = urlparse(url).netloc or source_id or "upstream"

    async def _do() -> bytes:
        return await _fetch_bytes_once(
            url,
            params=params,
            headers=merged_headers,
            timeout=timeout,
            retries=retries,
            fallback_curl=fallback_curl,
            breaker_key=b_key,
        )

    if cache_key:
        ttl = cache_ttl
        if ttl is None and source_id:
            from app.services.datasource.registry import get_registry

            ttl = get_registry().effective_ttl(source_id)
        effective = 60.0 if ttl is None else float(ttl)
        if effective > 0:
            return await get_cache().cached(cache_key, effective, _do, max_age=max_age, source=prov)
    return await _do()


async def fetch_text(
    url: str,
    *,
    encoding: str = "utf-8",
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    referer: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    retries: int = 1,
    fallback_curl: bool = False,
    source_id: str | None = None,
    scope: str | None = None,
    cache_key: str | None = None,
    cache_ttl: float | None = None,
    max_age: float | None = None,
) -> str:
    """统一抓取文本并按指定编码解码。"""
    raw = await fetch_bytes(
        url,
        params=params,
        headers=headers,
        referer=referer,
        timeout=timeout,
        retries=retries,
        fallback_curl=fallback_curl,
        source_id=source_id,
        scope=scope,
        cache_key=cache_key,
        cache_ttl=cache_ttl,
        max_age=max_age,
    )
    return raw.decode(encoding, errors="replace")


async def fetch_json_with_meta(
    url: str,
    *,
    encoding: str = "utf-8",
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    referer: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    retries: int = 1,
    fallback_curl: bool = False,
    source_id: str | None = None,
    scope: str | None = None,
    cache_key: str | None = None,
    cache_ttl: float | None = None,
    max_age: float | None = None,
) -> dict[str, Any]:
    """统一抓取 JSON 并返回 `{data, is_stale, provenance, age_s, cache_state}` 元信息契约。"""
    _ensure_source_enabled(source_id)
    merged_headers = _build_headers(headers, referer)
    b_key = _scope_key(url, source_id=source_id, scope=scope)
    prov = urlparse(url).netloc or source_id or "upstream"

    async def _do() -> Any:
        raw = await _fetch_bytes_once(
            url,
            params=params,
            headers=merged_headers,
            timeout=timeout,
            retries=retries,
            fallback_curl=fallback_curl,
            breaker_key=b_key,
        )
        return json.loads(raw.decode(encoding, errors="replace"))

    if cache_key:
        ttl = cache_ttl
        if ttl is None and source_id:
            from app.services.datasource.registry import get_registry

            ttl = get_registry().effective_ttl(source_id)
        effective = 60.0 if ttl is None else float(ttl)
        if effective > 0:
            data, meta = await get_cache().cached_with_meta(
                cache_key, effective, _do, max_age=max_age, source=prov,
            )
            return {"data": data, **meta}
    data = await _do()
    return {"data": data, "is_stale": False, "age_s": 0.0, "provenance": prov, "cache_state": "uncached"}


async def fetch_json(
    url: str,
    *,
    encoding: str = "utf-8",
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    referer: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    retries: int = 1,
    fallback_curl: bool = False,
    source_id: str | None = None,
    scope: str | None = None,
    cache_key: str | None = None,
    cache_ttl: float | None = None,
    max_age: float | None = None,
) -> Any:
    """统一抓取 JSON（支持带 cache 复用解码后的结构）。"""
    res = await fetch_json_with_meta(
        url,
        encoding=encoding,
        params=params,
        headers=headers,
        referer=referer,
        timeout=timeout,
        retries=retries,
        fallback_curl=fallback_curl,
        source_id=source_id,
        scope=scope,
        cache_key=cache_key,
        cache_ttl=cache_ttl,
        max_age=max_age,
    )
    return res["data"]
