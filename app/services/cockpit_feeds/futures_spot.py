"""市场驾驶舱 — 商品期货、BTC 与生意社现货数据源。"""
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

# ═══════════════ 商品价格页（/goods）数据源 ═══════════════
# 期货批量报价 nf_/hf_（新浪 hq.sinajs.cn）+ BTC（币安）；期货日线（新浪 jsonp）；
# 现期对照表 + 化工现货（生意社 100ppi.com，现货价按日积累到本地 JSON）
_SINA_HQ = "https://hq.sinajs.cn/list="
_SINA_REFERER = "https://finance.sina.com.cn/"
_SINA_FUTURES_JSONP = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20t=/"
_SPOT_HISTORY_FILE = os.path.join(DATA_DIR, "spot-history.json")
_BJ_TZ = timezone(timedelta(hours=8))


def _bj_today() -> str:
    return datetime.now(_BJ_TZ).strftime("%Y-%m-%d")


def _num_cs(v) -> float:
    """带千分位逗号的数值解析。"""
    return _num(str(v).replace(",", "")) if v is not None else 0.0


def _parse_jsonp(text: str):
    """解析新浪 jsonp：优先取首个 '(' 到末个 ')'，否则取 '=' 之后。"""
    a = text.find("(")
    b = text.rfind(")")
    if a >= 0 and b > a:
        return json.loads(text[a + 1:b])
    eq = text.find("=")
    return json.loads(text[eq + 1:] if eq >= 0 else text)


# ── 期货批量报价 ──────────────────────────────────────────
def _pct_of(price: float, prev: float) -> float:
    return round((price - prev) / prev * 100, 2) if prev else 0.0


