"""机构持仓 API"""
import math
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.routers.auth import current_user

router = APIRouter(prefix="/institution", tags=["机构持仓"], dependencies=[Depends(current_user)])


def _sf(v) -> Optional[float]:
    if v is None:
        return None
    f = float(v)
    return None if (math.isnan(f) or math.isinf(f)) else round(f, 2)


# ── 1. 机构重仓股排行 ────────────────────────────────────────────────────────

@router.get("/heavy-stocks", summary="机构重仓股排行")
async def get_heavy_stocks(
    limit: int = Query(20, ge=5, le=50),
    inst_type: str = Query("all", description="all | fund | social | qfii"),
    db: AsyncSession = Depends(get_db),
):
    """
    返回机构持股家数最多的股票（取最新报告期）。
    inst_type: all=全部机构 fund=基金 social=社保 qfii=QFII
    """
    count_col = {
        "fund": "ih.fund_count",
        "social": "ih.social_count",
        "qfii": "ih.qfii_count",
    }.get(inst_type, "ih.inst_count")

    ratio_col = "ih.fund_hold_ratio" if inst_type == "fund" else "ih.inst_hold_ratio"

    sql = sa_text(f"""
        SELECT
            ih.ts_code,
            s.name,
            s.industry,
            ih.period,
            ih.inst_count,
            ih.fund_count,
            ih.social_count,
            ih.qfii_count,
            ih.inst_hold_ratio,
            ih.fund_hold_ratio,
            ih.holders,
            d.close,
            d.pct_chg,
            b.total_mv
        FROM institution_holding ih
        JOIN (
            SELECT ts_code, MAX(period) AS max_period
            FROM institution_holding
            GROUP BY ts_code
        ) latest ON ih.ts_code = latest.ts_code AND ih.period = latest.max_period
        JOIN stock_basic s ON s.ts_code = ih.ts_code
        LEFT JOIN LATERAL (
            SELECT close, pct_chg
            FROM stock_daily WHERE ts_code = ih.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        LEFT JOIN LATERAL (
            SELECT total_mv
            FROM stock_daily_basic WHERE ts_code = ih.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) b ON TRUE
        WHERE s.list_status = 'L'
          AND s.name NOT LIKE 'ST%%' AND s.name NOT LIKE '%%ST%%'
          AND {count_col} > 0
        ORDER BY {count_col} DESC, {ratio_col} DESC NULLS LAST
        LIMIT :lim
    """)

    rows = (await db.execute(sql, {"lim": limit})).mappings().all()

    items = []
    for r in rows:
        period_str = r["period"].strftime("%Y-%m-%d") if r["period"] else None
        items.append({
            "ts_code": r["ts_code"],
            "name": r["name"],
            "industry": r["industry"],
            "period": period_str,
            "inst_count": r["inst_count"],
            "fund_count": r["fund_count"],
            "social_count": r["social_count"],
            "qfii_count": r["qfii_count"],
            "inst_hold_ratio": _sf(r["inst_hold_ratio"]),
            "fund_hold_ratio": _sf(r["fund_hold_ratio"]),
            "close": _sf(r["close"]),
            "pct_chg": _sf(r["pct_chg"]),
            "total_mv": round(float(r["total_mv"]) / 10000, 1) if r["total_mv"] else None,
            "holders": r["holders"] or [],
        })

    return ok(items)


# ── 2. 某股票机构持股详情 ─────────────────────────────────────────────────────

