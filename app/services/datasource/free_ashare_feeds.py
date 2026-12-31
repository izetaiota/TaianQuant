"""免费 A 股补充数据源（东财大宗折溢价/分红/公告正文/逐笔大单、同花顺涨停详因、早盘竞价抢筹）

设计约束：
- 仅处理沪深北 A 股标的；
- 全部外部 HTTP 调用设置短超时 + 缓存降级 + provenance 来源标注，网络受限或上游失败时优雅降级不拖垮主链路；
- 不含任何虚假造数；离线或非竞价时段退回本地日线量比/高开指标时显式标记 `source="local_daily"` 与 `is_stale`。
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

import math

from app.services.cockpit_feeds.common import _em_get_json, _get_json
from app.services.datasource.cache import get_cache


def _num(v: Any, default: float = 0.0) -> float:
    if v is None or v == "" or v == "-":
        return default
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default

logger = logging.getLogger(__name__)

_UA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

_RISK_NOTICE_KEYWORDS = (
    "违规", "处罚", "立案", "问询", "关注函", "监管函", "警示函",
    "诉讼", "仲裁", "冻结", "查封", "减持", "退市", "预亏", "亏损", "担保",
)


def _code6(ts_code: str) -> str:
    digits = re.sub(r"\D", "", ts_code or "")
    return digits[:6]


def _infer_ts_code(code6: str) -> str:
    c = _code6(code6)
    if not c:
        return ""
    if c.startswith(("6", "9")):
        return f"{c}.SH"
    if c.startswith(("8", "4", "92")):
        return f"{c}.BJ"
    return f"{c}.SZ"


def _secid(ts_or_code: str) -> str:
    c = _code6(ts_or_code)
    return f"1.{c}" if c.startswith(("6", "9")) else f"0.{c}"


def _extract_risk_tags(text: str) -> list[str]:
    if not text:
        return []
    return [kw for kw in _RISK_NOTICE_KEYWORDS if kw in text][:6]


def _fmt_date_str(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    return s[:10]


# ──────────────────────────────────────────────
# 1. 东财大宗交易折溢价（RPT_DATA_BLOCKTRADE）
# ──────────────────────────────────────────────

async def fetch_stock_dzjy(
    ts_code: str,
    *,
    days: int = 90,
    limit: int = 10,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """查询单只 A 股近期大宗交易价格、折溢价率与买卖营业部。"""
    code6 = _code6(ts_code)
    norm_code = _infer_ts_code(ts_code)
    empty = {
        "ts_code": norm_code,
        "count": 0,
        "items": [],
        "avg_premium_pct": None,
        "total_amt_wan": 0.0,
        "discount_count": 0,
        "source": "eastmoney_dzjy",
        "is_stale": False,
    }
    if len(code6) != 6:
        return empty

    async def _load() -> dict[str, Any]:
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            f'?reportName=RPT_DATA_BLOCKTRADE&columns=ALL&filter=(SECURITY_CODE="{code6}")'
            f"&pageNumber=1&pageSize={max(5, min(30, limit * 2))}&sortColumns=TRADE_DATE&sortTypes=-1"
        )
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.get(url, headers={**_UA_HEADERS, "Referer": "https://data.eastmoney.com/"})
            r.raise_for_status()
            payload = r.json()
        rows = (payload.get("result") or {}).get("data") or []
        cutoff = (date.today() - timedelta(days=max(1, days))).isoformat()
        items: list[dict[str, Any]] = []
        for row in rows:
            td = _fmt_date_str(row.get("TRADE_DATE"))
            if td and td < cutoff:
                continue
            prem = _num(row.get("PREMIUM_RATIO"), default=0.0)
            # Eastmoney PREMIUM_RATIO is decimal ratio (e.g. -0.052 = -5.20%)
            prem_pct = round(prem * 100.0, 2) if abs(prem) <= 1.5 else round(prem, 2)
            amt_wan = round(_num(row.get("DEAL_AMT"), default=0.0) / 10000.0, 2)
            items.append({
                "trade_date": td,
                "deal_price": round(_num(row.get("DEAL_PRICE")), 2),
                "close_price": round(_num(row.get("CLOSE_PRICE")), 2),
                "premium_pct": prem_pct,
                "deal_amt_wan": amt_wan,
                "buyer_name": str(row.get("BUYER_NAME") or "").strip(),
                "seller_name": str(row.get("SELLER_NAME") or "").strip(),
            })
            if len(items) >= limit:
                break

        avg_prem = round(sum(i["premium_pct"] for i in items) / len(items), 2) if items else None
        total_amt = round(sum(i["deal_amt_wan"] for i in items), 2)
        disc_cnt = sum(1 for i in items if i["premium_pct"] < 0)
        return {
            "ts_code": norm_code,
            "count": len(items),
            "items": items,
            "avg_premium_pct": avg_prem,
            "total_amt_wan": total_amt,
            "discount_count": disc_cnt,
            "source": "eastmoney_dzjy",
            "is_stale": False,
        }

    try:
        data, meta = await get_cache().cached_with_meta(
            f"free:dzjy:{code6}:{days}:{limit}",
            900,
            _load,
            max_age=7200,
            source="eastmoney_dzjy",
        )
        data = data or empty
        data["is_stale"] = bool(meta.get("is_stale"))
        return data
    except Exception as exc:
        logger.debug("[free_ashare] 大宗交易查询跳过 %s: %s", ts_code, exc)
        return empty


# ──────────────────────────────────────────────
# 2. 东财分红送转（RPT_SHAREBONUS_DET）
# ──────────────────────────────────────────────

async def fetch_stock_dividend_em(
    ts_code: str,
    *,
    limit: int = 5,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """查询单只 A 股历史分红送转预案、实施进度与除权除息日。"""
    code6 = _code6(ts_code)
    norm_code = _infer_ts_code(ts_code)
    empty = {"ts_code": norm_code, "count": 0, "items": [], "source": "eastmoney_fhps", "is_stale": False}
    if len(code6) != 6:
        return empty

    async def _load() -> dict[str, Any]:
        url = (
            "https://datacenter-web.eastmoney.com/api/data/v1/get"
            f'?reportName=RPT_SHAREBONUS_DET&columns=ALL&filter=(SECURITY_CODE="{code6}")'
            f"&pageNumber=1&pageSize={max(3, min(15, limit))}&sortColumns=EX_DIVIDEND_DATE&sortTypes=-1"
        )
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.get(url, headers={**_UA_HEADERS, "Referer": "https://data.eastmoney.com/"})
            r.raise_for_status()
            payload = r.json()
        rows = (payload.get("result") or {}).get("data") or []
        items: list[dict[str, Any]] = []
        for row in rows[:limit]:
            items.append({
                "report_date": _fmt_date_str(row.get("REPORT_DATE")),
                "plan_profile": str(row.get("IMPL_PLAN_PROFILE") or "").strip(),
                "ex_dividend_date": _fmt_date_str(row.get("EX_DIVIDEND_DATE")),
                "equity_record_date": _fmt_date_str(row.get("EQUITY_RECORD_DATE")),
                "plan_notice_date": _fmt_date_str(row.get("PLAN_NOTICE_DATE")),
                "assign_progress": str(row.get("ASSIGN_PROGRESS") or "").strip(),
                "pretax_bonus_rmb": _num(row.get("PRETAX_BONUS_RMB"), default=0.0),
                "bonus_it_ratio": row.get("BONUS_IT_RATIO"),
            })
        return {
            "ts_code": norm_code,
            "count": len(items),
            "items": items,
            "source": "eastmoney_fhps",
            "is_stale": False,
        }

    try:
        data, meta = await get_cache().cached_with_meta(
            f"free:fhps:{code6}:{limit}",
            3600,
            _load,
            max_age=43200,
            source="eastmoney_fhps",
        )
        data = data or empty
        data["is_stale"] = bool(meta.get("is_stale"))
        return data
    except Exception as exc:
        logger.debug("[free_ashare] 分红送转查询跳过 %s: %s", ts_code, exc)
        return empty


# ──────────────────────────────────────────────
# 3. 东财公司公告清单与正文 + 合规风险扫描
# ──────────────────────────────────────────────

async def fetch_em_stock_notices(
    ts_code: str,
    *,
    days: int = 60,
    limit: int = 5,
    fetch_body: bool = True,
    body_limit: int = 2,
    timeout: float = 5.0,
) -> list[dict[str, Any]]:
    """查询东财个股公告与正文文本（用于 e-notice 兜底与违规/诉讼/减持/问询关键词排查）。"""
    code6 = _code6(ts_code)
    norm_code = _infer_ts_code(ts_code)
    if len(code6) != 6:
        return []

    cutoff = (date.today() - timedelta(days=max(1, days))).isoformat()
    list_url = (
        "https://np-anotice-stock.eastmoney.com/api/security/ann"
        f"?sr=-1&page_size={max(5, limit * 2)}&page_index=1&ann_type=A&stock_list={code6}"
    )

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.get(list_url, headers={**_UA_HEADERS, "Referer": "https://data.eastmoney.com/"})
            r.raise_for_status()
            rows = ((r.json().get("data") or {}).get("list")) or []

            items: list[dict[str, Any]] = []
            fetched_bodies = 0
            for row in rows:
                ann_date = _fmt_date_str(row.get("notice_date"))
                if ann_date and ann_date < cutoff:
                    continue
                art_code = str(row.get("art_code") or "").strip()
                title = str(row.get("title") or "").strip()
                if not title:
                    continue
                cols = row.get("columns") or []
                category = str(cols[0].get("column_name") or "") if cols and isinstance(cols[0], dict) else ""

                excerpt = ""
                if fetch_body and art_code and fetched_bodies < body_limit:
                    try:
                        cr = await client.get(
                            f"https://np-cnotice-stock.eastmoney.com/api/content/ann?art_code={art_code}&client_source=web&page_index=1",
                            headers={**_UA_HEADERS, "Referer": "https://data.eastmoney.com/"},
                        )
                        if cr.status_code == 200:
                            raw_txt = str((cr.json().get("data") or {}).get("notice_content") or "")
                            clean_txt = re.sub(r"\s+", " ", raw_txt).strip()
                            excerpt = clean_txt[:500]
                            fetched_bodies += 1
                    except Exception:
                        pass

                risk_tags = _extract_risk_tags(f"{title} {excerpt}")
                items.append({
                    "ts_code": norm_code,
                    "art_code": art_code,
                    "title": title,
                    "ann_date": ann_date,
                    "category": category or "公司公告",
                    "url": f"https://data.eastmoney.com/notices/detail/{code6}/{art_code}.html" if art_code else "",
                    "excerpt": excerpt or None,
                    "risk_tags": risk_tags,
                    "source": "eastmoney_notice",
                })
                if len(items) >= limit:
                    break
            return items
    except Exception as exc:
        logger.debug("[free_ashare] 东财公告查询跳过 %s: %s", ts_code, exc)
        return []


# ──────────────────────────────────────────────
# 4. 东财个股逐笔大单（push2 details 汇总）
# ──────────────────────────────────────────────

async def fetch_stock_big_deals(
    ts_code: str,
    *,
    min_amount_wan: float = 50.0,
    pos: int = -400,
) -> dict[str, Any]:
    """统计单只 A 股最近分笔成交中 >= min_amount_wan（万元）的大单买卖流向。"""
    norm_code = _infer_ts_code(ts_code)
    empty = {
        "ts_code": norm_code,
        "min_amount_wan": min_amount_wan,
        "tick_count": 0,
        "big_deal_count": 0,
        "buy_count": 0,
        "sell_count": 0,
        "neutral_count": 0,
        "buy_amount_wan": 0.0,
        "sell_amount_wan": 0.0,
        "net_amount_wan": 0.0,
        "top_deals": [],
        "source": "eastmoney_details",
    }
    code6 = _code6(ts_code)
    if len(code6) != 6:
        return empty

    async def _load() -> dict[str, Any]:
        secid = _secid(code6)
        j = await _em_get_json(
            f"/api/qt/stock/details/get?secid={secid}&fields1=f1,f2,f3,f4&fields2=f51,f52,f53,f54,f55&pos={pos}"
        )
        details = ((j.get("data") or {}).get("details")) or []
        buy_cnt = sell_cnt = neu_cnt = 0
        buy_amt = sell_amt = 0.0
        deals: list[dict[str, Any]] = []

        for raw in details:
            parts = str(raw).split(",")
            if len(parts) < 5:
                continue
            tm, px_s, vol_s, _, bs_s = parts[:5]
            px = _num(px_s, 0.0)
            vol_lots = _num(vol_s, 0.0)
            if px <= 0 or vol_lots <= 0:
                continue
            amt_wan = px * vol_lots * 100.0 / 10000.0
            if amt_wan < min_amount_wan:
                continue
            bs_flag = str(bs_s).strip()
            if bs_flag == "2":
                side = "主买"
                buy_cnt += 1
                buy_amt += amt_wan
            elif bs_flag == "1":
                side = "主卖"
                sell_cnt += 1
                sell_amt += amt_wan
            else:
                side = "中性/竞价"
                neu_cnt += 1
            deals.append({
                "time": tm,
                "price": round(px, 2),
                "vol_lots": int(vol_lots),
                "amount_wan": round(amt_wan, 2),
                "side": side,
            })

        deals.sort(key=lambda x: x["amount_wan"], reverse=True)
        return {
            "ts_code": norm_code,
            "min_amount_wan": min_amount_wan,
            "tick_count": len(details),
            "big_deal_count": len(deals),
            "buy_count": buy_cnt,
            "sell_count": sell_cnt,
            "neutral_count": neu_cnt,
            "buy_amount_wan": round(buy_amt, 2),
            "sell_amount_wan": round(sell_amt, 2),
            "net_amount_wan": round(buy_amt - sell_amt, 2),
            "top_deals": deals[:5],
            "source": "eastmoney_details",
        }

    try:
        data, meta = await get_cache().cached_with_meta(
            f"free:bigdeals:{code6}:{int(min_amount_wan)}",
            60,
            _load,
            max_age=1800,
            source="eastmoney_details",
        )
        data = data or empty
        data["is_stale"] = bool(meta.get("is_stale"))
        return data
    except Exception as exc:
        logger.debug("[free_ashare] 逐笔大单查询跳过 %s: %s", ts_code, exc)
        return empty


# ──────────────────────────────────────────────
# 5. 同花顺涨停详因池兜底（data.10jqka.com.cn）
# ──────────────────────────────────────────────

async def fetch_ths_limit_up_pool(
    trade_date: str | None = None,
    *,
    limit: int = 120,
    timeout: float = 6.0,
) -> list[dict[str, Any]]:
    """拉取同花顺涨停池与涨停原因解析，作为 Tushare kpl_list 缺因时的兜底数据源。"""
    ds = re.sub(r"\D", "", trade_date or "")[:8]
    cache_key = f"free:ths_zt:{ds or 'latest'}:{limit}"

    async def _load() -> list[dict[str, Any]]:
        url = (
            "https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool"
            f"?page=1&limit={max(10, min(200, limit))}"
            "&field=199112,10,9001,330323,330324,330325,9002,330329,133971,133970,1968584,3475914"
            "&filter=HS,GEM2STAR&order_field=330324&order_type=0"
        )
        if ds:
            url += f"&date={ds}"
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.get(url, headers={**_UA_HEADERS, "Referer": "https://data.10jqka.com.cn/"})
            r.raise_for_status()
            payload = r.json()
        info = ((payload.get("data") or {}).get("info")) or []
        out: list[dict[str, Any]] = []
        for row in info:
            c6 = _code6(str(row.get("code") or ""))
            if not c6:
                continue
            out.append({
                "ts_code": _infer_ts_code(c6),
                "code": c6,
                "name": str(row.get("name") or "").strip(),
                "limit_up_type": str(row.get("limit_up_type") or "").strip(),
                "reason_type": str(row.get("reason_type") or "").strip(),
                "high_days": str(row.get("high_days") or "").strip(),
                "change_rate": round(_num(row.get("change_rate")), 2),
                "turnover_rate": round(_num(row.get("turnover_rate")), 2),
                "order_amount_yi": round(_num(row.get("order_amount")) / 1e8, 2),
                "source": "ths_limit_up",
            })
        return out

    try:
        data, _meta = await get_cache().cached_with_meta(
            cache_key, 120, _load, max_age=7200, source="ths_limit_up"
        )
        return data or []
    except Exception as exc:
        logger.debug("[free_ashare] 同花顺涨停池兜底失败: %s", exc)
        return []


async def get_ths_limit_reason_map(trade_date: str | None = None) -> dict[str, dict[str, Any]]:
    rows = await fetch_ths_limit_up_pool(trade_date=trade_date, limit=150)
    return {r["ts_code"]: r for r in rows if r.get("ts_code")}


# ──────────────────────────────────────────────
# 6. 早盘竞价抢筹异动榜（东财/新浪活跃竞价高开 + 本地量比兜底）
# ──────────────────────────────────────────────

def _score_auction_rush(gap_pct: float, volume_ratio: float, amount_yi: float) -> float:
    return round(gap_pct * 1.6 + min(max(volume_ratio, 0.0), 10.0) * 1.2 + min(max(amount_yi, 0.0), 20.0) * 0.4, 2)


async def fetch_call_auction_rush(
    db: AsyncSession | None = None,
    *,
    limit: int = 30,
) -> dict[str, Any]:
    """获取 A 股开盘竞价抢筹排行（高开幅度 × 量比 × 成交额复合排序）。

    优先级：东方财富全市场行情（节点容灾） -> 新浪行情 -> 本地 StockDaily+StockDailyBasic 兜底。
    """
    limit = max(5, min(60, limit))
    items: list[dict[str, Any]] = []
    source = "eastmoney_auction"
    trade_date_str = date.today().isoformat()
    is_stale = False

    # 1) 东财 clist（通过 _em_get_json 复用断路器与多节点兜底）
    try:
        j = await _em_get_json(
            "/api/qt/clist/get?fid=f10&po=1&pz=80&pn=1&np=1&fltt=2&invt=2"
            "&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
            "&fields=f12,f14,f2,f3,f6,f8,f10,f17,f18"
        )
        diff = ((j.get("data") or {}).get("diff")) or []
        for s in diff:
            c6 = str(s.get("f12") or "")
            name = str(s.get("f14") or "").strip()
            open_px = _num(s.get("f17"))
            pre_close = _num(s.get("f18"))
            close_px = _num(s.get("f2"))
            if not c6 or not name or open_px <= 0 or pre_close <= 0:
                continue
            gap_pct = round((open_px - pre_close) / pre_close * 100.0, 2)
            vr = round(_num(s.get("f10")), 2)
            amt_yi = round(_num(s.get("f6")) / 1e8, 2)
            if gap_pct <= 0.5 and vr < 1.5:
                continue
            items.append({
                "ts_code": _infer_ts_code(c6),
                "name": name,
                "open": round(open_px, 2),
                "close": round(close_px, 2),
                "pre_close": round(pre_close, 2),
                "gap_pct": gap_pct,
                "pct_chg": round(_num(s.get("f3")), 2),
                "volume_ratio": vr,
                "turnover_rate": round(_num(s.get("f8")), 2),
                "amount_yi": amt_yi,
                "rush_score": _score_auction_rush(gap_pct, vr, amt_yi),
            })
    except Exception as exc:
        logger.debug("[free_ashare] 东财竞价排行跳过: %s", exc)

    # 2) 新浪财经 A 股实时榜兜底
    if not items:
        source = "sina_auction"
        try:
            url = (
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                "Market_Center.getHQNodeData?page=1&num=60&sort=changepercent&asc=0&node=hs_a"
            )
            rows = await _get_json(url, referer="https://finance.sina.com.cn/")
            if isinstance(rows, list):
                for r in rows:
                    c6 = _code6(str(r.get("code") or r.get("symbol") or ""))
                    name = str(r.get("name") or "").strip()
                    open_px = _num(r.get("open"))
                    pre_close = _num(r.get("settlement"))
                    close_px = _num(r.get("trade"))
                    if not c6 or not name or open_px <= 0 or pre_close <= 0:
                        continue
                    gap_pct = round((open_px - pre_close) / pre_close * 100.0, 2)
                    amt_yi = round(_num(r.get("amount")) / 1e8, 2)
                    if gap_pct <= 0.3:
                        continue
                    items.append({
                        "ts_code": _infer_ts_code(c6),
                        "name": name,
                        "open": round(open_px, 2),
                        "close": round(close_px, 2),
                        "pre_close": round(pre_close, 2),
                        "gap_pct": gap_pct,
                        "pct_chg": round(_num(r.get("changepercent")), 2),
                        "volume_ratio": 1.0,
                        "turnover_rate": round(_num(r.get("turnoverratio")), 2),
                        "amount_yi": amt_yi,
                        "rush_score": _score_auction_rush(gap_pct, 1.0, amt_yi),
                    })
        except Exception as exc:
            logger.debug("[free_ashare] 新浪竞价兜底跳过: %s", exc)

    # 3) 本地数据库最新交易日兜底（显式标记 local_daily & is_stale）
    if not items and db is not None:
        from app.models.market import StockBasic, StockDaily, StockDailyBasic

        source = "local_daily"
        is_stale = True
        latest_day = (await db.execute(select(func.max(StockDaily.trade_date)))).scalar()
        if latest_day:
            trade_date_str = str(latest_day)
            stmt = (
                select(StockDaily, StockBasic.name, StockDailyBasic.volume_ratio, StockDailyBasic.turnover_rate)
                .join(StockBasic, StockBasic.ts_code == StockDaily.ts_code)
                .outerjoin(
                    StockDailyBasic,
                    (StockDailyBasic.ts_code == StockDaily.ts_code) & (StockDailyBasic.trade_date == StockDaily.trade_date),
                )
                .where(
                    StockDaily.trade_date == latest_day,
                    StockDaily.pre_close > 0,
                    StockDaily.open > StockDaily.pre_close,
                )
                .order_by(desc((StockDaily.open - StockDaily.pre_close) / StockDaily.pre_close))
                .limit(limit * 2)
            )
            rows = (await db.execute(stmt)).all()
            for d, name, vr_raw, tr_raw in rows:
                open_px = _num(d.open)
                pre_close = _num(d.pre_close)
                close_px = _num(d.close)
                if open_px <= 0 or pre_close <= 0:
                    continue
                gap_pct = round((open_px - pre_close) / pre_close * 100.0, 2)
                vr = round(_num(vr_raw, 1.0), 2)
                amt_yi = round(_num(d.amount) / 1e5, 2)  # StockDaily.amount 单位千元 -> 亿元
                items.append({
                    "ts_code": d.ts_code,
                    "name": name or d.ts_code,
                    "open": round(open_px, 2),
                    "close": round(close_px, 2),
                    "pre_close": round(pre_close, 2),
                    "gap_pct": gap_pct,
                    "pct_chg": round(_num(d.pct_chg), 2),
                    "volume_ratio": vr,
                    "turnover_rate": round(_num(tr_raw), 2),
                    "amount_yi": amt_yi,
                    "rush_score": _score_auction_rush(gap_pct, vr, amt_yi),
                })

    items.sort(key=lambda x: x["rush_score"], reverse=True)
    return {
        "trade_date": trade_date_str,
        "count": min(len(items), limit),
        "items": items[:limit],
        "source": source,
        "is_stale": is_stale,
    }


def _parse_em_minute_klines(klines: list[str] | None) -> list[dict[str, Any]]:
    """解析东财分时 K 线（f51=时间,f52=开,f53=收,f54=高,f55=低,f56=量,f57=额(元->千元)）。"""
    out: list[dict[str, Any]] = []
    for raw in klines or []:
        parts = str(raw).split(",")
        if len(parts) < 6:
            continue
        t_raw = parts[0].strip()
        try:
            dt = datetime.fromisoformat(t_raw) if len(t_raw) > 16 else datetime.strptime(t_raw, "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        close_px = _num(parts[2])
        if close_px <= 0:
            continue
        open_px = _num(parts[1], close_px)
        high_px = _num(parts[3], max(open_px, close_px))
        low_px = _num(parts[4], min(open_px, close_px))
        vol = _num(parts[5], 0.0)
        amt_k = round(_num(parts[6], 0.0) / 1000.0, 4) if len(parts) > 6 else 0.0
        out.append({
            "trade_time": dt.isoformat(timespec="minutes"),
            "open": open_px,
            "high": high_px,
            "low": low_px,
            "close": close_px,
            "vol": vol,
            "amount": amt_k,
        })
    return out


def _parse_tencent_mkline_rows(rows: list[Any] | None) -> list[dict[str, Any]]:
    """解析腾讯 m5/m1 分钟 K 线（[YYYYMMDDHHMM, open, close, high, low, vol]）。"""
    out: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        t_raw = re.sub(r"\D", "", str(row[0] or ""))
        if len(t_raw) < 12:
            continue
        try:
            dt = datetime.strptime(t_raw[:12], "%Y%m%d%H%M")
        except ValueError:
            continue
        close_px = _num(row[2])
        if close_px <= 0:
            continue
        open_px = _num(row[1], close_px)
        high_px = _num(row[3], max(open_px, close_px))
        low_px = _num(row[4], min(open_px, close_px))
        vol = _num(row[5], 0.0)
        out.append({
            "trade_time": dt.isoformat(timespec="minutes"),
            "open": open_px,
            "high": high_px,
            "low": low_px,
            "close": close_px,
            "vol": vol,
            "amount": 0.0,
        })
    return out


async def fetch_stock_minute_bars(
    ts_code: str,
    *,
    freq: str = "5m",
    limit: int = 96,
) -> dict[str, Any]:
    """获取单只 A 股最近 N 根 5m/1m 分钟 K 线（东财主源 + 腾讯 mkline 兜底，含 provenance 缓存）。"""
    code = _infer_ts_code(ts_code)
    c6 = _code6(ts_code)
    if not c6:
        return {"ts_code": ts_code, "freq": freq, "bars": [], "count": 0, "source": "invalid"}

    klt = 5 if freq == "5m" else 1
    lmt = max(1, min(int(limit or 96), 480))
    cache_key = f"free:minbars:{code}:{freq}:{lmt}"

    async def _load() -> dict[str, Any]:
        bars: list[dict[str, Any]] = []
        source = "unavailable"
        try:
            url = (
                "https://push2his.eastmoney.com/api/qt/stock/kline/get"
                f"?secid={_secid(code)}&fields1=f1,f2,f3,f4,f5,f6"
                f"&fields2=f51,f52,f53,f54,f55,f56,f57&klt={klt}&fqt=1&beg=0&end=20500101&lmt={lmt}"
            )
            data = await _em_get_json(url)
            klines = ((data or {}).get("data") or {}).get("klines") or []
            bars = _parse_em_minute_klines(klines)
            if bars:
                source = f"eastmoney_{freq}"
        except Exception as exc:
            logger.debug("[free_ashare] 东财分钟线失败 %s: %s", code, exc)

        if not bars:
            try:
                prefix = "sh" if c6.startswith(("6", "9")) else "bj" if c6.startswith(("8", "4", "92")) else "sz"
                mkey = f"{prefix}{c6}"
                tf = "m5" if freq == "5m" else "m1"
                url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={mkey},{tf},,{lmt}"
                j = await _get_json(url)
                rows = (((j or {}).get("data") or {}).get(mkey) or {}).get(tf) or []
                bars = _parse_tencent_mkline_rows(rows)
                if bars:
                    source = f"tencent_{tf}"
            except Exception as exc:
                logger.debug("[free_ashare] 腾讯分钟线兜底失败 %s: %s", code, exc)

        return {
            "ts_code": code,
            "freq": freq,
            "bars": bars,
            "count": len(bars),
            "source": source,
        }

    return await get_cache().cached(cache_key, 60, _load)
