"""市场驾驶舱 — AI 行业观察、问财选股与产业链解析。"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote as urlquote

import httpx

from app.services.datasource.cache import get_cache
from .common import DATA_DIR, _BJ_TZ, _TIMEOUT, _bj_today, _get_client, _get_json, _get_text, _num

# ══════════════════════════════════════════════════════════════════════
#  AI 行业观察页（/ai）
# ══════════════════════════════════════════════════════════════════════
_DATA_DIR = DATA_DIR
_OR_DATA_FILE = os.path.join(_DATA_DIR, "openrouter-usage.json")
_AA_HISTORY_FILE = os.path.join(_DATA_DIR, "model-prices.json")


def _read_json_file(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json_file(path: str, data) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except OSError as e:  # 落盘失败不影响主流程
        import logging
        logging.getLogger(__name__).warning("write %s failed: %s", path, e)


# ── TrakToken 支出指数（TTSI，RSS，无需 key） ──────────────
_TTSI_FEED = "https://www.traktoken.com/spend-index/feed.xml"


def _num_or_none(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        f = float(str(v).replace(",", ""))
        return f if f == f else None
    except (TypeError, ValueError):
        return None


async def _fetch_spend_index() -> dict:
    text = await _get_text(_TTSI_FEED, referer="https://www.traktoken.com/")
    points: list[dict] = []
    events: list[dict] = []

    def _strip(tag: str, block: str) -> str:
        m = re.search(rf"<{tag}>([\s\S]*?)</{tag}>", block)
        if not m:
            return ""
        return re.sub(r"<[^>]+>", "", m.group(1)).replace("&amp;", "&").strip()

    for m in re.finditer(r"<item>([\s\S]*?)</item>", text):
        it = m.group(1)
        title = _strip("title", it)
        desc = _strip("description", it)
        dm = re.match(r"(\d{4}-\d{2}-\d{2})", title)
        if not dm:
            continue
        date = dm.group(1)
        ttsi_m = re.search(r"\$([\d.]+)/M", title)
        pct_m = re.search(r"([+-][\d.]+)%", title)

        def _g(pattern: str):
            mm = re.search(pattern, desc)
            return _num_or_none(mm.group(1)) if mm else None

        points.append({
            "date": date,
            "ttsi": float(ttsi_m.group(1)) if ttsi_m else None,
            "pct": float(pct_m.group(1)) if pct_m else None,
            "indexPoint": _g(r"指数点位\s*([\d.]+)"),
            "closed": _g(r"闭源前沿\s*\$([\d.]+)/M"),
            "open": _g(r"开源权重\s*\$([\d.]+)/M"),
            "premium": _g(r"前沿溢价\s*([\d.]+)\s*倍"),
        })
        parts = [p.strip() for p in title.split("·")]
        if len(parts) >= 3 and not parts[2].startswith("TTSI"):
            events.append({"date": date, "text": parts[2]})

    events.reverse()  # RSS 最新在前 → 时间升序
    points.sort(key=lambda p: p["date"])
    return {"points": points, "events": events, "source": "TrakToken TTSI (CC BY 4.0)"}


async def fetch_spend_index() -> dict:
    return await get_cache().cached("cockpit:spendindex", 3600, _fetch_spend_index)


# ── AI 基础设施资本出清与复合 ROI（锚点 + 参数化外推，无需 key） ──
_INFRA_MODEL = {
    "gridAnchors": {2022: 82, 2023: 74, 2024: 68, 2025: 61},
    "capexGrowth": [0.20, 0.05, 0.03, 0.02, 0.01, 0.00, -0.02, -0.02, -0.01, 0.00],
    "costDecline": -0.42,
    "priceDecline": -0.35,
    "priceStableFrom": 2027,
    "priceStableDecline": -0.12,
    "revenueGrowth": [0.30, 0.30, 0.28, 0.25, 0.20, 0.16, 0.13, 0.11, 0.09, 0.08],
    "aiShare": [0.15, 0.25, 0.45, 0.55, 0.62, 0.68, 0.72, 0.76, 0.79, 0.81, 0.83, 0.84, 0.85, 0.85],
    "aiCapexShare": [0.40, 0.50, 0.60, 0.70, 0.80, 0.85, 0.88, 0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98],
}
_INFRA_START = 2022
_INFRA_FORECAST_START = 2027
_INFRA_END = 2035
_CAPEX_ANCHORS = {2022: 146, 2023: 141, 2024: 225, 2025: 317}
_DEP_ANCHORS = {2022: 60, 2023: 70, 2024: 90, 2025: 110}
_CLOUD_REV_ANCHORS = {2022: 146, 2023: 172, 2024: 205, 2025: 260}
_MODELCO_HIST = {2022: 0, 2023: 2, 2024: 6, 2025: 18, 2026: 70, 2027: 110, 2028: 160,
                 2029: 215, 2030: 275, 2031: 330, 2032: 380, 2033: 425, 2034: 465, 2035: 500}
# 售价/成本史锚点（USD / 百万 token，公开估算；2025-2026 由 spend-index 覆盖）
_PRICE_ANCHORS = {2022: 10.0, 2023: 6.0, 2024: 3.5}
_COST_ANCHORS = {2022: 2.0, 2023: 1.0, 2024: 0.5}


def _compute_infra_series(price_hist: dict[int, float]) -> list[dict]:
    M = _INFRA_MODEL
    years = list(range(_INFRA_START, _INFRA_END + 1))
    capex, dep, price, cost, grid, revenue, cloud_rev, actual = {}, {}, {}, {}, {}, {}, {}, {}
    for y in years:
        idx = y - _INFRA_FORECAST_START + 1  # 2027→1 … 2035→9（[0]=2026 当年估算）
        is_forecast = y >= _INFRA_FORECAST_START
        prev = y - 1
        if y == _INFRA_FORECAST_START - 1:  # 2026 当年估算
            capex[y] = round((capex.get(prev) or _CAPEX_ANCHORS.get(prev, 0)) * (1 + M["capexGrowth"][0]))
            dep[y] = round((dep.get(prev) or _DEP_ANCHORS.get(prev, 0)) * 1.15)
            price[y] = price_hist.get(y) or round(price.get(prev, 0) * (1 + M["priceDecline"]), 2)
            cost[y] = round(cost.get(prev, 0) * (1 + M["costDecline"]), 3)
            cloud_rev[y] = _CLOUD_REV_ANCHORS.get(prev, 0) * (1 + M["revenueGrowth"][0])
            grid[y] = max(5, min(100, round((M["gridAnchors"].get(y) or grid.get(prev, 50)) * 0.97, 1)))
        elif is_forecast:
            capex[y] = round(capex[prev] * (1 + M["capexGrowth"][idx]))
            dep[y] = round(dep[prev] * 1.15)
            dec = M["priceStableDecline"] if y >= M["priceStableFrom"] else M["priceDecline"]
            price[y] = round(price[prev] * (1 + dec), 2)
            cost[y] = round(cost[prev] * (1 + M["costDecline"]), 3)
            cloud_rev[y] = cloud_rev[prev] * (1 + M["revenueGrowth"][idx])
            grid[y] = max(5, min(100, round(grid[prev] + 6.5, 1)))
        else:  # 历史段
            capex[y] = _CAPEX_ANCHORS.get(y, 0)
            dep[y] = _DEP_ANCHORS.get(y, 0)
            # 缺锚点年份（如 2025）从上一年按模型衰减率推导，避免 None 传导到 2026 分支
            if price_hist.get(y) is not None:
                price[y] = price_hist.get(y)
            elif y in _PRICE_ANCHORS:
                price[y] = _PRICE_ANCHORS[y]
            else:
                price[y] = round((price.get(prev) or 0) * (1 + M["priceDecline"]), 2)
            cost[y] = _COST_ANCHORS.get(y) if y in _COST_ANCHORS else round((cost.get(prev) or 0) * (1 + M["costDecline"]), 3)
            cloud_rev[y] = _CLOUD_REV_ANCHORS.get(y, 0)
            grid[y] = M["gridAnchors"].get(y, 50)
        share_idx = y - _INFRA_START
        ai_rev = cloud_rev[y] * M["aiShare"][share_idx] + _MODELCO_HIST.get(y, 0)
        revenue[y] = round(ai_rev)
        actual[y] = not is_forecast

    out = []
    for y in years:
        ai_cap = capex[y] * M["aiCapexShare"][y - _INFRA_START]
        roi = round((revenue[y] - ai_cap) / ai_cap * 100, 1) if ai_cap > 0 else 0.0
        out.append({
            "year": y, "capexB": capex[y], "depB": dep[y],
            "pricePerM": price[y], "costPerM": cost[y], "grid": grid[y],
            "revenueB": revenue[y], "roiPct": roi, "actual": actual[y],
        })
    return out


async def _fetch_ai_infra() -> dict:
    price_hist: dict[int, float] = {}
    spend_err = None
    try:
        spend = await _fetch_spend_index()
        by_year: dict[str, list[float]] = {}
        for p in spend.get("points") or []:
            closed = p.get("closed")
            if not closed:
                continue
            y = str(p.get("date") or "")[:4]
            by_year.setdefault(y, []).append(closed)
        for ys in ("2025", "2026"):
            vals = by_year.get(ys)
            if vals:
                price_hist[int(ys)] = round(sum(vals) / len(vals), 2)
    except Exception as e:  # noqa: BLE001
        spend_err = str(e)

    series = _compute_infra_series(price_hist)
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "series": series,
        "sources": {
            "sec": {"ok": False, "err": "SEC 未接入，采用锚点估算"},
            "token": {"ok": False, "err": "token-prices 未接入，采用锚点估算"},
            "ppi": {"ok": False, "err": "FRED PPI 未接入"},
            "spend": {"ok": bool(price_hist), "err": spend_err} if spend_err or not price_hist else {"ok": True},
        },
        "notes": [
            "capex/dep: 四家云巨头 SEC 10-K 锚点估算，预测为模型外推",
            "pricePerM: 2022-2024 定价史锚点，2025-2026 spend-index 闭源前沿实测，2027+ 稳定外推",
            "roiPct: 年度 AI 专项 ROI =（AI 收入 - AI capex）/ AI capex（估算口径）",
            "grid: LBNL 年度锚点 + 模型外推（合成指数，非官方）",
        ],
    }


async def fetch_ai_infra() -> dict:
    return await get_cache().cached("cockpit:aiinfra", 3600, _fetch_ai_infra)


# ── OpenRouter 大模型 Token 消耗量（厂商聚合，需 OPENROUTER_API_KEY） ──
_OR_VENDOR_MAP = {
    "openai": "OpenAI", "anthropic": "Anthropic", "google": "Google", "deepseek": "DeepSeek",
    "qwen": "通义千问", "minimax": "MiniMax", "z-ai": "智谱GLM", "moonshotai": "月之暗面",
    "stepfun": "阶跃星辰", "xiaomi": "小米", "tencent": "腾讯", "nvidia": "NVIDIA",
    "meta-llama": "Meta", "mistralai": "Mistral", "cohere": "Cohere", "x-ai": "xAI",
    "poolside": "Poolside", "meituan": "美团", "nex-agi": "nex-agi", "inclusionai": "inclusionai",
    "bytedance": "字节跳动", "baai": "BAAI", "perplexity": "Perplexity",
}
_OR_COUNTRY_CN = {"腾讯", "小米", "DeepSeek", "智谱GLM", "月之暗面", "MiniMax", "阶跃星辰",
                  "通义千问", "美团", "nex-agi", "字节跳动", "BAAI"}
_OR_COUNTRY_US = {"OpenAI", "Anthropic", "Google", "Meta", "NVIDIA", "xAI", "Cohere",
                  "Poolside", "inclusionai", "Perplexity"}


def _or_vendor(slug: str) -> str:
    if slug == "other":
        return "其他"
    p = slug.split("/")[0]
    return _OR_VENDOR_MAP.get(p, p)


def _or_country(name: str) -> str:
    if name in _OR_COUNTRY_CN:
        return "🇨🇳中国"
    if name in _OR_COUNTRY_US:
        return "🇺🇸美国"
    return "🌍其他"


async def _fetch_openrouter_usage() -> list[dict]:
    from app.core.config import settings
    key = os.getenv("OPENROUTER_API_KEY") or settings.OPENROUTER_API_KEY
    cached = _read_json_file(_OR_DATA_FILE, [])
    cached_dates = {r["date"] for r in cached}

    today = datetime.now(timezone.utc)
    yesterday = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    ranges: list[tuple[str, str]] = []
    earliest = "2025-01-01"
    if not cached:
        span = 200
        s = datetime.strptime(earliest, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        while s < today:
            e = min(s + timedelta(days=span - 1), today - timedelta(days=1))
            ranges.append((s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d")))
            s = s + timedelta(days=span)
    else:
        last = max(r["date"] for r in cached)
        nxt = (datetime.strptime(last, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        if nxt < yesterday:
            ranges.append((nxt, yesterday))

    if not ranges:
        return cached
    if not key:
        if cached:
            return cached
        raise RuntimeError("未配置 OPENROUTER_API_KEY")

    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=120.0, headers=headers) as client:
        for start, end in ranges:
            url = f"https://openrouter.ai/api/v1/datasets/rankings-daily?start_date={start}&end_date={end}"
            resp = await client.get(url)
            resp.raise_for_status()
            rows = (resp.json() or {}).get("data") or []
            by_dv: dict[str, dict[str, int]] = {}
            for r in rows:
                dt = r.get("date")
                if not dt or dt in cached_dates:
                    continue
                v = _or_vendor(r.get("model_permaslug", ""))
                by_dv.setdefault(dt, {})
                try:
                    tok = int(round(float(r.get("total_tokens") or 0)))
                except (TypeError, ValueError):
                    tok = 0
                by_dv[dt][v] = by_dv[dt].get(v, 0) + tok
            for dt, vmap in by_dv.items():
                total = sum(vmap.values()) or 1
                providers = sorted(
                    ({"name": n, "tokens": t, "pct": round(t * 10000 / total) / 100} for n, t in vmap.items()),
                    key=lambda x: -x["tokens"],
                )
                by_country: dict[str, int] = {}
                for p in providers:
                    by_country[_or_country(p["name"])] = by_country.get(_or_country(p["name"]), 0) + p["tokens"]
                countries = sorted(
                    ({"name": n, "tokens": t, "pct": round(t * 10000 / total) / 100} for n, t in by_country.items()),
                    key=lambda x: -x["tokens"],
                )
                cached.append({"date": dt, "total": total, "providers": providers, "countries": countries})

    cached.sort(key=lambda r: r["date"])
    _write_json_file(_OR_DATA_FILE, cached)
    return cached


async def fetch_openrouter_usage() -> list[dict]:
    return await get_cache().cached("cockpit:orusage", 3600, _fetch_openrouter_usage)


# ── Artificial Analysis 全模型定价（需 ARTIFICIAL_ANALYSIS_API_KEY） ──
async def _fetch_aa_models() -> dict:
    from app.core.config import settings
    key = os.getenv("ARTIFICIAL_ANALYSIS_API_KEY") or settings.ARTIFICIAL_ANALYSIS_API_KEY
    history: dict = _read_json_file(_AA_HISTORY_FILE, {})
    if not key:
        if history:
            models = []
            for slug, h in history.items():
                pts = h.get("points") or []
                last = pts[-1] if pts else {}
                task = intel = None
                for p in reversed(pts):
                    if p.get("task") is not None and task is None:
                        task = p["task"]
                    if p.get("intel") is not None and intel is None:
                        intel = p["intel"]
                    if task is not None and intel is not None:
                        break
                if last.get("i") is None and last.get("o") is None:
                    continue
                models.append({
                    "slug": slug, "name": h.get("name", slug), "vendor": h.get("vendor", ""),
                    "release": "", "intel": intel, "input": last.get("i"), "output": last.get("o"),
                    "cacheHit": None, "taskCost": task,
                })
            if models:
                return {"models": models, "history": history, "source": "本地快照（未配置 AA key）"}
        raise RuntimeError("未配置 ARTIFICIAL_ANALYSIS_API_KEY")

    models: list[dict] = []
    headers = {"x-api-key": key, "Referer": "https://artificialanalysis.ai/", "User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=_TIMEOUT, headers=headers) as client:
        page, has_more = 1, True
        while has_more and page <= 4:
            resp = await client.get(
                f"https://artificialanalysis.ai/api/v2/language/models/free?page={page}&page_size=200")
            resp.raise_for_status()
            j = resp.json()
            for d in j.get("data") or []:
                intel_cost = d.get("artificial_analysis_intelligence_index_cost") or {}
                pricing = d.get("pricing") or {}
                models.append({
                    "slug": d.get("slug"), "name": d.get("name"),
                    "vendor": (d.get("model_creator") or {}).get("name", ""),
                    "release": d.get("release_date", ""),
                    "intel": (d.get("evaluations") or {}).get("artificial_analysis_intelligence_index"),
                    "input": pricing.get("price_1m_input_tokens"),
                    "output": pricing.get("price_1m_output_tokens"),
                    "cacheHit": pricing.get("price_1m_cache_hit_tokens"),
                    "taskCost": (intel_cost.get("cost_per_task") or {}).get("total_cost"),
                })
            has_more = (j.get("pagination") or {}).get("has_more") is True
            page += 1

    today = _bj_today()
    for m in models:
        if m["input"] is None and m["output"] is None:
            continue
        arr = history.setdefault(m["slug"], {"name": m["name"], "vendor": m["vendor"], "points": []})
        pts = arr["points"]
        if pts and pts[-1].get("t") == today:
            pts[-1].update({"i": m["input"], "o": m["output"], "task": m["taskCost"], "intel": m["intel"]})
        else:
            pts.append({"t": today, "i": m["input"], "o": m["output"], "task": m["taskCost"], "intel": m["intel"]})
        if len(pts) > 730:
            del pts[: len(pts) - 730]
    _write_json_file(_AA_HISTORY_FILE, history)
    return {"models": models, "history": history, "source": "Artificial Analysis free API"}


async def fetch_aa_models() -> dict:
    return await get_cache().cached("cockpit:aamodels", 24 * 3600, _fetch_aa_models)


# ══════════════════════════════════════════════════════════════════════
#  产业链 · 问财智能选股（iWenCai，需 IWENCAI_API_KEY）+ 产业链文本解析（本地正则）
# ══════════════════════════════════════════════════════════════════════
def _to_market6(code: str) -> str:
    """6 位代码 → 腾讯前缀代码（sh/sz/bj + 6 位）。"""
    c = re.sub(r"\D", "", code)[-6:].rjust(6, "0")
    if c[0] == "6":
        return "sh" + c
    if c[0] in ("4", "8") or c[:3] in ("920",):
        return "bj" + c
    return "sz" + c


def _parse_maybe_number(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def _iw_pick_value(obj: dict, matchers: list[str]):
    for k, v in (obj or {}).items():
        if any(m in k for m in matchers):
            return v
    return None


def _iw_pick_ratio_value(obj: dict):
    for k, v in (obj or {}).items():
        if ("/" in k or "除以" in k) and ("成交额" in k or "成交金额" in k):
            return v
    return _iw_pick_value(obj, ["放量倍数", "成交额放量", "成交金额放量"])


def _iw_pick_dated_value(obj: dict, base_names: list[str], target_days: float, fallbacks: list[str] | None = None):
    """问财列名带查询日期区间（如 平均成交额[20260715-20260717]），按基础名 + 日期跨度就近匹配。"""
    fallbacks = fallbacks or []
    best = None
    best_diff = float("inf")
    plain = None

    def _day(s: str) -> float:
        from datetime import datetime as _dt
        return _dt(int(s[0:4]), int(s[4:6]), int(s[6:8])).timestamp()

    for k, v in (obj or {}).items():
        m = re.match(r"^(.+?)\[(\d{8})-(\d{8})\]", k)
        if m and m.group(1) in base_names:
            span = (_day(m.group(3)) - _day(m.group(2))) / 86400 + 1
            diff = abs(span - target_days)
            if diff < best_diff:
                best_diff = diff
                best = v
        elif not m and any(f in k for f in fallbacks):
            plain = v
    return best if best is not None else plain


def _normalize_iwencai_stock(item: dict) -> dict:
    return {
        "code": str(item.get("股票代码") or item.get("code") or ""),
        "name": str(item.get("股票简称") or item.get("name") or ""),
        "price": _parse_maybe_number(item.get("最新价") if item.get("最新价") is not None else item.get("price")),
        "pct": _parse_maybe_number(
            item.get("最新涨跌幅") if item.get("最新涨跌幅") is not None
            else (_iw_pick_value(item, ["涨跌幅"]) if _iw_pick_value(item, ["涨跌幅"]) is not None else item.get("pct"))),
        "ratio": _parse_maybe_number(_iw_pick_ratio_value(item)),
        "avgAmount3": _parse_maybe_number(_iw_pick_dated_value(
            item, ["平均成交额", "区间日均成交额", "最近3日区间日均成交额"], 3,
            ["最近3日区间日均成交额", "最近3日平均成交金额", "成交额平均值"])),
        "avgAmount20": _parse_maybe_number(_iw_pick_dated_value(
            item, ["平均成交额", "区间日均成交额", "前20日区间日均成交额"], 28,
            ["前20日区间日均成交额", "前20日平均成交金额"])),
        "rangePct5": _parse_maybe_number(_iw_pick_dated_value(item, ["涨跌幅"], 5, ["最近5日区间涨跌幅"])),
    }


def _iwencai_error_from_text(text: str, is_json: bool = False) -> Exception:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if "次数已用完" in clean:
        return RuntimeError("IWENCAI_QUOTA_EXHAUSTED: 问财今日次数已用完")
    if any(x in clean for x in ("Invalid", "Unauthorized", "鉴权", "权限")):
        return RuntimeError("IWENCAI_AUTH_FAILED: 问财鉴权失败")
    import logging
    logging.getLogger(__name__).warning("[iwencai] upstream: %s", clean[:160])
    return RuntimeError("IWENCAI_HTTP_ERROR: 问财服务异常" if is_json else "IWENCAI_NON_JSON: 问财返回非JSON响应")


async def _fetch_mystery_select(query: str, limit: int, page: int) -> dict:
    import secrets
    from app.core.config import settings
    api_key = os.getenv("IWENCAI_API_KEY") or settings.IWENCAI_API_KEY
    if not api_key:
        raise RuntimeError("问财未配置 API Key（请在 .env 配置 IWENCAI_API_KEY）")
    base = (os.getenv("IWENCAI_BASE_URL") or settings.IWENCAI_BASE_URL).rstrip("/")
    trace_id = secrets.token_hex(32)
    payload = {
        "query": query,
        "page": str(max(1, page)),
        "limit": str(min(max(limit, 1), 80)),
        "is_cache": "1",
        "expand_index": "true",
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Claw-Call-Type": "normal",
        "X-Claw-Skill-Id": "hithink-astock-selector",
        "X-Claw-Skill-Version": "1.0.0",
        "X-Claw-Plugin-Id": "none",
        "X-Claw-Plugin-Version": "none",
        "X-Claw-Trace-Id": trace_id,
    }
    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        resp = await client.post(f"{base}/v1/query2data", json=payload)
        text = resp.text
        try:
            j = json.loads(text)
        except ValueError:
            raise _iwencai_error_from_text(text)
        if resp.status_code >= 400:
            err = j.get("error") if isinstance(j, dict) else ""
            raw = err if isinstance(err, str) else (
                (err or {}).get("message") if isinstance(err, dict) else "") or (j.get("message") if isinstance(j, dict) else "")
            raise _iwencai_error_from_text(raw, is_json=True)
    datas = j.get("datas") if isinstance(j.get("datas"), list) else (j.get("data") if isinstance(j.get("data"), list) else [])
    return {
        "query": query,
        "total": int(j.get("code_count") or len(datas) or 0),
        "rows": [_normalize_iwencai_stock(d) for d in datas],
    }


async def fetch_mystery_select(query: str, limit: int = 30, page: int = 1) -> dict:
    return await get_cache().cached(
        f"cockpit:mystery:{query}:{limit}:{page}", 60, lambda: _fetch_mystery_select(query, limit, page))


# ── 产业链文本解析（本地正则，无需 LLM） ──
_CHAIN_SECTION_HEADERS = [
    {"key": "上游", "name": "上游·材料/设备", "desc": "原材料、设备与零部件等上游环节"},
    {"key": "中游", "name": "中游·制造/封测", "desc": "代工、制造与封测等中游环节"},
    {"key": "下游", "name": "下游·应用/终端", "desc": "应用、终端与整车等下游客群"},
]
_CHAIN_SEG_KEYWORDS = [
    ["材料", "设备", "原料", "矿产", "化工", "硅", "锂", "稀土", "靶材", "晶圆", "气体", "试剂", "新材", "半导体", "芯片", "元器件", "元件", "部件", "模组"],
    ["代工", "制造", "封测", "组装", "加工", "铸造", "冶炼", "封装", "测试", "PCB", "面板", "光伏", "绿能", "电池", "电芯", "电机", "集成", "系统"],
    ["应用", "终端", "整车", "车企", "汽车", "消费", "手机", "电脑", "服务器", "机器人", "无人机", "储能", "运营", "服务", "互联网", "平台", "AI", "智能", "数据", "软件", "方案", "车"],
]


def _chain_stocks_from_text(text: str) -> list[dict]:
    results: list[dict] = []
    seen: set[str] = set()

    def _prefixed(code: str) -> str:
        return _to_market6(code)

    # 格式1：中文名称（CODE.SH/SZ/BJ）或 中文名称(CODE)
    for m in re.finditer(r"([\u4e00-\u9fa5]{2,6})[（(]\s*(?:sh|sz|bj)?(\d{6})[^）)]*[）)]", text, re.IGNORECASE):
        code = _prefixed(m.group(2))
        key = f"{code}:{m.group(1)}"
        if key not in seen:
            seen.add(key)
            results.append({"code": code, "name": m.group(1)})
    # 格式2：CODE.SH/SZ/BJ 中文名称 或 CODE 中文名称
    for m in re.finditer(r"(?:sh|sz|bj)?(\d{6})\s*([\u4e00-\u9fa5]{2,6})", text, re.IGNORECASE):
        code = _prefixed(m.group(1))
        key = f"{code}:{m.group(2)}"
        if key not in seen:
            seen.add(key)
            results.append({"code": code, "name": m.group(2)})
    return results


def handle_chain_parse(name: str = "", content: str = "") -> dict:
    warnings: list[str] = []
    if not content.strip():
        return {"name": name, "source": "local", "segments": [], "warnings": ["content is empty"]}

    # 按段落标题切分（上游/中游/下游）
    lines = content.split("\n")
    current_section = -1
    section_texts = ["", "", ""]
    for line in lines:
        trimmed = line.strip()
        for i, h in enumerate(_CHAIN_SECTION_HEADERS):
            if h["key"] in trimmed and ("上游" in trimmed or "中游" in trimmed or "下游" in trimmed):
                if len(trimmed) < 20 or not re.search(r"[\u4e00-\u9fa5]{2,6}[（(]\s*\d{4}", trimmed):
                    current_section = i
                    break
        if 0 <= current_section < 3:
            if h["key"] not in trimmed or len(trimmed) < 15:  # noqa: B023 - h 为最后命中项，与 JS 版一致
                section_texts[current_section] += "\n" + trimmed

    segments = []
    for i, h in enumerate(_CHAIN_SECTION_HEADERS):
        stocks = _chain_stocks_from_text(section_texts[i]) if section_texts[i] else []
        segments.append({"name": h["name"], "desc": h["desc"], "stocks": stocks[:10]})

    total_by_sections = sum(len(s["stocks"]) for s in segments)

    # 段落切分不理想时，回退：全文提取 + 关键词分配
    if total_by_sections < 3:
        all_stocks = _chain_stocks_from_text(content)
        if not all_stocks:
            return {"name": name, "source": "local", "segments": [], "warnings": ["未从文本中提取到任何A股股票"]}
        unassigned = list(all_stocks)
        fallback_segments: list[list[dict]] = []
        for kws in _CHAIN_SEG_KEYWORDS:
            stocks: list[dict] = []
            for i in range(len(unassigned) - 1, -1, -1):
                if len(stocks) >= 10:
                    break
                if any(kw in unassigned[i]["name"] for kw in kws):
                    stocks.append(unassigned[i])
                    unassigned.pop(i)
            stocks.reverse()
            fallback_segments.append(stocks)
        if 0 < len(unassigned) < len(all_stocks):
            warnings.append(f"{len(unassigned)} 只股票未能匹配产业链关键词: " + "、".join(s["name"] for s in unassigned))
        return {
            "name": name, "source": "local",
            "segments": [
                {"name": h["name"], "desc": h["desc"], "stocks": fallback_segments[i]}
                for i, h in enumerate(_CHAIN_SECTION_HEADERS)
            ],
            "warnings": warnings,
        }

    return {"name": name, "source": "local", "segments": segments, "warnings": warnings}
