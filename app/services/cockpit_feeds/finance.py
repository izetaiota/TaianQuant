"""市场驾驶舱 — 财报窗口页（东财 datacenter / F10）数据源。"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote as urlquote

import httpx

from app.services.datasource.cache import get_cache
from .common import _BJ_TZ, _TIMEOUT, _get_client, _get_json, _get_text, _num

# ═══════════════ 财报窗口页（/fin）数据源（东财 datacenter + emweb F10） ═══════════════
_EM_DATA_REFERER = "https://data.eastmoney.com/"


def _em_secucode(raw: str) -> str | None:
    """sh600519/600519 → '600519.SH'。前缀优先；否则 6→SH,0/2/3→SZ,8→NQ,4/9→BJ。"""
    m = re.match(r"^(sh|sz|bj|nq)?(\d{6})$", str(raw or "").lower())
    if not m:
        return None
    prefix, c = m.group(1), m.group(2)
    if prefix:
        ex = prefix.upper()
    else:
        h = c[0]
        ex = "SH" if h == "6" else "NQ" if h == "8" else "BJ" if h in ("4", "9") else "SZ"
    return f"{c}.{ex}"


def _default_report_period() -> str:
    now = datetime.now(_BJ_TZ)
    y, m = now.year, now.month
    if m <= 3:
        return f"{y - 1}-09-30"
    if m <= 6:
        return f"{y}-03-31"
    if m <= 9:
        return f"{y}-06-30"
    return f"{y}-09-30"


def valid_period(p: str) -> str:
    return p if re.match(r"^\d{4}-\d{2}-\d{2}$", p or "") else _default_report_period()


async def _em_data_get(url: str) -> list:
    j = await _get_json(url, referer=_EM_DATA_REFERER)
    return ((j.get("result") or {}).get("data")) or []


async def _em_data_pages(url: str) -> int:
    j = await _get_json(url, referer=_EM_DATA_REFERER)
    return ((j.get("result") or {}).get("pages")) or 0


def _num_or_none(v) -> float | None:
    if v is None or v == "" or v == "--":
        return None
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _pick_segments(rows: list, cap: int) -> list[dict]:
    """主营构成：优先按产品(MAINOP_TYPE=2)，降级按行业(1)，收入降序 Top cap。"""
    typed = [r for r in rows if str(r.get("MAINOP_TYPE")) == "2"]
    if not typed:
        typed = [r for r in rows if str(r.get("MAINOP_TYPE")) == "1"]
    typed = sorted(typed, key=lambda r: _num(r.get("MAIN_BUSINESS_INCOME")), reverse=True)[:cap]
    return [{
        "name": r.get("ITEM_NAME") or "",
        "income": _num(r.get("MAIN_BUSINESS_INCOME")),
        "incomeRatio": _num(r.get("MBI_RATIO")),
        "profit": _num_or_none(r.get("MAIN_BUSINESS_RPOFIT")),
        "profitRatio": _num_or_none(r.get("MBR_RATIO")),
        "margin": _num_or_none(r.get("GROSS_RPOFIT_RATIO")),
    } for r in typed]


async def _fetch_finance_main(code: str) -> dict:
    secu = _em_secucode(code)
    if not secu:
        raise ValueError(f"bad code: {code}")
    flt = urlquote(f'(SECUCODE="{secu}")')
    fin_url = (
        "https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_FINANCE_MAINFINADATA"
        f"&columns=ALL&filter={flt}&pageNumber=1&pageSize=12&sortTypes=-1&sortColumns=REPORT_DATE&source=HSF10&client=PC"
    )
    org_url = (
        "https://datacenter.eastmoney.com/securities/api/data/v1/get?reportName=RPT_F10_ORG_BASICINFO"
        f"&columns=ALL&filter={flt}&pageNumber=1&pageSize=1&source=HSF10&client=PC"
    )
    fin_rows, org_rows = await asyncio.gather(_em_data_get(fin_url), _em_data_get(org_url), return_exceptions=True)
    if isinstance(fin_rows, Exception):
        fin_rows = []
    if isinstance(org_rows, Exception) or not org_rows:
        org_rows = []
    org = org_rows[0] if org_rows else {}
    industry = (org.get("BOARD_NAME_2LEVEL") or org.get("BOARD_NAME_1LEVEL")
                or org.get("BOARD_NAME_3LEVEL") or org.get("CSRC_INDUSTRY_NAME") or "")

    mainop: list[dict] = []
    mainop_history: list[dict] = []
    balance: dict = {}
    cash: dict = {}
    latest_date = str((fin_rows[0].get("REPORT_DATE") if fin_rows else "") or "")[:10]
    em_code = "".join(reversed(secu.split("."))) if secu else ""  # 600519.SH -> SH600519

    async def _emweb(url: str):
        try:
            return await _get_json(url, referer="https://emweb.securities.eastmoney.com/")
        except Exception:
            return None

    if latest_date and em_code:
        op_json, zc_json, xj_json = await asyncio.gather(
            _emweb(f"https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code={em_code}"),
            _emweb(f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/zcfzbAjaxNew?companyType=4&reportDateType=0&reportType=1&dates={latest_date}&code={em_code}"),
            _emweb(f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/xjllbAjaxNew?companyType=4&reportDateType=0&reportType=1&dates={latest_date}&code={em_code}"),
        )
        op_rows = (op_json or {}).get("zygcfx") or []
        if op_rows:
            dates = sorted({str(r.get("REPORT_DATE"))[:10] for r in op_rows}, reverse=True)
            op_latest = dates[0] if dates else ""
            op_period = [r for r in op_rows if str(r.get("REPORT_DATE"))[:10] == op_latest]
            mainop = _pick_segments(op_period, 8)
            by_period: dict[str, list] = {}
            for r in op_rows:
                by_period.setdefault(str(r.get("REPORT_DATE"))[:10], []).append(r)
            for date in sorted(by_period)[-40:]:
                segs = _pick_segments(by_period[date], 6)
                mainop_history.append({
                    "date": date,
                    "segments": [{"name": s["name"], "income": s["income"], "profit": s["profit"], "margin": s["margin"]} for s in segs],
                })
        zc = ((zc_json or {}).get("data") or [{}])[0] if (zc_json or {}).get("data") else {}
        xj = ((xj_json or {}).get("data") or [{}])[0] if (xj_json or {}).get("data") else {}
        balance = {"totalLiabilities": _num(zc.get("TOTAL_LIABILITIES")), "accountsReceivable": _num(zc.get("ACCOUNTS_RECE"))}
        cash = {
            "operate": _num(xj.get("NETCASH_OPERATE")),
            "capex": _num(xj.get("CONSTRUCT_LONG_ASSET")),
            "free": _num(xj.get("NETCASH_OPERATE")) - _num(xj.get("CONSTRUCT_LONG_ASSET")),
        }

    return {
        "name": (fin_rows[0].get("SECURITY_NAME_ABBR") if fin_rows else "") or "",
        "industry": industry,
        "mainop": mainop,
        "mainopHistory": mainop_history,
        "balance": balance,
        "cash": cash,
        "reports": [{
            "label": r.get("REPORT_DATE_NAME") or "",
            "date": str(r.get("REPORT_DATE") or "")[:10],
            "revenue": _num(r.get("TOTALOPERATEREVE")),
            "netProfit": _num(r.get("PARENTNETPROFIT")),
            "revenueYoY": _num(r.get("TOTALOPERATEREVETZ")),
            "profitYoY": _num(r.get("PARENTNETPROFITTZ")),
            "roe": _num(r.get("ROEJQ")),
            "grossMargin": _num(r.get("XSMLL")),
            "netMargin": _num(r.get("XSJLL")),
            "debtRatio": _num(r.get("ZCFZL")),
            "roic": _num(r.get("ROIC")),
            "eps": _num(r.get("EPSJB")),
            "ocfPerShare": _num(r.get("MGJYXJJE")),
        } for r in fin_rows],
    }


async def fetch_finance_main(code: str) -> dict:
    return await get_cache().cached(f"cockpit:finmain:{code}", 3600, lambda: _fetch_finance_main(code))


def _fin_board_url(period: str, extra: str) -> str:
    flt = urlquote(f"(REPORTDATE='{period}')")
    return (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_LICO_FN_CPD&columns=ALL"
        f"&filter={flt}&pageNumber=1&sortTypes=-1&source=WEB&client=WEB&{extra}"
    )


async def _fetch_finance_board(period: str) -> dict:
    stock_rows, ind_rows, cal_rows, disclosed = await asyncio.gather(
        _em_data_get(_fin_board_url(period, "sortColumns=PARENT_NETPROFIT&pageSize=300")),
        _em_data_get(_fin_board_url(period, "sortColumns=PARENT_NETPROFIT&pageSize=500")),
        _em_data_get(_fin_board_url(period, "sortColumns=NOTICE_DATE&pageSize=60")),
        _em_data_pages(_fin_board_url(period, "sortColumns=NOTICE_DATE&pageSize=1")),
        return_exceptions=True,
    )
    stock_rows = stock_rows if isinstance(stock_rows, list) else []
    ind_rows = ind_rows if isinstance(ind_rows, list) else []
    cal_rows = cal_rows if isinstance(cal_rows, list) else []
    disclosed = disclosed if isinstance(disclosed, int) else 0

    stocks = [{
        "code": r.get("SECURITY_CODE") or "",
        "name": r.get("SECURITY_NAME_ABBR") or "",
        "industry": r.get("BOARD_NAME") or "",
        "netProfit": _num(r.get("PARENT_NETPROFIT")),
        "profitYoY": _num(r.get("SJLTZ")),
        "revenueYoY": _num(r.get("YSTZ")),
        "roe": _num(r.get("WEIGHTAVG_ROE")),
        "eps": _num(r.get("BASIC_EPS")),
    } for r in stock_rows if r.get("BOARD_NAME")]

    agg: dict[str, dict] = {}
    for r in ind_rows:
        k = r.get("BOARD_NAME") or "其他"
        a = agg.setdefault(k, {"name": k, "netProfit": 0.0, "count": 0, "yoySum": 0.0, "yoyN": 0})
        a["netProfit"] += _num(r.get("PARENT_NETPROFIT"))
        a["count"] += 1
        try:
            if r.get("SJLTZ") is not None and str(r.get("SJLTZ")) != "":
                float(r.get("SJLTZ"))
                a["yoySum"] += _num(r.get("SJLTZ"))
                a["yoyN"] += 1
        except (TypeError, ValueError):
            pass
    industries = sorted(agg.values(), key=lambda a: a["netProfit"], reverse=True)[:15]
    industries = [{"name": a["name"], "netProfit": a["netProfit"], "count": a["count"],
                   "yoy": round(a["yoySum"] / a["yoyN"], 2) if a["yoyN"] else 0.0} for a in industries]

    calendar = [{
        "date": str(r.get("NOTICE_DATE") or "")[:10],
        "code": r.get("SECURITY_CODE") or "",
        "name": r.get("SECURITY_NAME_ABBR") or "",
        "period": r.get("QDATE") or "",
    } for r in cal_rows]
    return {"period": period, "disclosed": disclosed, "stocks": stocks, "industries": industries, "calendar": calendar}


async def fetch_finance_board(period: str = "") -> dict:
    period = valid_period(period)
    return await get_cache().cached(f"cockpit:finboard:{period}", 3600, lambda: _fetch_finance_board(period))


_FORECAST_TYPES = ["预增", "预减", "扭亏", "首亏", "略增", "略减", "减亏", "增亏"]
_FORECAST_GOOD = {"预增", "略增", "扭亏", "减亏"}
_FORECAST_BAD = {"预减", "略减", "首亏", "增亏"}


async def _fetch_finance_forecast(period: str) -> dict:
    flt = urlquote(f"(REPORTDATE='{period}')")
    url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_PUBLIC_OP_PREDICT&columns=ALL"
        f"&filter={flt}&sortColumns=NOTICE_DATE&sortTypes=-1&pageSize=60&source=WEB&client=WEB"
    )
    rows = await _em_data_get(url)
    items: list[dict] = []
    stats = {"good": 0, "bad": 0, "neutral": 0}
    for r in rows:
        content = str(r.get("FORECASTCONTENT") or "")
        t = str(r.get("FORECASTTYPE") or "").strip() or next((x for x in _FORECAST_TYPES if x in content), "不确定")
        items.append({
            "date": str(r.get("NOTICE_DATE") or "")[:10],
            "code": r.get("SECURITY_CODE") or "",
            "name": r.get("SECURITY_NAME_ABBR") or "",
            "type": t,
            "profitLow": _num(r.get("FORECASTL")),
            "profitHigh": _num(r.get("FORECASTT")),
            "yoyLow": _num(r.get("INCREASEL")),
            "yoyHigh": _num(r.get("INCREASET")),
        })
        if t in _FORECAST_GOOD:
            stats["good"] += 1
        elif t in _FORECAST_BAD:
            stats["bad"] += 1
        else:
            stats["neutral"] += 1
    return {"period": period, "stats": stats, "items": items}


async def fetch_finance_forecast(period: str = "") -> dict:
    period = valid_period(period)
    return await get_cache().cached(f"cockpit:finforecast:{period}", 3600, lambda: _fetch_finance_forecast(period))