def _parse_sina_futures(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for m in re.finditer(r'hq_str_(\w+)="([^"]*)"', text):
        sym = m.group(1)
        f = m.group(2).split(",")
        if sym.startswith("nf_"):
            # 内盘：0名称 2开 3高 4低 5最新 6买 7卖 8昨结 16日期
            if len(f) < 17 or not f[0]:
                continue
            prev = _num(f[8])
            price = _num(f[5])
            if not price:
                bid, ask = _num(f[6]), _num(f[7])
                price = round((bid + ask) / 2, 2) if bid and ask else (bid or ask or prev)
            out[sym] = {
                "symbol": sym, "name": f[0], "price": price, "prev": prev,
                "open": _num(f[2]), "high": _num(f[3]), "low": _num(f[4]),
                "change": round(price - prev, 4), "pct": _pct_of(price, prev), "time": f[16],
            }
        elif sym.startswith("hf_"):
            # 外盘：0最新 4高 5低 6时间 7昨结 8开 12日期 13名称
            if len(f) < 14 or not f[0]:
                continue
            price, prev = _num(f[0]), _num(f[7])
            out[sym] = {
                "symbol": sym, "name": f[13], "price": price, "prev": prev,
                "open": _num(f[8]), "high": _num(f[4]), "low": _num(f[5]),
                "change": round(price - prev, 4), "pct": _pct_of(price, prev), "time": f"{f[12]} {f[6]}",
            }
    return out


async def _fetch_btc() -> dict:
    j = await _get_json("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT")
    price, prev = _num(j.get("lastPrice")), _num(j.get("prevClosePrice"))
    return {
        "symbol": "BTCUSDT", "name": "BTC/USDT", "price": price, "prev": prev,
        "open": _num(j.get("openPrice")), "high": _num(j.get("highPrice")), "low": _num(j.get("lowPrice")),
        "change": _num(j.get("priceChange")), "pct": _num(j.get("priceChangePercent")), "time": "",
    }


async def _fetch_futures(codes: list[str]) -> dict[str, dict]:
    codes = [c for c in codes if re.match(r"^(hf|nf)_[A-Za-z0-9]{1,12}$", c) or c == "BTCUSDT"][:60]
    out: dict[str, dict] = {}
    sina = [c for c in codes if c.startswith(("hf_", "nf_"))]
    if sina:
        try:
            txt = await _get_text(_SINA_HQ + ",".join(sina), referer=_SINA_REFERER, gbk=True)
            out.update(_parse_sina_futures(txt))
        except Exception:
            pass
    if "BTCUSDT" in codes:
        try:
            out["BTCUSDT"] = await _fetch_btc()
        except Exception:
            pass
    return out


async def fetch_futures(codes: list[str]) -> dict[str, dict]:
    codes = [c for c in dict.fromkeys(codes) if c]
    if not codes:
        return {}
    key = "cockpit:futures:" + ",".join(sorted(codes))
    return await get_cache().cached(key, 5, lambda: _fetch_futures(codes))


# ── 期货日线 K 线（新浪，全历史免费；内盘 nf_ / 外盘 hf_） ──
async def _fetch_future_daily(code: str, n: int = 400) -> dict:
    is_global = code.startswith("hf_")
    symbol = re.sub(r"^(nf_|hf_)", "", code)
    if not symbol or not code.startswith(("nf_", "hf_")):
        raise ValueError(f"bad code: {code}")
    apipath = (
        f"GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={urlquote(symbol)}"
        if is_global
        else f"InnerFuturesNewService.getDailyKLine?symbol={urlquote(symbol)}"
    )
    txt = await _get_text(
        _SINA_FUTURES_JSONP + apipath,
        referer=f"https://finance.sina.com.cn/futures/quotes/{symbol}.shtml",
    )
    arr = _parse_jsonp(txt) or []
    pts: list[dict] = []
    for k in arr:
        t = k.get("d") or k.get("date")
        c = _num(k.get("c") if k.get("c") is not None else k.get("close"))
        if not t or not c:
            continue
        pts.append({
            "t": t,
            "o": _num(k.get("o") if k.get("o") is not None else k.get("open")),
            "h": _num(k.get("h") if k.get("h") is not None else k.get("high")),
            "l": _num(k.get("l") if k.get("l") is not None else k.get("low")),
            "c": c,
            "v": _num(k.get("v") if k.get("v") is not None else k.get("volume")),
        })
    return {"code": code, "points": pts[-n:]}


async def fetch_future_daily(code: str) -> dict:
    return await get_cache().cached(f"cockpit:futdaily:{code}", 1800, lambda: _fetch_future_daily(code))


async def _safe_future_daily(code: str) -> dict:
    try:
        return await fetch_future_daily(code)
    except Exception:
        return {"code": code, "points": []}


async def fetch_batch_future_daily(codes: list[str]) -> dict[str, dict]:
    codes = [c for c in dict.fromkeys(codes) if c][:30]
    if not codes:
        return {}
    results = await asyncio.gather(*[_safe_future_daily(c) for c in codes])
    return {c: r for c, r in zip(codes, results)}


# ── 生意社现货（现期对照表 + 化工现货，现货价按日积累） ────
async def _fetch_sunsir(url: str) -> str:
    """生意社华为云 HW_CHECK 质询绕过：提取内嵌 cookie 值带 cookie 重试。"""
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "text/html"}
    async with httpx.AsyncClient(timeout=12.0, headers=headers, follow_redirects=True) as client:
        resp = await client.get(url)
        text = resp.text
        if len(text) < 4000 and "HW_CHECK" in text:
            m = re.search(r'=\s*"([0-9a-f]{16,})"', text)
            if m:
                resp = await client.get(url, headers={**headers, "Cookie": f"HW_CHECK={m.group(1)}"})
                text = resp.text
    if "HW_CHECK" in text and len(text) < 4000:
        raise RuntimeError("sunsir waf challenge failed")
    return text


def _read_spot_history() -> dict:
    try:
        with open(_SPOT_HISTORY_FILE, "r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}


def _write_spot_history(hist: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_SPOT_HISTORY_FILE), exist_ok=True)
        with open(_SPOT_HISTORY_FILE, "w", encoding="utf-8") as fp:
            json.dump(hist, fp, ensure_ascii=False)
    except Exception:
        pass


def _accumulate(hist: dict, name: str, price: float) -> list:
    arr = hist.setdefault(name, [])
    today = _bj_today()
    if arr and arr[-1]["t"] == today:
        arr[-1]["p"] = price
    else:
        arr.append({"t": today, "p": price})
    if len(arr) > 400:
        del arr[:len(arr) - 400]
    return arr