@router.get("/holders/{ts_code}", summary="某股票历史机构持股详情")
async def get_stock_holders(
    ts_code: str,
    limit: int = Query(8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    sql = sa_text("""
        SELECT period, ann_date, inst_count, fund_count, social_count,
               qfii_count, inst_hold_ratio, fund_hold_ratio, holders
        FROM institution_holding
        WHERE ts_code = :code
        ORDER BY period DESC
        LIMIT :lim
    """)
    rows = (await db.execute(sql, {"code": ts_code.upper(), "lim": limit})).mappings().all()
    return ok([
        {
            "period": r["period"].strftime("%Y-%m-%d") if r["period"] else None,
            "ann_date": r["ann_date"].strftime("%Y-%m-%d") if r["ann_date"] else None,
            "inst_count": r["inst_count"],
            "fund_count": r["fund_count"],
            "social_count": r["social_count"],
            "qfii_count": r["qfii_count"],
            "inst_hold_ratio": _sf(r["inst_hold_ratio"]),
            "fund_hold_ratio": _sf(r["fund_hold_ratio"]),
            "holders": r["holders"] or [],
        }
        for r in rows
    ])


# ── 3. 北向资金持股排行 ───────────────────────────────────────────────────────

@router.get("/northbound", summary="北向资金持股排行")
async def get_northbound(
    limit: int = Query(20, ge=5, le=50),
    market: Literal["all", "SH", "SZ"] = Query("all", description="all | SH | SZ"),
    db: AsyncSession = Depends(get_db),
):
    mkt_filter = "" if market == "all" else "AND n.market = :market"

    sql = sa_text(f"""
        SELECT
            n.ts_code, n.name, n.market,
            n.trade_date,
            n.hold_amount, n.hold_ratio,
            n.hold_change, n.hold_change_5d,
            n.hold_market_value,
            s.industry,
            d.close, d.pct_chg
        FROM northbound_hold n
        JOIN (
            SELECT ts_code, market, MAX(trade_date) AS max_date
            FROM northbound_hold
            GROUP BY ts_code, market
        ) latest ON n.ts_code = latest.ts_code
            AND n.market = latest.market
            AND n.trade_date = latest.max_date
        LEFT JOIN stock_basic s ON s.ts_code = n.ts_code
        LEFT JOIN LATERAL (
            SELECT close, pct_chg
            FROM stock_daily WHERE ts_code = n.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        WHERE 1=1 {mkt_filter}
        ORDER BY n.hold_amount DESC NULLS LAST
        LIMIT :lim
    """)

    params: dict = {"lim": limit}
    if market != "all":
        params["market"] = market
    rows = (await db.execute(sql, params)).mappings().all()
    return ok([
        {
            "ts_code": r["ts_code"],
            "name": r["name"],
            "market": r["market"],
            "industry": r["industry"],
            "trade_date": r["trade_date"].strftime("%Y%m%d") if r["trade_date"] else None,
            "hold_amount": _sf(r["hold_amount"]),
            "hold_ratio": _sf(r["hold_ratio"]),
            "hold_change": _sf(r["hold_change"]),
            "hold_change_5d": _sf(r["hold_change_5d"]),
            "hold_market_value": _sf(r["hold_market_value"]),
            "close": _sf(r["close"]),
            "pct_chg": _sf(r["pct_chg"]),
        }
        for r in rows
    ])


# ── 4. 手动触发同步（直接执行，无需 Celery） ──────────────────────────────────

@router.post("/sync/institution-holdings", summary="直接同步机构持股季报")
async def trigger_sync_holdings(
    background_tasks: BackgroundTasks,
    period: Optional[str] = Query(None, description="YYYYMMDD，留空=上季末"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.institution_service import sync_institution_holdings
    from datetime import datetime as _dt
    if not period:
        now = _dt.now()
        y, q = now.year, (now.month - 1) // 3
        if q == 0: q, y = 4, y - 1
        period = {1: f"{y}0331", 2: f"{y}0630", 3: f"{y}0930", 4: f"{y}1231"}[q]

    async def _run():
        from app.core.database import AsyncSessionLocal
        async with AsyncSessionLocal() as _db:
            await sync_institution_holdings(_db, period)

    background_tasks.add_task(_run)
    return ok({"period": period, "message": f"正在同步 {period} 季报，约 1~2 分钟后刷新页面查看"})


@router.post("/sync/northbound", summary="直接同步北向资金持股")
async def trigger_sync_northbound(
    background_tasks: BackgroundTasks,
    trade_date: Optional[str] = Query(None, description="YYYYMMDD，留空=今日"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.institution_service import sync_northbound_hold

    async def _run():
        from app.core.database import AsyncSessionLocal
        async with AsyncSessionLocal() as _db:
            await sync_northbound_hold(_db, trade_date)

    background_tasks.add_task(_run)
    return ok({"trade_date": trade_date or "today", "message": "正在同步北向资金持股，约 30~60 秒后刷新"})



# ── 4b. 沪深港通资金流向（东财替补，落库口径） ──────────────────────────────

@router.get("/hsgt/flow", summary="沪深港通资金流向历史")
async def get_hsgt_flow(
    days: int = Query(60, ge=5, le=500, description="回看交易日数"),
    db: AsyncSession = Depends(get_db),
):
    """按交易日升序返回资金流向序列，单位：百万元（Tushare 原始口径）。"""
    rows = (await db.execute(sa_text(
        """
        SELECT trade_date, hgt, sgt, north_money, south_money, ggt_ss, ggt_sz
        FROM (
            SELECT * FROM hsgt_money_flow ORDER BY trade_date DESC LIMIT :n
        ) t
        ORDER BY trade_date ASC
        """
    ), {"n": days})).mappings().all()

    return ok({
        "unit": "百万元",
        "items": [
            {
                "trade_date": r["trade_date"].strftime("%Y-%m-%d"),
                "hgt": _sf(r["hgt"]),
                "sgt": _sf(r["sgt"]),
                "north_money": _sf(r["north_money"]),
                "south_money": _sf(r["south_money"]),
                "ggt_ss": _sf(r["ggt_ss"]),
                "ggt_sz": _sf(r["ggt_sz"]),
            }
            for r in rows
        ],
    })


@router.get("/hsgt/top10", summary="沪深股通十大成交股")
async def get_hsgt_top10(
    trade_date: Optional[str] = Query(None, description="YYYYMMDD，留空=最新交易日"),
    db: AsyncSession = Depends(get_db),
):
    if trade_date:
        where, params = "WHERE trade_date = to_date(:d, 'YYYYMMDD')", {"d": trade_date}
    else:
        where, params = "WHERE trade_date = (SELECT MAX(trade_date) FROM hsgt_top10)", {}

    rows = (await db.execute(sa_text(
        f"""
        SELECT trade_date, ts_code, name, market_type, rank, close, change,
               amount, net_amount, buy, sell
        FROM hsgt_top10 {where}
        ORDER BY market_type, rank
        """
    ), params)).mappings().all()

    return ok({
        "trade_date": rows[0]["trade_date"].strftime("%Y-%m-%d") if rows else None,
        "items": [
            {
                "ts_code": r["ts_code"],
                "name": r["name"],
                "market_type": r["market_type"],
                "rank": r["rank"],
                "close": _sf(r["close"]),
                "change": _sf(r["change"]),
                "amount": _sf(r["amount"]),
                "net_amount": _sf(r["net_amount"]),
                "buy": _sf(r["buy"]),
                "sell": _sf(r["sell"]),
            }
            for r in rows
        ],
    })


@router.post("/sync/hsgt", summary="直接同步沪深港通资金流向")
async def trigger_sync_hsgt(
    background_tasks: BackgroundTasks,
    start_date: Optional[str] = Query(None, description="YYYYMMDD，留空=近15天"),
    end_date: Optional[str] = Query(None, description="YYYYMMDD，留空=今日"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.institution_service import sync_hsgt_flow

    async def _run():
        from app.core.database import AsyncSessionLocal
        async with AsyncSessionLocal() as _db:
            await sync_hsgt_flow(_db, start_date, end_date)

    background_tasks.add_task(_run)
    return ok({"message": "正在同步沪深港通资金流向，约 10~30 秒后刷新"})


# ── 4c. 国家队与宽基 ETF 动向追踪 ────────────────────────────────────────────

_etf_sync_state: dict[str, object] = {
    "running": False,
    "last_error": "",
    "records": 0,
    "synced_etfs": 0,
    "finished_at": "",
}


@router.get("/national-team/etf-flow", summary="宽基/行业 ETF 每日份额净申赎（代理资金流）")
async def get_national_etf_flow(
    days: int = Query(30, ge=5, le=180, description="回看交易日数"),
    category: Optional[str] = Query(None, description="指数分类过滤：all/hs300/zz500/zz1000/sz50/cyb/kc50/a500/industry"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.etf_observer_service import get_etf_flow_overview

    return ok(await get_etf_flow_overview(db, days=days, category=category))


@router.get("/national-team/etf-holders", summary="ETF 定期报告前十大持有人及国家队占比（巨潮资讯）")
async def get_national_etf_holders(
    ts_code: Optional[str] = Query(None, description="指定 ETF 代码，如 510300.SH"),
    period: Optional[str] = Query(None, description="报告期 YYYY-MM-DD"),
    db: AsyncSession = Depends(get_db),
):
    from app.services.etf_observer_service import get_etf_holders_overview

    return ok(await get_etf_holders_overview(db, ts_code=ts_code, period=period))


@router.get("/national-team/stocks", summary="个股十大流通股东里的国家队（汇金/证金）持仓与跨期对比")
async def get_national_team_stock_holdings(
    period: Optional[str] = Query(None, description="报告期 YYYY-MM-DD，默认最新一期"),
    limit: int = Query(50, ge=10, le=200),
    db: AsyncSession = Depends(get_db),
):
    from app.services.etf_observer_service import get_national_team_stocks

    return ok(await get_national_team_stocks(db, period=period, limit=limit))


@router.post("/sync/etf-share", summary="同步重点宽基与行业 ETF 每日份额与净申赎")
async def trigger_sync_etf_share(
    background_tasks: BackgroundTasks,
    days: int = Query(35, ge=5, le=120),
):
    from datetime import datetime as _dt
    from app.services.etf_observer_service import sync_etf_daily_shares

    if _etf_sync_state["running"]:
        return ok({"mode": "running", "message": "ETF 份额后台同步正在进行中，请稍候…"})

    _etf_sync_state.update({
        "running": True,
        "last_error": "",
        "records": 0,
        "synced_etfs": 0,
        "finished_at": "",
    })

    async def _run():
        from app.core.database import task_session
        try:
            async with task_session() as _db:
                res = await sync_etf_daily_shares(_db, days=days)
                _etf_sync_state.update({
                    "records": res.get("records", 0),
                    "synced_etfs": res.get("synced_etfs", 0),
                    "last_error": "; ".join(res.get("errors") or []),
                })
        except Exception as exc:
            _etf_sync_state["last_error"] = str(exc)
        finally:
            _etf_sync_state["running"] = False
            _etf_sync_state["finished_at"] = _dt.utcnow().isoformat()

    background_tasks.add_task(_run)
    return ok({"mode": "started", "message": "已启动 ETF 份额与净申赎后台同步，完成后将自动刷新"})


@router.get("/sync/etf-share/status", summary="查询 ETF 份额后台同步进度与结果")
async def get_sync_etf_share_status():
    return ok(dict(_etf_sync_state))


_holder_sync_state: dict[str, object] = {
    "running": False,
    "current": 0,
    "total": 0,
    "current_code": "",
    "matched_etfs": 0,
    "holder_rows": 0,
    "last_error": "",
    "finished_at": "",
}


@router.post("/sync/etf-holders", summary="同步核心宽基 ETF 定期报告前十大持有人")
async def trigger_sync_etf_holders(
    background_tasks: BackgroundTasks,
    limit_etfs: int = Query(12, ge=1, le=22),
):
    from datetime import datetime as _dt
    from app.services.etf_observer_service import sync_etf_holders_from_cninfo

    if _holder_sync_state["running"]:
        return ok({"mode": "running", "message": "ETF 定期持有人抓取正在进行中，请稍候…"})

    _holder_sync_state.update({
        "running": True,
        "current": 0,
        "total": limit_etfs,
        "current_code": "",
        "matched_etfs": 0,
        "holder_rows": 0,
        "last_error": "",
        "finished_at": "",
    })

    def _on_progress(cur: int, tot: int, code: str, rows: int) -> None:
        _holder_sync_state.update({
            "current": cur,
            "total": tot,
            "current_code": code,
            "holder_rows": rows,
        })

    async def _run():
        from app.core.database import task_session
        try:
            async with task_session() as _db:
                res = await sync_etf_holders_from_cninfo(_db, limit_etfs=limit_etfs, progress_cb=_on_progress)
                _holder_sync_state.update({
                    "matched_etfs": res.get("matched_etfs", 0),
                    "holder_rows": res.get("holder_rows", 0),
                    "last_error": "; ".join(res.get("errors") or []),
                })
        except Exception as exc:
            _holder_sync_state["last_error"] = str(exc)
        finally:
            _holder_sync_state["running"] = False
            _holder_sync_state["finished_at"] = _dt.utcnow().isoformat()

    background_tasks.add_task(_run)
    return ok({"mode": "started", "message": f"正在同步前 {limit_etfs} 只核心 ETF 年报/中报持有人，完成后将自动刷新"})


@router.get("/sync/etf-holders/status", summary="查询 ETF 定期持有人后台抓取进度与结果")
async def get_sync_etf_holders_status():
    return ok(dict(_holder_sync_state))


# ── 5. 数据状态 ───────────────────────────────────────────────────────────────

@router.get("/status", summary="机构数据新鲜度")
async def get_data_status(db: AsyncSession = Depends(get_db)):
    from app.services.institution_service import (
        get_latest_hsgt_date, get_latest_nb_date, get_latest_period,
    )
    latest_period = await get_latest_period(db)
    latest_nb = await get_latest_nb_date(db)
    latest_hsgt = await get_latest_hsgt_date(db)

    # 统计记录数
    cnt_inst = (await db.execute(sa_text("SELECT COUNT(DISTINCT ts_code) FROM institution_holding"))).scalar()
    cnt_nb = (await db.execute(sa_text("SELECT COUNT(*) FROM northbound_hold WHERE trade_date = (SELECT MAX(trade_date) FROM northbound_hold)"))).scalar()
    cnt_hsgt = (await db.execute(sa_text("SELECT COUNT(*) FROM hsgt_money_flow"))).scalar()
    etf_max_d = (await db.execute(sa_text("SELECT MAX(trade_date) FROM etf_daily_share"))).scalar()
    cnt_etf_rows = (await db.execute(sa_text("SELECT COUNT(*) FROM etf_daily_share"))).scalar()
    etf_holder_p = (await db.execute(sa_text("SELECT MAX(period) FROM etf_holder_snapshot"))).scalar()

    return ok({
        "institution_holding": {"latest_period": latest_period, "stock_count": cnt_inst},
        "northbound_hold": {"latest_date": latest_nb, "today_count": cnt_nb},
        "hsgt_money_flow": {
            "latest_date": latest_hsgt.strftime("%Y-%m-%d") if latest_hsgt else None,
            "total_days": cnt_hsgt,
        },
        "etf_daily_share": {
            "latest_date": etf_max_d.strftime("%Y-%m-%d") if etf_max_d else None,
            "total_rows": cnt_etf_rows,
        },
        "etf_holder_snapshot": {
            "latest_period": etf_holder_p.strftime("%Y-%m-%d") if etf_holder_p else None,
        },
    })
