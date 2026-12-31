"""免密钥实时行情适配器（腾讯主源 + 新浪兜底）。

选型说明（本机实测）：
- 腾讯 qt.gtimg.cn        ✅ 可用，返回 88 字段，含 14 位快照时间
- 新浪 hq.sinajs.cn       ✅ 可用，需带 Referer，兜底用
- 东财 push2/push2his     ❌ 本机返回空/连接被断，故未采用

与既有 Tushare 日线互补：Tushare 只有收盘后的日线，本源提供盘中快照，
且**无需密钥、不耗配额**，适合做行情兜底与「最新交易日」校准。

取数统一经 `get_cache()`，因此天然具备 in-flight 合并与失败退避。
"""
from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.datasource.base import (
    Category, DataSource, DataSourceMeta, HealthResult, HealthStatus,
)
from app.services.datasource.cache import get_cache
from app.services.datasource.fetcher import fetch_text

# 默认探活/预览标的：上证指数、深证成指、沪深300
DEFAULT_SYMBOLS = ["sh000001", "sz399001", "sh000300"]

_TENCENT_URL = "https://qt.gtimg.cn/q={codes}"
_SINA_URL = "https://hq.sinajs.cn/list={codes}"
_SINA_HEADERS = {"Referer": "https://finance.sina.com.cn"}
_TIMEOUT = 8.0


def _fmt_snapshot_time(raw: str) -> str | None:
    """腾讯的 14 位时间 20260814161401 → 2026-08-14 16:14:01"""
    if not raw or len(raw) != 14 or not raw.isdigit():
        return None
    return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]} {raw[8:10]}:{raw[10:12]}:{raw[12:14]}"


def _to_float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


async def _fetch_tencent(codes: list[str]) -> list[dict]:
    """腾讯行情：v_sh000001="1~上证指数~000001~价格~昨收~今开~..."; """
    url = _TENCENT_URL.format(codes=",".join(codes))
    text = await fetch_text(url, encoding="gbk", timeout=_TIMEOUT, retries=1, fallback_curl=True)

    out: list[dict] = []
    for line in text.split(";"):
        line = line.strip()
        if not line or "=" not in line:
            continue
        _, _, payload = line.partition("=")
        parts = payload.strip().strip('"').split("~")
        if len(parts) < 6:
            continue
        # 快照时间：字段位置在不同标的间不完全一致，按「14 位数字」定位更稳
        snapshot = next(
            (_fmt_snapshot_time(p) for p in parts if p.isdigit() and len(p) == 14), None
        )
        out.append({
            "name": parts[1],
            "code": parts[2],
            "price": _to_float(parts[3]),
            "prev_close": _to_float(parts[4]),
            "open": _to_float(parts[5]),
            "snapshot_time": snapshot,
            "source": "tencent",
        })
    return out


async def _fetch_sina(codes: list[str]) -> list[dict]:
    """新浪行情兜底：var hq_str_sh000001="名称,今开,昨收,现价,最高,最低,...,日期,时间";"""
    url = _SINA_URL.format(codes=",".join(codes))
    text = await fetch_text(
        url, encoding="gbk", headers=_SINA_HEADERS, timeout=_TIMEOUT, retries=1, fallback_curl=True
    )

    out: list[dict] = []
    for line in text.split(";"):
        line = line.strip()
        if not line or "=" not in line:
            continue
        head, _, payload = line.partition("=")
        parts = payload.strip().strip('"').split(",")
        if len(parts) < 4:
            continue
        code = head.strip().replace("var hq_str_", "")
        snapshot = None
        if len(parts) >= 32 and parts[30] and parts[31]:
            snapshot = f"{parts[30]} {parts[31]}"
        out.append({
            "name": parts[0],
            "code": code,
            "price": _to_float(parts[3]),
            "prev_close": _to_float(parts[2]),
            "open": _to_float(parts[1]),
            "snapshot_time": snapshot,
            "source": "sina",
        })
    return out


async def _fetch_with_fallback(codes: list[str]) -> dict:
    """腾讯优先，失败或空则回退新浪；记录实际生效来源与降级原因。"""
    try:
        rows = await _fetch_tencent(codes)
        if rows:
            return {"rows": rows, "source": "tencent", "fallback_reason": None}
        reason = "腾讯返回空"
    except Exception as e:
        reason = f"腾讯失败: {type(e).__name__}"

    rows = await _fetch_sina(codes)
    return {"rows": rows, "source": "sina", "fallback_reason": reason}


class RealtimeQuoteSource(DataSource):
    supports_preview = True

    meta = DataSourceMeta(
        id="realtime_quote",
        name="实时行情（免密钥）",
        provider="腾讯 qt.gtimg.cn / 新浪 hq.sinajs.cn",
        category=Category.QUOTE,
        description="盘中实时快照，双上游自动兜底；无需密钥、不消耗配额，可校准最新交易日",
        needs_key=False,
        default_ttl=10,  # 行情高频，短 TTL + in-flight 合并即可挡住突发并发
        endpoints=["qt.gtimg.cn/q={codes}", "hq.sinajs.cn/list={codes}"],
        consumers=["行情兜底", "最新交易日校准", "数据源页预览"],
    )

    async def fetch(self, db: AsyncSession, **params) -> dict:
        """取指定标的实时行情；经缓存层，按 effective_ttl 复用（TTL=0 时跳过缓存）。"""
        raw = params.get("symbols") or DEFAULT_SYMBOLS
        codes = [c.strip() for c in (raw.split(",") if isinstance(raw, str) else raw) if c.strip()]
        codes = codes[:20] or DEFAULT_SYMBOLS
        ttl = self.effective_ttl
        if ttl <= 0:
            return await _fetch_with_fallback(codes)
        key = f"{self.meta.id}:quote:{','.join(sorted(codes))}"
        return await get_cache().cached(key, ttl, lambda: _fetch_with_fallback(codes))

    async def _check(self, db: AsyncSession) -> HealthResult:
        try:
            data = await asyncio.wait_for(
                _fetch_with_fallback(DEFAULT_SYMBOLS), timeout=12
            )
        except asyncio.TimeoutError:
            return HealthResult(status=HealthStatus.FAILED, message="双上游均探活超时")

        rows = data["rows"]
        if not rows:
            return HealthResult(status=HealthStatus.FAILED, message="双上游均返回空数据")

        # 取最新快照时间作为上游数据时间
        times = sorted(r["snapshot_time"] for r in rows if r.get("snapshot_time"))
        upstream_time = times[-1] if times else None
        extra = {
            "active_source": data["source"],
            "symbol_count": len(rows),
            "sample": ", ".join(
                f"{r['name']} {r['price']}" for r in rows[:3] if r.get("price") is not None
            ),
        }

        # 走了兜底说明主源有问题，属降级
        if data["fallback_reason"]:
            extra["fallback_reason"] = data["fallback_reason"]
            return HealthResult(
                status=HealthStatus.DEGRADED,
                message=f"主源不可用（{data['fallback_reason']}），已回退新浪",
                upstream_time=upstream_time,
                extra=extra,
            )

        return HealthResult(
            status=HealthStatus.OK,
            message=f"腾讯主源正常，取到 {len(rows)} 个标的快照",
            upstream_time=upstream_time,
            extra=extra,
        )