def _parse_sf_table(html: str) -> list[dict]:
    parts = re.split(r'<td colspan="8"[^>]*>([^<]+)</td>', html, flags=re.I)
    rows: list[dict] = []
    for i in range(1, len(parts), 2):
        exchange = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""
        chunks = re.split(r'<tr[^>]*bgcolor="#fafdff"[^>]*>', body, flags=re.I)
        for c in range(1, len(chunks)):
            chunk = chunks[c]
            fonts = re.findall(r'<font[^>]*>(-?[\d.,]+%?)</font>', chunk)
            chunk = re.sub(r"<table[\s\S]*?</table>", "", chunk)
            cells = [
                re.sub(r"<[^>]+>", "", x).replace("&nbsp;", "").strip()
                for x in re.findall(r"<td[^>]*>([\s\S]*?)</td>", chunk)
            ]
            cells = [v for v in cells if v != ""]
            if len(cells) < 4 or not cells[0]:
                continue
            try:
                basis_pct = float(fonts[1].replace("%", "").replace(",", "")) if len(fonts) > 1 else 0.0
            except ValueError:
                basis_pct = 0.0
            rows.append({
                "exchange": exchange, "name": cells[0], "spot": _num_cs(cells[1]),
                "contract": cells[2] if len(cells) > 2 else "", "futures": _num_cs(cells[3]),
                "basis": _num_cs(fonts[0]) if fonts else 0.0, "basisPct": basis_pct,
            })
    return rows


async def _fetch_spot_table() -> dict:
    html = await _fetch_sunsir("https://www.100ppi.com/sf/")
    dm = re.search(r"20\d{2}年\d{1,2}月\d{1,2}日", html)
    date = dm.group(0).replace("年", "-").replace("月", "-").replace("日", "") if dm else _bj_today()
    rows = _parse_sf_table(html)
    if not rows:
        raise RuntimeError("sunsir sf table parse empty")
    hist = _read_spot_history()
    for r in rows:
        if r["spot"]:
            _accumulate(hist, r["name"], r["spot"])
    _write_spot_history(hist)
    return {"date": date, "rows": rows, "history": hist}


async def fetch_spot_table() -> dict:
    return await get_cache().cached("cockpit:spottable", 28800, _fetch_spot_table)


async def _fetch_chem_spot(cid: str, name: str) -> dict:
    if not re.match(r"^\d{1,10}$", cid):
        raise ValueError("bad id")
    name = str(name or cid)[:40]
    if name in ("__proto__", "constructor", "prototype"):
        raise ValueError("invalid name")
    html = await _fetch_sunsir(f"https://www.100ppi.com/mprice/plist-1-{urlquote(cid)}-1.html")
    market: list[float] = []
    allp: list[float] = []
    for m in re.finditer(r"<tr[^>]*>([\s\S]*?)</tr>", html):
        row = m.group(1)
        pm = re.search(r">\s*([\d.]+)\s*元/吨\s*<", row)
        if not pm or "p-name" not in row:
            continue
        p = _num(pm.group(1))
        allp.append(p)
        if "市场价" in row:
            market.append(p)
    if not allp:
        raise RuntimeError("chem spot parse empty")
    pool = sorted(market if market else allp)
    mid = len(pool) // 2
    price = pool[mid] if len(pool) % 2 else round((pool[mid - 1] + pool[mid]) / 2, 2)
    dm = re.search(r">(20\d{2}-\d{2}-\d{2})<", html)
    hist = _read_spot_history()
    arr = hist.get(name)
    if arr is None and len(hist) < 500:
        arr = hist[name] = []
    if arr is not None:
        _accumulate(hist, name, price)
        _write_spot_history(hist)
    return {
        "id": cid, "name": name, "price": price, "quotes": len(allp),
        "date": dm.group(1) if dm else _bj_today(), "history": hist.get(name, []),
    }


async def fetch_chem_spot(cid: str, name: str) -> dict:
    return await get_cache().cached(f"cockpit:chemspot:{cid}", 28800, lambda: _fetch_chem_spot(cid, name))


