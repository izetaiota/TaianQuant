"""市场驾驶舱 — A 股行情、资金流、板块、大宗与美债数据源。"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote as urlquote

import httpx

from app.services.datasource.cache import get_cache
from .common import DATA_DIR, _EM_HOST, _EM_REFERER, _TIMEOUT, _em_get_json, _get_client, _get_json, _get_text, _num

# 报价：_fetch_quote_chunk + _parse_tencent_quote_line（60/块并发，GBK，含 wh 外汇短字段）
# 分时：_fetch_minute（wh→东财 USDCNH，us→腾讯 usMinute，其余→通用 minute）


# ── 主力净流入排行（东财 clist，f62 降序） ──────────────
_EM_FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"


async def _fetch_moneyflow_sina(n: int) -> list[dict]:
    """新浪资金流向兜底（当东财 clist 节点 502/断流时启用）。"""
    want_page = max(30, n * 3)
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"MoneyFlow.ssl_bkzj_ssggzj?page=1&num={want_page}&sort=r0_net&asc=0&bankuai=&shougong="
    )
    items = await _get_json(url, referer="https://vip.stock.finance.sina.com.cn/")
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for s in items:
        sym = str(s.get("symbol") or "")
        if not sym.startswith(("sh6", "sz0", "sz3", "bj")):
            continue
        price = _num(s.get("trade"))
        if not s.get("name") or price <= 0:
            continue
        out.append({
            "code": sym[2:],
            "name": s.get("name"),
            "price": price,
            "pct": round(_num(s.get("changeratio")) * 100, 2),
            "net": round(_num(s.get("r0_net")) / 10000, 0),       # 元 -> 万元
            "netRatio": round(_num(s.get("r0_ratio")) * 100, 2),  # 比例 -> %
            "amount": round(_num(s.get("amount")) / 1000, 0),     # 元 -> 千元
        })
        if len(out) >= n:
            break
    return out


async def _fetch_moneyflow(n: int) -> list[dict]:
    fields = "f12,f14,f2,f3,f62,f184,f66,f6,f8"
    try:
        j = await _em_get_json(
            f"/api/qt/clist/get?fid=f62&po=1&pz={n}&pn=1&np=1&fltt=2&invt=2"
            f"&fs={urlquote(_EM_FS)}&fields={fields}"
        )
        diff = (j.get("data") or {}).get("diff") or []
        out: list[dict] = []
        for s in diff:
            if not s.get("f14") or _num(s.get("f2")) <= 0:
                continue
            out.append({
                "code": str(s.get("f12")),
                "name": s.get("f14"),
                "price": _num(s.get("f2")),
                "pct": _num(s.get("f3")),
                "net": round(_num(s.get("f62")) / 10000, 0),      # 元 -> 万元
                "netRatio": _num(s.get("f184")),                   # 主力净占比 %
                "amount": round(_num(s.get("f6")) / 1000, 0),      # 元 -> 千元
            })
        if out:
            return out
    except Exception:
        pass
    return await _fetch_moneyflow_sina(n)


async def fetch_moneyflow(n: int = 15) -> list[dict]:
    n = max(5, min(50, n))
    return await get_cache().cached(f"cockpit:moneyflow:{n}", 30, lambda: _fetch_moneyflow(n))


# ── 板块资金流向（东财：板块榜 + 分钟累计净流入 kline） ──
async def _fetch_board_flow(n: int) -> list[dict]:
    half = max(3, min(10, n // 2))

    async def pick(po: int) -> list[dict]:
        j = await _em_get_json(
            f"/api/qt/clist/get?fid=f62&po={po}&pz={half}&pn=1&np=1&fltt=2&invt=2"
            f"&fs={urlquote('m:90+t:2')}&fields=f12,f14,f62"
        )
        diff = (j.get("data") or {}).get("diff") or []
        return [{"code": b.get("f12"), "name": b.get("f14"), "net": _num(b.get("f62"))} for b in diff]

    ups = await pick(1)
    downs = await pick(0)
    up_codes = {u["code"] for u in ups}
    boards = ups + [d for d in downs if d["code"] not in up_codes]

    out: list[dict] = []
    for b in boards:
        points: list[float] = []
        try:
            j = await _em_get_json(
                f"/api/qt/stock/fflow/kline/get?secid=90.{b['code']}"
                f"&klt=1&lmt=0&fields1=f1,f2,f3,f7&fields2=f51,f52"
            )
            klines = (j.get("data") or {}).get("klines") or []
            points = [round(_num(s.split(",")[1]) / 1e8, 2) for s in klines]  # 元 -> 亿
        except Exception:
            points = []
        out.append({
            "name": b["name"],
            "net": round(b["net"] / 1e8, 1),  # 亿
            "points": points,
        })
    out.sort(key=lambda x: x["net"], reverse=True)
    return out


async def fetch_board_flow(n: int = 16) -> list[dict]:
    n = max(6, min(20, n))
    return await get_cache().cached(f"cockpit:boardflow:{n}", 60, lambda: _fetch_board_flow(n))


# ── 板块热点（腾讯 行业/概念榜） ─────────────────────────
async def _fetch_boards(kind: str, direction: int, n: int) -> list[dict]:
    url = f"https://ifzq.gtimg.cn/appstock/app/mktHs/rank?l={n}&p=1&t={kind}/averatio&o={direction}"
    j = await _get_json(url)
    data = j.get("data") or []
    out: list[dict] = []
    for b in data:
        out.append({
            "code": b.get("bd_code", ""),
            "name": b.get("bd_name", ""),
            "pct": _num(b.get("bd_zdf")),
            "pct5": _num(b.get("bd_zdf5")),
            "pct20": _num(b.get("bd_zdf20")),
            "leadName": b.get("nzg_name", ""),
            "leadPct": _num(b.get("nzg_zdf")),
        })
    return out


async def fetch_boards(kind: str = "01", direction: int = 0, n: int = 40) -> list[dict]:
    kind = kind if kind in ("01", "02") else "01"
    direction = 1 if int(direction) == 1 else 0
    n = max(10, min(100, n))
    return await get_cache().cached(
        f"cockpit:boards:{kind}:{direction}:{n}", 30,
        lambda: _fetch_boards(kind, direction, n),
    )


# ── 大宗商品（腾讯外盘 + 新浪内盘 + 币安 BTC） ───────────
_COMMODITY_SPECS = [
    {"key": "XAU", "name": "黄金", "src": "tencent", "code": "hf_GC", "unit": "$/oz", "accent": "#f5c542"},
    {"key": "XAG", "name": "白银", "src": "tencent", "code": "hf_SI", "unit": "$/oz", "accent": "#cbd5e1"},
    {"key": "HG", "name": "铜", "src": "tencent", "code": "hf_HG", "unit": "$/lb", "accent": "#f97316"},
    {"key": "CL", "name": "原油(WTI)", "src": "tencent", "code": "hf_CL", "unit": "$/bbl", "accent": "#94a3b8"},
    {"key": "AU", "name": "沪金", "src": "sina", "code": "nf_AU0", "unit": "¥/g", "accent": "#fbbf24"},
    {"key": "BTC", "name": "BTC", "src": "binance", "code": "BTCUSDT", "unit": "$", "accent": "#f59e0b"},
]


def _parse_qq_futures(text: str) -> dict[str, dict]:
    """腾讯/新浪 comma 格式期货：f[0]=价, f[7]=昨结, f[13]=名称。"""
    import re
    out: dict[str, dict] = {}
    for m in re.finditer(r'(?:hq_str_|v_)(\w+)="([^"]*)"', text):
        f = m.group(2).split(",")
        if len(f) < 14 or not f[0]:
            continue
        price = _num(f[0])
        prev = _num(f[7])
        out[m.group(1)] = {
            "price": price,
            "pct": round((price - prev) / prev * 100, 2) if prev else 0.0,
        }
    return out


def _parse_sina_domestic(text: str) -> dict[str, dict]:
    """新浪内盘 nf_：f[5]=最新价, f[8]=昨收。"""
    import re
    out: dict[str, dict] = {}
    for m in re.finditer(r'hq_str_(nf_\w+)="([^"]*)"', text):
        f = m.group(2).split(",")
        if len(f) < 17 or not f[0]:
            continue
        prev = _num(f[8])
        price = _num(f[5]) or prev
        out[m.group(1)] = {
            "price": price,
            "pct": round((price - prev) / prev * 100, 2) if prev else 0.0,
        }
    return out


async def _fetch_commodities() -> list[dict]:
    hf = [s["code"] for s in _COMMODITY_SPECS if s["src"] == "tencent"]
    nf = [s["code"] for s in _COMMODITY_SPECS if s["src"] == "sina"]
    quotes: dict[str, dict] = {}

    if hf:
        try:
            txt = await _get_text(f"https://qt.gtimg.cn/q={','.join(hf)}", gbk=True)
            quotes.update(_parse_qq_futures(txt))
        except Exception:
            pass
    if nf:
        try:
            txt = await _get_text(
                f"https://hq.sinajs.cn/list={','.join(nf)}",
                referer="https://finance.sina.com.cn/futures/quotes/AU0.shtml", gbk=True,
            )
            quotes.update(_parse_sina_domestic(txt))
        except Exception:
            pass
    btc = None
    try:
        j = await _get_json("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT")
        btc = {"price": _num(j.get("lastPrice")), "pct": _num(j.get("priceChangePercent"))}
    except Exception:
        btc = None

    out: list[dict] = []
    for spec in _COMMODITY_SPECS:
        q = btc if spec["src"] == "binance" else quotes.get(spec["code"])
        out.append({
            "code": spec["key"],
            "name": spec["name"],
            "unit": spec["unit"],
            "accent": spec["accent"],
            "price": q["price"] if q else None,
            "pct": q["pct"] if q else None,
        })
    return out


async def fetch_commodities() -> list[dict]:
    return await get_cache().cached("cockpit:commodities", 30, _fetch_commodities)


# ── 美债收益率（CNBC） ──────────────────────────────────
_TREASURY_SYMBOLS = ["US3M", "US6M", "US1Y", "US2Y", "US3Y", "US5Y", "US7Y", "US10Y", "US20Y", "US30Y"]
_TREASURY_LABELS = {
    "US3M": "3月", "US6M": "6月", "US1Y": "1年", "US2Y": "2年", "US3Y": "3年",
    "US5Y": "5年", "US7Y": "7年", "US10Y": "10年", "US20Y": "20年", "US30Y": "30年",
}


async def _fetch_treasuries() -> list[dict]:
    url = (
        "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
        f"?symbols={'|'.join(_TREASURY_SYMBOLS)}&requestMethod=quick&noform=1&partnerId=2&fund=1&output=json"
    )
    j = await _get_json(url)
    lst = ((j.get("FormattedQuoteResult") or {}).get("FormattedQuote")) or []
    by_sym = {q.get("symbol"): q for q in lst}
    out: list[dict] = []
    for sym in _TREASURY_SYMBOLS:
        q = by_sym.get(sym)
        if not q or not q.get("last"):
            continue
        out.append({
            "symbol": sym,
            "label": _TREASURY_LABELS[sym],
            "yield": _num(str(q.get("last")).replace("%", "")),
            "change": _num(q.get("change")) * 100,  # 换算 bp（CNBC change 为百分点）
        })
    return out


async def fetch_treasuries() -> list[dict]:
    return await get_cache().cached("cockpit:treasuries", 60, _fetch_treasuries)


# ── 美债收益率历史曲线（近25年月度：本地存档 + 当年在线补充） ──
_TREASURY_CSV_COLS = {
    "US3M": "3 Mo", "US6M": "6 Mo", "US1Y": "1 Yr", "US2Y": "2 Yr", "US3Y": "3 Yr",
    "US5Y": "5 Yr", "US7Y": "7 Yr", "US10Y": "10 Yr", "US20Y": "20 Yr", "US30Y": "30 Yr",
}
_TREASURY_ARCHIVE_DIR = os.path.join(DATA_DIR, "treasury-rates")
_treasury_archive_cache: dict | None = None


def _parse_treasury_csv(text: str, by_month: dict) -> None:
    """解析一年份 CSV 到 by_month（首列 MM/DD/YYYY 降序；每月首个命中即该月最后交易日）。"""
    import csv as _csv
    rows = list(_csv.reader(text.strip().splitlines()))
    if not rows:
        return
    header = rows[0]
    col_idx = {s: (header.index(c) if c in header else -1) for s, c in _TREASURY_CSV_COLS.items()}
    for f in rows[1:]:
        if not f:
            continue
        m = re.match(r"(\d{2})/(\d{2})/(\d{4})", f[0])
        if not m:
            continue
        key = f"{m.group(3)}-{m.group(1)}"
        if key in by_month:
            continue  # 降序，首个命中即该月最后交易日
        yields: dict = {}
        for sym in _TREASURY_SYMBOLS:
            idx = col_idx.get(sym, -1)
            if 0 <= idx < len(f):
                yields[sym] = _num(f[idx])  # 列缺失则缺省，不静默造 0
        by_month[key] = {"date": f"{m.group(3)}-{m.group(1)}-{m.group(2)}", "yields": yields}


def _load_treasury_archive() -> dict:
    """解析一次进程内常驻（完整年份官方存档随代码库分发，数据不再变化）。"""
    global _treasury_archive_cache
    if _treasury_archive_cache is not None:
        return _treasury_archive_cache
    by_month: dict = {}
    try:
        for fn in sorted(os.listdir(_TREASURY_ARCHIVE_DIR)):
            if not re.match(r"^\d{4}\.csv$", fn):
                continue
            try:
                with open(os.path.join(_TREASURY_ARCHIVE_DIR, fn), "r", encoding="utf-8") as fp:
                    _parse_treasury_csv(fp.read(), by_month)
            except OSError as e:
                import logging
                logging.getLogger(__name__).warning("treasury archive parse failed: %s %s", fn, e)
    except OSError as e:
        import logging
        logging.getLogger(__name__).warning("treasury archive dir read failed: %s", e)
    _treasury_archive_cache = by_month
    return by_month


async def _fetch_treasury_history() -> list[dict]:
    by_month = dict(_load_treasury_archive())  # 复制，当年在线数据不污染常驻缓存
    year = datetime.now().year
    # 当年数据仍在增长，在线补充（跨境慢且不稳，30s 超时；失败降级为纯存档）
    try:
        url = (
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
            f"&field_tdr_date_value={year}&_format=csv"
        )
        async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            _parse_treasury_csv(resp.text, by_month)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("treasury-history %s online fetch failed, use archive: %s", year, e)
    out = [v for _, v in sorted(by_month.items(), key=lambda kv: kv[0])]
    if not out:
        raise RuntimeError("treasury history unavailable")
    return out


async def fetch_treasury_history() -> list[dict]:
    return await get_cache().cached("cockpit:treasury-history", 6 * 3600, _fetch_treasury_history)


# ── 腾讯批量报价（统一报价中心核心） ────────────────────
def _parse_tencent_quote_line(line: str) -> dict | None:
    """腾讯 v_symbol="..." 行 → 归一化报价（字段下标对齐参考项目 parseTencentLine）。"""
    m = re.match(r'v_([a-zA-Z0-9_]+)="([^"]*)"', line.strip())
    if not m:
        return None
    symbol = m.group(1)
    f = m.group(2).split("~")
    if len(f) < 40:
        # 外汇 wh 系列
        if symbol.startswith("wh") and len(f) > 13:
            price, change = _num(f[3]), _num(f[12])
            return {
                "symbol": symbol, "name": f[1], "price": price, "prev": price - change,
                "open": _num(f[6]), "high": _num(f[8]), "low": _num(f[9]),
                "change": change, "pct": _num(f[13]), "amount": 0.0, "turnover": 0.0, "time": f[5],
            }
        return None
    return {
        "symbol": symbol, "name": f[1], "price": _num(f[3]), "prev": _num(f[4]),
        "open": _num(f[5]), "high": _num(f[33]), "low": _num(f[34]),
        "change": _num(f[31]), "pct": _num(f[32]),
        "amount": _num(f[37]),   # 万元（A股口径）
        "turnover": _num(f[38]), "time": f[30],
    }


async def _fetch_quote_chunk(chunk: list[str]) -> dict[str, dict]:
    txt = await _get_text(f"https://qt.gtimg.cn/q={','.join(chunk)}", gbk=True)
    out: dict[str, dict] = {}
    for line in txt.split(";"):
        q = _parse_tencent_quote_line(line)
        if q:
            out[q["symbol"]] = q
    return out


async def _fetch_quotes(codes: list[str]) -> dict[str, dict]:
    # 60 个/块并发（报价中心全集可达数百，单 URL 过长会被上游拒绝）
    chunks = [codes[i:i + 60] for i in range(0, len(codes), 60)]
    results = await asyncio.gather(*[_fetch_quote_chunk(c) for c in chunks], return_exceptions=True)
    out: dict[str, dict] = {}
    for r in results:
        if isinstance(r, dict):
            out.update(r)
    return out


async def fetch_quotes(codes: list[str]) -> dict[str, dict]:
    codes = [c for c in dict.fromkeys(codes) if c]
    if not codes:
        return {}
    key = "cockpit:quotes:" + ",".join(sorted(codes))
    return await get_cache().cached(key, 5, lambda: _fetch_quotes(codes))


# ── 分时线（指数/个股 日内走势） ─────────────────────────
async def _fetch_minute(code: str) -> dict:
    # 外汇 wh*：腾讯只回单点，用东财离岸 USDCNH 分钟 kline 作迷你图
    if code.startswith("wh"):
        url = (
            "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=133.USDCNH"
            "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56&klt=1&fqt=1&beg=0&end=20500101&lmt=240"
        )
        j = await _get_json(url, referer=_EM_REFERER)
        pts: list[dict] = []
        for s in (j.get("data") or {}).get("klines") or []:
            f = s.split(",")
            t = f[0][11:16].replace(":", "")
            p = _num(f[2])
            if t and p > 0:
                pts.append({"t": t, "p": p})
        return {"code": code, "prec": _num((j.get("data") or {}).get("preKPrice")), "points": pts}

    # 美股 us*：走腾讯美股分时端点；沪深/港股走通用分时端点
    minute_url = (
        f"https://web.ifzq.gtimg.cn/appstock/app/usMinute/query?code={urlquote(code)}"
        if code.startswith("us")
        else f"https://ifzq.gtimg.cn/appstock/app/minute/query?code={urlquote(code)}"
    )
    j = await _get_json(minute_url)
    d = (j.get("data") or {}).get(code) or {}
    data = d.get("data") or {}
    arr = data.get("data") or []
    qt = (d.get("qt") or {}).get(code) or []
    prec = _num(data.get("prec") or 0)
    if prec <= 0 and len(qt) > 4:
        prec = _num(qt[4])
    pts = []
    for s in arr:
        p = s.split(" ")
        if len(p) >= 2:
            pts.append({"t": p[0], "p": _num(p[1])})
    if prec <= 0 and pts:
        prec = pts[0]["p"]
    return {"code": code, "prec": prec, "points": pts}


async def fetch_minute(code: str) -> dict:
    return await get_cache().cached(f"cockpit:minute:{code}", 5, lambda: _fetch_minute(code))


async def _safe_minute(code: str) -> dict | None:
    try:
        return await fetch_minute(code)
    except Exception:
        return None


async def fetch_batch_minute(codes: list[str]) -> dict[str, dict | None]:
    codes = [c for c in dict.fromkeys(codes) if c][:30]
    if not codes:
        return {}
    results = await asyncio.gather(*[_safe_minute(c) for c in codes])
    return {c: r for c, r in zip(codes, results)}


# ── 7×24 快讯（新浪主源 + 华尔街见闻兜底） ───────────────
def _fmt_epoch(sec) -> str:
    if not sec:
        return ""
    from datetime import datetime
    d = datetime.fromtimestamp(int(sec))
    return d.strftime("%Y-%m-%d %H:%M:%S")


async def _fetch_news(size: int) -> list[dict]:
    # 新浪 7×24
    try:
        url = f"https://zhibo.sina.com.cn/api/zhibo/feed?page=1&page_size={size}&zhibo_id=152&tag_id=0"
        j = await _get_json(url, referer="https://finance.sina.com.cn/")
        lst = ((((j.get("result") or {}).get("data") or {}).get("feed") or {}).get("list")) or []
        items: list[dict] = []
        for it in lst:
            raw = it.get("rich_text") or ""
            m = re.match(r"^【(.+?)】([\s\S]*)$", raw)
            items.append({
                "id": it.get("id"),
                "title": m.group(1) if m else "",
                "content": m.group(2) if m else raw,
                "time": it.get("create_time") or "",
            })
        if items:
            return items
    except Exception:
        pass
    # 华尔街见闻兜底
    url = f"https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit={min(size, 50)}"
    j = await _get_json(url)
    items = (j.get("data") or {}).get("items") or []
    out: list[dict] = []
    for i, it in enumerate(items):
        if not (it.get("content_text") or it.get("content")):
            continue
        out.append({
            "id": it.get("id") or (it.get("display_time") or 0) * 100 + i,
            "title": it.get("title") or "",
            "content": re.sub(r"<[^>]+>", "", it.get("content_text") or it.get("content") or ""),
            "time": _fmt_epoch(it.get("display_time")),
        })
    return out


async def fetch_news(size: int = 60) -> list[dict]:
    size = max(10, min(100, size))
    return await get_cache().cached(f"cockpit:news:{size}", 20, lambda: _fetch_news(size))


# ── 股票搜索（新浪 suggest + 东财 suggest） ──────────────
def _to_market_code6(code: str) -> str:
    """6 位纯数字 → 带市场前缀（6/9→sh，其余→sz）。"""
    if code[:1] in ("6", "9"):
        return f"sh{code}"
    return f"sz{code}"


async def _fetch_stock_search(query: str) -> list[dict]:
    results: list[dict] = []
    # 1) 新浪 suggest（GBK）
    try:
        txt = await _get_text(
            f"https://suggest3.sinajs.cn/suggest/type=&key={urlquote(query)}",
            referer="https://finance.sina.com.cn/", gbk=True,
        )
        m = re.search(r'suggestvalue="([^"]+)"', txt)
        if m:
            for part in m.group(1).split(";"):
                f = part.split(",")
                if len(f) >= 4 and re.match(r"^(sh|sz|bj)\d{6}$", f[3]):
                    results.append({"code": f[3], "name": f[0], "pinyin": f[4] if len(f) > 4 else ""})
    except Exception:
        pass
    # 2) 东财 suggest（含新三板）
    try:
        url = (
            f"https://searchadapter.eastmoney.com/api/suggest/get?input={urlquote(query)}"
            "&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count=8"
        )
        j = await _get_json(url, referer="https://www.eastmoney.com/")
        for d in ((j.get("QuotationCodeTable") or {}).get("Data")) or []:
            code = d.get("Code") or ""
            if not re.match(r"^\d{6}$", code):
                continue
            full = f"bj{code}" if d.get("Classify") == "NEEQ" else _to_market_code6(code)
            if not any(r["code"] == full for r in results):
                results.append({"code": full, "name": d.get("Name") or "", "pinyin": d.get("PinYin") or ""})
    except Exception:
        pass
    return results[:10]


async def fetch_stock_search(query: str) -> list[dict]:
    query = (query or "").strip()
    if not query:
        return []
    return await get_cache().cached(f"cockpit:search:{query}", 300, lambda: _fetch_stock_search(query))


# ── 个股资金流批量（东财 ulist.np，主力净额/净占比） ─────
def _secid(code: str) -> str:
    """腾讯代码 → 东财 secid（1.SH / 0.SZ|BJ）。"""
    c = code.lower()
    if c.startswith("sh"):
        return f"1.{c[2:]}"
    if c.startswith(("sz", "bj")):
        return f"0.{c[2:]}"
    digits = re.sub(r"\D", "", c)
    return f"1.{digits}" if digits[:1] in ("6", "9") else f"0.{digits}"


async def _fetch_stock_flows(codes: list[str]) -> dict[str, dict]:
    secids = ",".join(_secid(c) for c in codes)
    j = await _em_get_json(
        f"/api/qt/ulist.np/get?fltt=2&invt=2&secids={urlquote(secids)}"
        "&fields=f12,f14,f2,f3,f62,f184,f6"
    )
    diff = (j.get("data") or {}).get("diff") or []
    by6: dict[str, dict] = {}
    for s in (diff.values() if isinstance(diff, dict) else diff):
        by6[str(s.get("f12"))] = s
    out: dict[str, dict] = {}
    for c in codes:
        d6 = re.sub(r"\D", "", c)
        s = by6.get(d6)
        if not s:
            continue
        out[c] = {
            "code": c,
            "name": s.get("f14") or "",
            "price": _num(s.get("f2")),
            "pct": _num(s.get("f3")),
            "net": _num(s.get("f62")),       # 主力净额（元）
            "netRatio": _num(s.get("f184")),  # 主力净占比 %
            "amount": _num(s.get("f6")),
        }
    return out


async def fetch_stock_flows(codes: list[str]) -> dict[str, dict]:
    codes = [c for c in dict.fromkeys(codes) if c][:50]
    if not codes:
        return {}
    key = "cockpit:stockflows:" + ",".join(sorted(codes))
    return await get_cache().cached(key, 30, lambda: _fetch_stock_flows(codes))


# ── 板块成分股主力净流入（东财 fs=b:板块代码，f62 降序） ──
async def _fetch_board_moneyflow(code: str, n: int) -> list[dict]:
    j = await _em_get_json(
        f"/api/qt/clist/get?fid=f62&po=1&pz={n}&pn=1&np=1&fltt=2&invt=2"
        f"&fs={urlquote('b:' + code)}&fields=f12,f14,f2,f3,f62,f184,f6"
    )
    diff = (j.get("data") or {}).get("diff") or []
    out: list[dict] = []
    for s in (diff.values() if isinstance(diff, dict) else diff):
        if not s.get("f14"):
            continue
        out.append({
            "code": str(s.get("f12")),
            "name": s.get("f14"),
            "price": _num(s.get("f2")),
            "pct": _num(s.get("f3")),
            "net": round(_num(s.get("f62")) / 10000, 0),  # 元 -> 万元
            "netRatio": _num(s.get("f184")),
            "amount": round(_num(s.get("f6")) / 1000, 0),
        })
    return out


async def fetch_board_moneyflow(code: str, n: int = 15) -> list[dict]:
    n = max(5, min(50, n))
    return await get_cache().cached(f"cockpit:boardmf:{code}:{n}", 20, lambda: _fetch_board_moneyflow(code, n))


# ── 个股所属板块（行业/地域/概念，东财 F10 core） ─────────
async def _fetch_stock_boards(code: str) -> dict:
    secid = _secid(code)
    industry = area = ""
    concepts: list[str] = []
    try:
        j = await _em_get_json(f"/api/qt/stock/get?secid={secid}&fields=f127,f128,f286")
        d = j.get("data") or {}
        industry = d.get("f127") or ""
        area = d.get("f128") or ""
    except Exception:
        pass
    return {"code": code, "industry": industry, "area": area, "concepts": concepts}


async def fetch_stock_boards(code: str) -> dict:
    return await get_cache().cached(f"cockpit:stockboards:{code}", 86400, lambda: _fetch_stock_boards(code))


# ── 板块成分股（腾讯 getBoardRankList，PriceRatio 排序，自动翻页） ──
async def _fetch_board_stocks(code: str, direction: int, n: int) -> list[dict]:
    want = min(n, 400)
    direct_str = "up" if direction == 1 else "down"

    async def _query(board_code: str) -> list[dict]:
        items: list[dict] = []
        offset = 0
        while len(items) < want:
            url = (
                "https://proxy.finance.qq.com/cgi/cgi-bin/rank/hs/getBoardRankList"
                f"?board_code={urlquote(board_code)}&sort_type=PriceRatio&direct={direct_str}"
                f"&offset={offset}&count=100"
            )
            j = await _get_json(url)
            lst = ((j.get("data") or {}).get("rank_list")) or []
            if not lst and offset == 0:
                await asyncio.sleep(0.15)
                j = await _get_json(url)
                lst = ((j.get("data") or {}).get("rank_list")) or []
            if not lst:
                break
            for s in lst:
                zxj = _num(s.get("zxj"))
                items.append({
                    "code": s.get("code"),
                    "name": s.get("name"),
                    "price": zxj,
                    "pct": _num(s.get("zdf")),
                    "turnover": _num(s.get("hsl")),
                    "amount": _num(s.get("volume")) * 100 * zxj,  # 成交量(手)×100×现价 ≈ 元
                })
            if len(lst) < 100:
                break
            offset += 100
        return items[:want]

    out = await _query(code)
    if not out and code.startswith("pt") and len(code) > 2:
        out = await _query(code[2:])
    return out


async def fetch_board_stocks(code: str, n: int = 12, direction: int = 0) -> list[dict]:
    n = max(5, min(100, n))
    direction = 1 if int(direction) == 1 else 0
    return await get_cache().cached(
        f"cockpit:boardstocks:{code}:{direction}:{n}", 15,
        lambda: _fetch_board_stocks(code, direction, n),
    )


