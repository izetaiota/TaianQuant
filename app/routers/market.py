import math
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import settings
from app.core.response import ok, fail
from app.schemas.market import PageResult, StockBasicOut, StockDailyOut
from app.routers.auth import current_user
from app.services.tushare_service import TushareService

router = APIRouter(prefix="/market", tags=["行情数据"], dependencies=[Depends(current_user)])

_svc = TushareService()

# 三大指数配置
_INDICES = [
    {"ts_code": "000001.SH", "name": "上证指数"},
    {"ts_code": "399001.SZ", "name": "深证成指"},
    {"ts_code": "399006.SZ", "name": "创业板指"},
    {"ts_code": "000016.SH", "name": "上证50"},
    {"ts_code": "000300.SH", "name": "沪深300"},
    {"ts_code": "000905.SH", "name": "中证500"},
    {"ts_code": "000688.SH", "name": "科创50"},
    {"ts_code": "399330.SZ", "name": "深证100"},
    {"ts_code": "899050.BJ", "name": "北证50"},
]


@router.get("/indices", summary="三大指数最新行情（从本地 DB 读取）")
async def get_indices(
    refresh: bool = Query(False, description="是否先从 Tushare 拉取最新数据"),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text as sa_text
    from app.models.market import IndexDaily

    if refresh:
        try:
            await _svc.sync_index_daily(db)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("sync_index_daily failed: %s", e)

    codes = [i["ts_code"] for i in _INDICES]
    name_map = {i["ts_code"]: i["name"] for i in _INDICES}

    # 每个指数取最新一条
    rows = (await db.execute(
        sa_text(
            "SELECT DISTINCT ON (ts_code) ts_code, trade_date, close, pre_close, change, pct_chg, vol, amount "
            "FROM index_daily WHERE ts_code = ANY(:codes) ORDER BY ts_code, trade_date DESC"
        ),
        {"codes": codes},
    )).mappings().all()

    row_map = {r["ts_code"]: r for r in rows}
    result = []
    for idx in _INDICES:
        r = row_map.get(idx["ts_code"])
        if r:
            result.append({
                "ts_code":   idx["ts_code"],
                "name":      idx["name"],
                "trade_date": str(r["trade_date"]),
                "close":     round(float(r["close"]), 2)     if r["close"]     else None,
                "pre_close": round(float(r["pre_close"]), 2) if r["pre_close"] else None,
                "change":    round(float(r["change"]), 2)    if r["change"]    else None,
                "pct_chg":   round(float(r["pct_chg"]), 4)   if r["pct_chg"]   else None,
                "vol":       float(r["vol"])                  if r["vol"]       else None,
                "amount":    float(r["amount"])               if r["amount"]    else None,
            })
        else:
            result.append({"ts_code": idx["ts_code"], "name": idx["name"], "close": None, "pct_chg": None})
    return ok(result)


@router.get("/index-series", summary="各指数近 N 个交易日收盘序列（驾驶舱迷你走势图用）")
async def get_index_series(
    days: int = Query(30, ge=5, le=250, description="回看交易日数"),
    db: AsyncSession = Depends(get_db),
):
    """一次性返回全部指数的收盘序列，供前端画 sparkline。

    单条 SQL + 窗口函数取每个指数最近 N 条，避免前端按指数发 N 个请求。
    """
    from sqlalchemy import text as sa_text

    codes = [i["ts_code"] for i in _INDICES]
    rows = (await db.execute(
        sa_text(
            """
            SELECT ts_code, trade_date, close FROM (
                SELECT ts_code, trade_date, close,
                       ROW_NUMBER() OVER (PARTITION BY ts_code ORDER BY trade_date DESC) AS rn
                FROM index_daily WHERE ts_code = ANY(:codes)
            ) t WHERE rn <= :n
            ORDER BY ts_code, trade_date ASC
            """
        ),
        {"codes": codes, "n": days},
    )).mappings().all()

    series: dict[str, list] = {c: [] for c in codes}
    for r in rows:
        if r["close"] is None:
            continue
        series[r["ts_code"]].append({
            "t": str(r["trade_date"]),
            "p": round(float(r["close"]), 2),
        })

    return ok([
        {
            "ts_code": idx["ts_code"],
            "name": idx["name"],
            "points": series.get(idx["ts_code"], []),
            # 基准取序列首个收盘价：sparkline 以区间起点判定涨跌着色
            "base": series[idx["ts_code"]][0]["p"] if series.get(idx["ts_code"]) else None,
        }
        for idx in _INDICES
    ])


@router.get("/stock-series", summary="批量个股近 N 个交易日收盘序列（榜单迷你走势图用）")
async def get_stock_series(
    codes: str = Query(..., description="逗号分隔的 ts_code 列表，如 000001.SZ,600000.SH"),
    days: int = Query(20, ge=5, le=120, description="回看交易日数"),
    db: AsyncSession = Depends(get_db),
):
    """一次性返回多只个股的收盘序列，供榜单画 sparkline。

    窗口函数取每只股票最近 N 条，避免前端按行发请求。
    """
    from sqlalchemy import text as sa_text

    code_list = [c.strip() for c in codes.split(",") if c.strip()][:50]
    if not code_list:
        return ok({})

    rows = (await db.execute(
        sa_text(
            """
            SELECT ts_code, trade_date, close FROM (
                SELECT ts_code, trade_date, close,
                       ROW_NUMBER() OVER (PARTITION BY ts_code ORDER BY trade_date DESC) AS rn
                FROM stock_daily WHERE ts_code = ANY(:codes)
            ) t WHERE rn <= :n
            ORDER BY ts_code, trade_date ASC
            """
        ),
        {"codes": code_list, "n": days},
    )).mappings().all()

    series: dict[str, list] = {c: [] for c in code_list}
    for r in rows:
        if r["close"] is None:
            continue
        series.setdefault(r["ts_code"], []).append({
            "t": str(r["trade_date"]),
            "p": round(float(r["close"]), 2),
        })

    return ok({
        c: {
            "points": series.get(c, []),
            "base": series[c][0]["p"] if series.get(c) else None,
        }
        for c in code_list
    })


@router.get("/index-stocks/{ts_code}", summary="指数成分股列表")
async def get_index_stocks(ts_code: str, db: AsyncSession = Depends(get_db)):
    import asyncio
    import tushare as ts
    from sqlalchemy import select, text as sa_text
    from app.models.market import StockBasic, StockDaily

    pro = ts.pro_api(settings.TUSHARE_TOKEN)

    # 获取最近 60 天内的成分股权重（取最新一期）
    end = datetime.today()
    start = end - timedelta(days=60)
    df_w = await asyncio.to_thread(
        pro.index_weight,
        index_code=ts_code,
        start_date=start.strftime("%Y%m%d"),
        end_date=end.strftime("%Y%m%d"),
        fields="index_code,con_code,trade_date,weight",
    )
    if df_w is None or df_w.empty:
        return ok([])

    latest = df_w["trade_date"].max()
    df_w = df_w[df_w["trade_date"] == latest][["con_code", "weight"]].copy()
    codes = df_w["con_code"].tolist()

    # 从本地 stock_basic 取名称
    stmt_b = select(StockBasic.ts_code, StockBasic.name).where(StockBasic.ts_code.in_(codes))
    rows_b = (await db.execute(stmt_b)).all()
    name_map = {r.ts_code: r.name for r in rows_b}

    # 从本地 stock_daily 取最新收盘价
    sub = (
        sa_text(
            "SELECT DISTINCT ON (ts_code) ts_code, trade_date, close, pre_close, change, pct_chg "
            "FROM stock_daily WHERE ts_code = ANY(:codes) ORDER BY ts_code, trade_date DESC"
        )
    )
    rows_d = (await db.execute(sub, {"codes": codes})).mappings().all()
    price_map = {r["ts_code"]: r for r in rows_d}

    result = []
    for _, row in df_w.iterrows():
        code = row["con_code"]
        p = price_map.get(code)
        result.append({
            "ts_code":    code,
            "name":       name_map.get(code, code),
            "weight":     round(float(row["weight"]), 4) if row["weight"] else None,
            "close":      round(float(p["close"]), 2)    if p and p["close"]   else None,
            "change":     round(float(p["change"]), 2)   if p and p["change"]  else None,
            "pct_chg":    round(float(p["pct_chg"]), 2)  if p and p["pct_chg"] else None,
            "trade_date": str(p["trade_date"])            if p else None,
        })

    # 按权重降序
    result.sort(key=lambda x: x["weight"] or 0, reverse=True)
    return ok(result)


@router.get("/stocks", response_model=PageResult, summary="股票列表")
async def list_stocks(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    total, items = await _svc.get_stock_list(db, page=page, page_size=page_size)
    return PageResult(
        total=total,
        page=page,
        page_size=page_size,
        items=[StockBasicOut.model_validate(i) for i in items],
    )


@router.get("/stock/search", summary="股票搜索（代码/名称模糊匹配）")
async def search_stock(
    q: str = Query("", description="搜索关键字，代码或名称"),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import or_, text as sa_text
    from app.models.market import StockBasic

    q = q.strip()
    if not q:
        return ok([])

    rows = (
        await db.execute(
            select(StockBasic)
            .where(
                StockBasic.list_status == "L",
                or_(
                    StockBasic.ts_code.ilike(f"%{q}%"),
                    StockBasic.symbol.ilike(f"%{q}%"),
                    StockBasic.name.ilike(f"%{q}%"),
                ),
            )
            .order_by(StockBasic.ts_code)
            .limit(limit)
        )
    ).scalars().all()

    return ok([
        {
            "ts_code": r.ts_code,
            "symbol": r.symbol,
            "name": r.name,
            "industry": r.industry,
            "market": r.market,
        }
        for r in rows
    ])


@router.get("/industry-list", summary="行业分类列表")
async def get_industry_list(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import text as sa_text
    rows = (await db.execute(sa_text(
        "SELECT DISTINCT industry FROM stock_basic WHERE list_status='L' AND industry IS NOT NULL ORDER BY industry"
    ))).scalars().all()
    return ok(list(rows))


@router.post("/screener", summary="选股器（本地库）")
async def run_screener(body: dict, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import text as sa_text

    page           = int(body.get("page", 1))
    page_size      = int(body.get("page_size", 20))
    filters        = body.get("filters", [])    # [{field, op, value}]
    presets        = body.get("presets", [])    # ['low_pe', ...]
    custom_sig_ids = body.get("custom_signal_ids") or []
    trade_date_str = body.get("trade_date")
    industry       = body.get("industry", "")   # 行业分类
    market         = body.get("market", "")     # 市场类型标识
    keyword        = (body.get("keyword") or "").strip()  # 名称/代码关键字
    sort_by        = body.get("sort_by", "total_mv")
    sort_order     = (body.get("sort_order") or "desc").lower()
    sql_params: dict = {}

    # ── 排序列白名单 ──────────────────────────────────────────────────
    _sort_col_map = {
        "total_mv":      "b.total_mv",
        "circ_mv":       "b.circ_mv",
        "pct_chg":       "d.pct_chg",
        "close":         "d.close",
        "vol":           "d.vol",
        "pe_ttm":        "b.pe_ttm",
        "pb":            "b.pb",
        "turnover_rate": "b.turnover_rate",
        "volume_ratio":  "b.volume_ratio",
    }
    _sort_col = _sort_col_map.get(sort_by, "b.total_mv")
    _sort_dir = "DESC" if sort_order == "desc" else "ASC"

    # ── 基准交易日 ────────────────────────────────────────────────────
    if trade_date_str:
        td_filter = f"b.trade_date = '{trade_date_str}'"
    else:
        td_filter = "b.trade_date = (SELECT MAX(trade_date) FROM stock_daily_basic)"

    # ── WHERE 条件 ────────────────────────────────────────────────────
    where_parts: list[str] = []

    # 名称/代码关键字搜索（ILIKE + 绑定参数，避免 LOWER() 中文编码及 SQL 注入问题）
    if keyword:
        where_parts.append(
            "(s.name ILIKE :kw OR s.ts_code ILIKE :kw OR s.symbol ILIKE :kw)"
        )
        sql_params["kw"] = f"%{keyword}%"

    # 行业过滤
    if industry:
        safe_ind = industry.replace("'", "''")
        where_parts.append(f"s.industry = '{safe_ind}'")

    # 市场类型过滤（科创板/北交所用正则避免 SQLAlchemy text() 处理 % 的问题）
    _market_map = {
        "主板":  "s.market = '主板'",
        "创业板": "s.market = '创业板'",
        "科创板": "s.ts_code ~ '^688'",
        "北交所": "s.ts_code ~ '\\.BJ$'",
    }
    if market and market in _market_map:
        where_parts.append(_market_map[market])

    # 预设条件
    preset_map = {
        "low_pe":           "b.pe_ttm > 0 AND b.pe_ttm <= 30",
        "high_turnover":    "b.turnover_rate >= 5",
        "money_inflow":     "d.pct_chg > 0 AND d.vol > 0",
        "growth":           "b.pe_ttm > 0 AND b.pb > 1",
        "tail_breakout":    "d.pct_chg BETWEEN 3 AND 5 AND b.volume_ratio > 1 AND b.turnover_rate BETWEEN 5 AND 10 AND b.circ_mv BETWEEN 500000 AND 2000000",
        "canslim_momentum": "COALESCE(fi.dt_netprofit_yoy, fi.netprofit_yoy) >= 25 AND d.pct_chg >= 2 AND b.volume_ratio >= 1.2 AND b.pe_ttm > 0",
    }
    needs_fi_join = "canslim_momentum" in presets
    for p in presets:
        if p in preset_map:
            where_parts.append(preset_map[p])

    # 数值范围过滤 [{field, op, value}]
    _op_map   = {"gte": ">=", "lte": "<=", "gt": ">", "lt": "<", "eq": "="}
    _allowed  = {"pe_ttm", "pb", "ps_ttm", "turnover_rate", "close", "pct_chg",
                 "total_mv", "circ_mv", "pe", "ps", "volume_ratio",
                 "vol", "amount"}
    for idx, f in enumerate(filters):
        fld = f.get("field", "")
        op  = _op_map.get(f.get("op", ""), None)
        val = f.get("value")
        if fld not in _allowed or op is None or val is None:
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(num):
            continue
        param_key = f"flt_{idx}"
        sql_params[param_key] = num
        tbl = "d" if fld in ("close", "pct_chg", "vol", "amount") else "b"
        where_parts.append(f"{tbl}.{fld} {op} :{param_key}")

    needs_ind_join = False
    if custom_sig_ids:
        from app.models.strategy import CustomSignal
        from app.services.custom_signal_service import compile_screener_signal_sql

        valid_ids = [int(x) for x in custom_sig_ids if str(x).isdigit()]
        if valid_ids:
            cs_rows = (
                await db.execute(select(CustomSignal).where(CustomSignal.id.in_(valid_ids), CustomSignal.enabled.is_(True)))
            ).scalars().all()
            for cs in cs_rows:
                clause, cparams, cs_needs_ind = compile_screener_signal_sql(
                    cs.conditions or [], cs.logic or "AND", param_prefix=f"cs_{cs.id}"
                )
                if clause:
                    where_parts.append(clause)
                    sql_params.update(cparams)
                    needs_ind_join = needs_ind_join or cs_needs_ind

    ind_join_sql = """
        LEFT JOIN LATERAL (
            SELECT ma5, ma10, ma20, ma60, ema12, ema26,
                   macd_dif, macd_dea, macd_bar, rsi6, rsi14,
                   boll_upper, boll_mid, boll_lower, kdj_k, kdj_d, kdj_j, atr14, obv,
                   cci14, wr14, dmi_pdi, dmi_mdi, adx14, bias6, bias12, bias24, psy12,
                   supertrend, supertrend_dir
            FROM stock_indicator
            WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) ind ON TRUE
    """ if needs_ind_join else ""

    fi_join_sql = """
        LEFT JOIN LATERAL (
            SELECT netprofit_yoy, dt_netprofit_yoy, or_yoy, roe
            FROM stock_fina_indicator
            WHERE ts_code = s.ts_code
            ORDER BY end_date DESC LIMIT 1
        ) fi ON TRUE
    """ if needs_fi_join else ""

    extra_where = (" AND " + " AND ".join(where_parts)) if where_parts else ""

    base_sql = f"""
        SELECT
            s.ts_code, s.name, s.industry,
            s.market,
            SPLIT_PART(s.ts_code, '.', 2) AS exchange,
            d.close, d.pct_chg, d.vol, d.amount,
            b.pe_ttm, b.pb, b.turnover_rate, b.volume_ratio, b.total_mv, b.circ_mv,
            b.trade_date
        FROM stock_basic s
        JOIN LATERAL (
            SELECT open, high, low, close, pct_chg, vol, amount
            FROM stock_daily
            WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        JOIN stock_daily_basic b ON b.ts_code = s.ts_code AND {td_filter}
        {ind_join_sql}
        {fi_join_sql}
        WHERE s.list_status = 'L'
        {extra_where}
    """

    count_sql = sa_text(f"SELECT COUNT(*) FROM ({base_sql}) AS t")
    data_sql  = sa_text(
        f"{base_sql} ORDER BY {_sort_col} {_sort_dir} NULLS LAST "
        f"LIMIT :limit OFFSET :offset"
    )

    total_row = (await db.execute(count_sql, sql_params)).scalar()
    rows = (await db.execute(data_sql, {
        **sql_params,
        "limit": page_size,
        "offset": (page - 1) * page_size,
    })).mappings().all()

    def _sf(v) -> float | None:
        """Safe float: None/NaN/Inf 全部转为 None，避免 JSON 序列化报错。"""
        if v is None:
            return None
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f

    items = []
    for r in rows:
        items.append({
            "ts_code":       r["ts_code"],
            "name":          r["name"],
            "industry":      r["industry"],
            "market":        r["market"],
            "exchange":      r["exchange"],
            "close":         _sf(r["close"]),
            "pct_chg":       _sf(r["pct_chg"]),
            "pe_ttm":        _sf(r["pe_ttm"]),
            "pb":            _sf(r["pb"]),
            "turnover_rate": _sf(r["turnover_rate"]),
            "volume_ratio":  _sf(r["volume_ratio"]),
            "vol":           _sf(r["vol"]),
            "amount":        _sf(r["amount"]),
            "total_mv":      _sf(r["total_mv"]),
            "circ_mv":       _sf(r["circ_mv"]),
            "trade_date":    str(r["trade_date"]) if r["trade_date"] else None,
        })

    return ok({"total": total_row, "page": page, "page_size": page_size, "items": items})


@router.get("/stock-detail/{ts_code}", summary="股票关键指标（本地库）")
async def get_stock_detail(ts_code: str, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import text as sa_text

    sql = sa_text("""
        SELECT
            s.ts_code, s.name, s.area, s.industry, s.market, s.list_date,
            d.trade_date, d.open, d.high, d.low, d.close, d.pre_close,
            d.change, d.pct_chg, d.vol, d.amount,
            b.pe, b.pe_ttm, b.pb, b.ps_ttm, b.dv_ttm,
            b.turnover_rate, b.turnover_rate_f, b.volume_ratio,
            b.total_share, b.float_share, b.free_share,
            b.total_mv, b.circ_mv
        FROM stock_basic s
        JOIN LATERAL (
            SELECT trade_date, open, high, low, close, pre_close, change, pct_chg, vol, amount
            FROM stock_daily WHERE ts_code = :code ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        LEFT JOIN LATERAL (
            SELECT pe, pe_ttm, pb, ps_ttm, dv_ttm,
                   turnover_rate, turnover_rate_f, volume_ratio,
                   total_share, float_share, free_share, total_mv, circ_mv
            FROM stock_daily_basic WHERE ts_code = :code ORDER BY trade_date DESC LIMIT 1
        ) b ON TRUE
        WHERE s.ts_code = :code
    """)
    row = (await db.execute(sql, {"code": ts_code})).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="股票不存在或暂无数据")

    def _f(v, digits=2):
        return round(float(v), digits) if v is not None else None

    pre_close = _f(row["pre_close"])
    close     = _f(row["close"])

    # 计算涨停/跌停价（±10%，ST 股为±5% 但此处统一10%）
    limit_up   = round(pre_close * 1.10, 2) if pre_close else None
    limit_down = round(pre_close * 0.90, 2) if pre_close else None

    # 万元 → 亿元
    def _mv(v):
        return round(float(v) / 10000, 2) if v else None
    # 万股 → 亿股
    def _sh(v):
        return round(float(v) / 10000, 2) if v else None

    return ok({
        "ts_code":      row["ts_code"],
        "name":         row["name"],
        "industry":     row["industry"],
        "area":         row["area"],
        "market":       row["market"],
        "list_date":    str(row["list_date"]) if row["list_date"] else None,
        "trade_date":   str(row["trade_date"]) if row["trade_date"] else None,
        # 价格
        "open":         _f(row["open"]),
        "high":         _f(row["high"]),
        "low":          _f(row["low"]),
        "close":        close,
        "pre_close":    pre_close,
        "change":       _f(row["change"]),
        "pct_chg":      _f(row["pct_chg"]),
        "limit_up":     limit_up,
        "limit_down":   limit_down,
        "amplitude":    round((float(row["high"]) - float(row["low"])) / float(row["pre_close"]) * 100, 2)
                        if row["high"] and row["low"] and row["pre_close"] else None,
        # 成交
        "vol":          _f(row["vol"], 0),
        "amount":       _f(row["amount"], 0),
        # 估值
        "pe":           _f(row["pe"]),
        "pe_ttm":       _f(row["pe_ttm"]),
        "pb":           _f(row["pb"]),
        "ps_ttm":       _f(row["ps_ttm"]),
        "dv_ttm":       _f(row["dv_ttm"]),
        # 换手 & 量比
        "turnover_rate":   _f(row["turnover_rate"]),
        "turnover_rate_f": _f(row["turnover_rate_f"]),
        "volume_ratio":    _f(row["volume_ratio"]),
        # 股本市值
        "total_share":  _sh(row["total_share"]),
        "float_share":  _sh(row["float_share"]),
        "free_share":   _sh(row["free_share"]),
        "total_mv":     _mv(row["total_mv"]),
        "circ_mv":      _mv(row["circ_mv"]),
    })


@router.post("/sync-stock-list", summary="批量同步全量股票基础信息（stock_basic）")
async def sync_stock_list(db: AsyncSession = Depends(get_db)):
    count = await _svc.sync_stock_basic(db)
    return ok({"synced": count})


@router.get("/stock-search", summary="股票搜索（代码前缀 或 名称包含）")
async def search_stocks(
    q: str = Query("", description="搜索关键词"),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import or_
    from app.models.market import StockBasic
    q = q.strip()
    if not q:
        return ok([])
    stmt = (
        select(
            StockBasic.ts_code, StockBasic.name,
            StockBasic.industry, StockBasic.area, StockBasic.market,
        )
        .where(
            or_(
                StockBasic.ts_code.ilike(f"{q}%"),
                StockBasic.name.ilike(f"%{q}%"),
            )
        )
        .order_by(StockBasic.ts_code)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return ok([dict(r) for r in rows])


@router.post("/sync-stock/{ts_code}", summary="同步单只股票：基础信息 + 日线数据（近2年）")
async def sync_single_stock(
    ts_code: str,
    start_date: str | None = Query(None, description="开始日期 YYYYMMDD，默认近2年"),
    db: AsyncSession = Depends(get_db),
):
    import pandas as pd
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models.market import StockBasic

    ts_code = ts_code.upper()
    result: dict = {"ts_code": ts_code, "basic_synced": 0, "daily_synced": 0}

    # 1. 同步 stock_basic（单只）
    try:
        df_b = _svc.pro.stock_basic(
            ts_code=ts_code,
            fields="ts_code,symbol,name,area,industry,market,list_date,list_status",
        )
        if df_b is not None and not df_b.empty:
            df_b = df_b.where(pd.notna(df_b), None)
            records_b = df_b.to_dict("records")
            stmt_b = pg_insert(StockBasic).values(records_b)
            stmt_b = stmt_b.on_conflict_do_update(
                index_elements=["ts_code"],
                set_={
                    "name":       stmt_b.excluded.name,
                    "area":       stmt_b.excluded.area,
                    "industry":   stmt_b.excluded.industry,
                    "market":     stmt_b.excluded.market,
                    "list_status": stmt_b.excluded.list_status,
                },
            )
            await db.execute(stmt_b)
            await db.commit()
            result["basic_synced"] = len(records_b)
    except Exception as exc:
        result["basic_error"] = str(exc)

    # 2. 同步日线数据（近2年 or 自定义起始日）
    if not start_date:
        start_date = (datetime.now() - timedelta(days=730)).strftime("%Y%m%d")
    end_date_str = datetime.now().strftime("%Y%m%d")
    count_d = await _svc.sync_daily(db, ts_code=ts_code, start_date=start_date, end_date=end_date_str)
    result["daily_synced"] = count_d

    return ok(result)


@router.get("/industry-heatmap", summary="行业板块热力图数据")
async def get_industry_heatmap(
    market: str = Query("all", description="市场筛选: all/sh/sz/kcb/cyb/bj"),
    db: AsyncSession = Depends(get_db),
):
    """返回按行业分组的股票数据，供前端 ECharts Treemap 渲染板块热力图。
    value = total_mv（万元），pct_chg = 涨跌幅(%)，size 按市值决定矩形面积。
    market 参数: all=全部A股 sh=上证 sz=深证 kcb=科创板 cyb=创业板 bj=北交所
    """
    from sqlalchemy import text as sa_text
    from collections import defaultdict

    _MARKET_WHERE = {
        "sh":  "AND s.ts_code LIKE '%.SH' AND s.ts_code NOT LIKE '688%.SH'",
        "sz":  "AND s.ts_code LIKE '%.SZ' AND s.market != '创业板'",
        "kcb": "AND s.ts_code LIKE '688%.SH'",
        "cyb": "AND s.market = '创业板'",
        "bj":  "AND s.ts_code LIKE '%.BJ'",
    }
    mf = _MARKET_WHERE.get(market, "")

    sql = sa_text(f"""
        SELECT
            s.industry,
            s.name,
            s.ts_code,
            d.pct_chg,
            d.close,
            d.trade_date,
            b.total_mv
        FROM stock_basic s
        JOIN LATERAL (
            SELECT pct_chg, close, trade_date
            FROM stock_daily
            WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        LEFT JOIN LATERAL (
            SELECT total_mv
            FROM stock_daily_basic
            WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) b ON TRUE
        WHERE s.list_status = 'L'
          AND s.industry IS NOT NULL
          {mf}
        ORDER BY s.industry, b.total_mv DESC NULLS LAST
    """)

    rows = (await db.execute(sql)).mappings().all()

    groups: dict[str, list] = defaultdict(list)
    max_trade_date = None  # 全市场最新交易日
    for r in rows:
        pct = float(r["pct_chg"]) if r["pct_chg"] is not None else 0.0
        mv  = float(r["total_mv"]) if r["total_mv"] is not None else 500.0
        close = float(r["close"]) if r["close"] is not None else None
        td = r["trade_date"]
        if td and (max_trade_date is None or td > max_trade_date):
            max_trade_date = td
        groups[r["industry"]].append({
            "name":     r["name"],
            "ts_code":  r["ts_code"],
            "value":    max(mv, 100.0),
            "pct_chg":  round(pct, 2),
            "close":    round(close, 2) if close is not None else None,
        })

    result = [{"name": k, "children": v} for k, v in groups.items()]
    return ok({"trade_date": str(max_trade_date) if max_trade_date else "", "groups": result})


_local_sync_lock = __import__("threading").Lock()
_local_sync_running = False
_local_sync_state: dict[str, object] = {
    "running": False,
    "start_date": "",
    "end_date": "",
    "current_date": "",
    "daily_records": 0,
    "basic_records": 0,
    "last_error": "",
    "finished_at": "",
}


def _update_local_sync_state(**kwargs: object) -> None:
    with _local_sync_lock:
        _local_sync_state.update(kwargs)


async def _resolve_latest_trade_date(db: AsyncSession) -> date:
    """获取最近一个已收盘的交易日（优先查 trade_calendar，缺失则按工作日回退）"""
    from datetime import timezone
    from sqlalchemy import func
    from app.models.market import TradeCalendar

    bj_now = datetime.now(timezone(timedelta(hours=8)))
    cutoff = bj_now.date()
    if cutoff.weekday() < 5 and (bj_now.hour, bj_now.minute) < (15, 30):
        cutoff -= timedelta(days=1)

    cal_max = (
        await db.execute(
            select(func.max(TradeCalendar.cal_date)).where(
                TradeCalendar.is_open == 1,
                TradeCalendar.cal_date <= cutoff,
            )
        )
    ).scalar_one_or_none()
    if cal_max is not None and (cutoff - cal_max).days <= 10:
        return cal_max

    d = cutoff
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _has_active_celery_worker() -> bool:
    try:
        from app.tasks.celery_app import celery_app
        res = celery_app.control.inspect(timeout=0.8).ping()
        return bool(res)
    except Exception:
        return False


def _run_local_sync_range(start_d: date, end_d: date) -> None:
    """未启动 Celery Worker 时的本地后台同步兜底（独立线程 + 独立事件循环）。"""
    import asyncio
    import logging
    import time
    from app.core.database import task_session
    from app.models.market import TradeCalendar

    global _local_sync_running
    log = logging.getLogger(__name__)

    async def _job() -> None:
        svc = TushareService()
        started_at = datetime.utcnow()
        daily_total = 0
        basic_total = 0
        last_error = ""
        async with task_session() as db:
            # 如有日历表则只跑开市日，减少无意义请求
            cal_rows = (
                await db.execute(
                    select(TradeCalendar.cal_date, TradeCalendar.is_open).where(
                        TradeCalendar.cal_date >= start_d,
                        TradeCalendar.cal_date <= end_d,
                    )
                )
            ).all()
            cal_map = {r[0]: r[1] for r in cal_rows}

            cur = start_d
            while cur <= end_d:
                if cur in cal_map:
                    if cal_map[cur] != 1:
                        cur += timedelta(days=1)
                        continue
                elif cur.weekday() >= 5:
                    cur += timedelta(days=1)
                    continue

                ds = cur.strftime("%Y%m%d")
                _update_local_sync_state(current_date=ds)
                try:
                    daily_total += await svc.sync_daily(db, trade_date=ds)
                except Exception as exc:
                    await db.rollback()
                    last_error = f"daily {ds}: {exc}"
                    log.warning("[local_sync] daily %s 失败: %s", ds, exc)
                try:
                    basic_total += await svc.sync_daily_basic(db, trade_date=ds)
                except Exception as exc:
                    await db.rollback()
                    if not last_error:
                        last_error = f"daily_basic {ds}: {exc}"
                    log.warning("[local_sync] daily_basic %s 失败: %s", ds, exc)
                _update_local_sync_state(
                    daily_records=daily_total,
                    basic_records=basic_total,
                    last_error=last_error,
                )
                time.sleep(0.35)
                cur += timedelta(days=1)

            status = "failed" if (daily_total == 0 and last_error) else "success"
            try:
                await svc.write_sync_log(
                    db,
                    f"sync_latest_local:{start_d.strftime('%Y%m%d')}-{end_d.strftime('%Y%m%d')}",
                    status,
                    records=daily_total + basic_total,
                    error_detail=last_error or None,
                    started_at=started_at,
                )
                if daily_total > 0:
                    await svc.write_sync_log(
                        db, "sync_daily_all", "success", records=daily_total, started_at=started_at
                    )
                if basic_total > 0:
                    await svc.write_sync_log(
                        db, "sync_daily_basic", "success", records=basic_total, started_at=started_at
                    )
            except Exception:
                await db.rollback()

    try:
        asyncio.run(_job())
    except Exception as exc:
        _update_local_sync_state(last_error=str(exc))
    finally:
        with _local_sync_lock:
            _local_sync_running = False
            _local_sync_state["running"] = False
            _local_sync_state["current_date"] = ""
            _local_sync_state["finished_at"] = datetime.utcnow().isoformat()


@router.post("/sync-latest", summary="手动触发最新行情同步（自动校准交易日并补齐缺口）")
async def trigger_sync_latest(
    trade_date: str | None = Query(None, description="指定交易日 YYYYMMDD，默认自动取最近已收盘交易日"),
    db: AsyncSession = Depends(get_db),
):
    """自动计算最近交易日并从库中最新日线起补全缺失区间；若未运行 Celery Worker 则本地后台执行。"""
    import asyncio
    import threading
    from sqlalchemy import func
    from app.models.market import StockDaily
    from app.tasks.sync_tasks import (
        task_sync_daily_all,
        task_sync_daily_all_range,
        task_sync_daily_basic,
        task_sync_daily_basic_range,
    )

    if trade_date:
        end_d = datetime.strptime(trade_date, "%Y%m%d").date()
        start_d = end_d
    else:
        end_d = await _resolve_latest_trade_date(db)
        max_db_date = (await db.execute(select(func.max(StockDaily.trade_date)))).scalar_one_or_none()
        if max_db_date and max_db_date < end_d:
            start_d = max(max_db_date + timedelta(days=1), end_d - timedelta(days=45))
        else:
            start_d = end_d

    start_str = start_d.strftime("%Y%m%d")
    end_str = end_d.strftime("%Y%m%d")

    worker_alive = await asyncio.to_thread(_has_active_celery_worker)
    if worker_alive:
        if start_str == end_str:
            r1 = task_sync_daily_all.apply_async(args=[end_str], queue="history_sync")
            r2 = task_sync_daily_basic.apply_async(args=[end_str], queue="history_sync")
            msg = f"已提交 {end_str} 日线与市值同步任务，约 15~30 秒完成"
        else:
            r1 = task_sync_daily_all_range.apply_async(args=[start_str, end_str], queue="history_sync")
            r2 = task_sync_daily_basic_range.apply_async(args=[start_str, end_str], queue="history_sync")
            msg = f"已提交补全 {start_str}~{end_str} 行情与市值任务，约 30~60 秒完成"
        return ok({"trade_date": end_str, "start_date": start_str, "mode": "celery", "task_ids": [r1.id, r2.id], "message": msg})

    global _local_sync_running
    with _local_sync_lock:
        if _local_sync_running:
            return ok({"trade_date": end_str, "start_date": start_str, "mode": "local_running", "message": f"后台正在补全 {start_str}~{end_str} 数据，正在自动轮询状态..."})
        _local_sync_running = True
        _local_sync_state.update({
            "running": True,
            "start_date": start_str,
            "end_date": end_str,
            "current_date": start_str,
            "daily_records": 0,
            "basic_records": 0,
            "last_error": "",
            "finished_at": "",
        })

    threading.Thread(target=_run_local_sync_range, args=(start_d, end_d), daemon=True).start()
    return ok({
        "trade_date": end_str,
        "start_date": start_str,
        "mode": "local",
        "message": f"未检测到 Celery Worker，已启动本地后台补全 {start_str}~{end_str} 行情与市值，完成后将自动刷新",
    })


@router.get("/sync-latest/status", summary="查询最新行情本地后台同步进度与结果")
async def get_sync_latest_status(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import func
    from app.models.market import StockDaily

    max_db_date = (await db.execute(select(func.max(StockDaily.trade_date)))).scalar_one_or_none()
    with _local_sync_lock:
        snap = dict(_local_sync_state)
    snap["db_trade_date"] = str(max_db_date) if max_db_date else ""
    return ok(snap)


@router.get("/leaders", summary="龙头榜单（涨幅榜/量价龙头/换手异动/行业龙头）")
async def get_leaders(
    type: str = Query("gainers", description="gainers | volume | turnover | industry"),
    limit: int = Query(20, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text as sa_text

    # 通用 SELECT 字段 + JOIN
    _base = """
        SELECT
            s.ts_code, s.name, s.industry,
            d.close, d.pct_chg, d.vol, d.amount,
            b.turnover_rate, b.volume_ratio, b.total_mv, b.pe_ttm,
            b.trade_date
        FROM stock_basic s
        JOIN LATERAL (
            SELECT close, pct_chg, vol, amount
            FROM stock_daily WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) d ON TRUE
        LEFT JOIN LATERAL (
            SELECT turnover_rate, volume_ratio, total_mv, pe_ttm, trade_date
            FROM stock_daily_basic WHERE ts_code = s.ts_code
            ORDER BY trade_date DESC LIMIT 1
        ) b ON TRUE
        WHERE s.list_status = 'L'
          AND s.name NOT LIKE 'ST%%' AND s.name NOT LIKE '%%ST%%'
          AND d.pct_chg IS NOT NULL
    """

    if type == "gainers":
        # 涨幅榜：排除跌停，涨幅从大到小
        sql = sa_text(f"""
            {_base} AND d.pct_chg > -9.9
            ORDER BY d.pct_chg DESC NULLS LAST
            LIMIT :lim
        """)
    elif type == "volume":
        # 量价龙头：涨幅>2% + 量比>1.5 + 换手>2%，按成交额排序
        sql = sa_text(f"""
            {_base}
              AND d.pct_chg > 2
              AND b.volume_ratio > 1.5
              AND b.turnover_rate > 2
            ORDER BY d.amount DESC NULLS LAST
            LIMIT :lim
        """)
    elif type == "turnover":
        # 换手异动：换手率最高，排除涨跌停
        sql = sa_text(f"""
            {_base}
              AND b.turnover_rate > 0
              AND d.pct_chg > -9.9 AND d.pct_chg < 9.9
            ORDER BY b.turnover_rate DESC NULLS LAST
            LIMIT :lim
        """)
    else:
        # industry：每个行业 pct_chg 最高的一只
        sql = sa_text(f"""
            SELECT DISTINCT ON (s.industry)
                s.ts_code, s.name, s.industry,
                d.close, d.pct_chg, d.vol, d.amount,
                b.turnover_rate, b.volume_ratio, b.total_mv, b.pe_ttm,
                b.trade_date
            FROM stock_basic s
            JOIN LATERAL (
                SELECT close, pct_chg, vol, amount
                FROM stock_daily WHERE ts_code = s.ts_code
                ORDER BY trade_date DESC LIMIT 1
            ) d ON TRUE
            LEFT JOIN LATERAL (
                SELECT turnover_rate, volume_ratio, total_mv, pe_ttm, trade_date
                FROM stock_daily_basic WHERE ts_code = s.ts_code
                ORDER BY trade_date DESC LIMIT 1
            ) b ON TRUE
            WHERE s.list_status = 'L'
              AND s.industry IS NOT NULL
              AND s.name NOT LIKE 'ST%%' AND s.name NOT LIKE '%%ST%%'
              AND d.pct_chg IS NOT NULL
            ORDER BY s.industry, d.pct_chg DESC NULLS LAST
            LIMIT :lim
        """)

    import math as _math
    def _sf(v):
        if v is None: return None
        f = float(v)
        return None if (_math.isnan(f) or _math.isinf(f)) else round(f, 2)

    rows = (await db.execute(sql, {"lim": limit if type != "industry" else 200})).mappings().all()
    items = []
    for r in rows:
        items.append({
            "ts_code":       r["ts_code"],
            "name":          r["name"],
            "industry":      r["industry"],
            "close":         _sf(r["close"]),
            "pct_chg":       _sf(r["pct_chg"]),
            "amount":        _sf(r["amount"]),
            "turnover_rate": _sf(r["turnover_rate"]),
            "volume_ratio":  _sf(r["volume_ratio"]),
            "total_mv":      round(float(r["total_mv"]) / 10000, 1) if r["total_mv"] else None,
            "pe_ttm":        _sf(r["pe_ttm"]),
            "trade_date":    str(r["trade_date"]) if r.get("trade_date") else None,
        })

    # industry 类型按行业涨幅再排一次，取各行业第一后按涨幅排名
    if type == "industry":
        items.sort(key=lambda x: x["pct_chg"] or -99, reverse=True)
        items = items[:limit]

    return ok(items)


def _resample_daily_bars(rows: list[dict], freq: str) -> list[dict]:
    """将按时间倒序传入的日线字典聚合为周线(W)或月线(M)，返回时间倒序列表。"""
    if freq == "D" or not rows:
        return rows
    ordered = sorted(rows, key=lambda r: str(r.get("trade_date", "")))
    buckets: dict[tuple[int, int], list[dict]] = {}
    for item in ordered:
        raw_date = str(item.get("trade_date", ""))[:10]
        try:
            dt = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if freq == "W":
            iso = dt.isocalendar()
            key = (int(iso[0]), int(iso[1]))
        else:
            key = (dt.year, dt.month)
        buckets.setdefault(key, []).append(item)

    result: list[dict] = []
    prev_close: float | None = None
    for key in sorted(buckets.keys()):
        grp = buckets[key]
        first, last = grp[0], grp[-1]
        opens = [float(x["open"]) for x in grp if x.get("open") is not None]
        highs = [float(x["high"]) for x in grp if x.get("high") is not None]
        lows = [float(x["low"]) for x in grp if x.get("low") is not None]
        closes = [float(x["close"]) for x in grp if x.get("close") is not None]
        vols = [float(x["vol"]) for x in grp if x.get("vol") is not None]
        amounts = [float(x["amount"]) for x in grp if x.get("amount") is not None]
        open_v = opens[0] if opens else None
        close_v = closes[-1] if closes else None
        pre_v = prev_close if prev_close is not None else (
            float(first["pre_close"]) if first.get("pre_close") is not None else None
        )
        change_v = round(close_v - pre_v, 4) if (close_v is not None and pre_v is not None) else None
        pct_v = (
            round((close_v - pre_v) / pre_v * 100.0, 4)
            if (close_v is not None and pre_v is not None and pre_v > 0)
            else None
        )
        result.append({
            "ts_code": last.get("ts_code"),
            "trade_date": last.get("trade_date"),
            "open": open_v,
            "high": max(highs) if highs else None,
            "low": min(lows) if lows else None,
            "close": close_v,
            "pre_close": pre_v,
            "change": change_v,
            "pct_chg": pct_v,
            "vol": round(sum(vols), 2) if vols else None,
            "amount": round(sum(amounts), 4) if amounts else None,
        })
        if close_v is not None:
            prev_close = close_v

    result.reverse()
    return result


@router.get("/daily/{ts_code}", summary="日线/周线/月线行情")
async def get_daily(
    ts_code: str,
    start_date: date | None = Query(None, description="开始日期 YYYY-MM-DD"),
    end_date: date | None = Query(None, description="结束日期 YYYY-MM-DD"),
    limit: int = Query(200, ge=1, le=1000),
    freq: str = Query("D", pattern="^(D|W|M)$", description="周期：D=日线, W=周线, M=月线"),
    db: AsyncSession = Depends(get_db),
):
    raw_limit = limit if freq == "D" else min(limit * (6 if freq == "W" else 24), 2500)
    rows = await _svc.get_daily(
        db, ts_code=ts_code, start_date=start_date, end_date=end_date, limit=raw_limit
    )
    items = [StockDailyOut.model_validate(r).model_dump(mode='json') for r in rows]
    if freq != "D":
        items = _resample_daily_bars(items, freq)[:limit]
    return ok({"total": len(items), "page": 1, "page_size": limit, "items": items})


@router.get("/minute/{ts_code}", summary="5分钟分时行情（读取 StockMinute）")
async def get_minute(
    ts_code: str,
    limit: int = Query(240, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import desc
    from app.models.market import StockMinute
    from app.services.stock_analysis.research_tools import normalize_ts_code

    code = normalize_ts_code(ts_code)
    rows = (
        await db.execute(
            select(StockMinute)
            .where(StockMinute.ts_code == code)
            .order_by(desc(StockMinute.trade_time))
            .limit(limit)
        )
    ).scalars().all()
    items = [
        {
            "ts_code": r.ts_code,
            "trade_time": r.trade_time.isoformat() if r.trade_time else None,
            "open": float(r.open) if r.open is not None else None,
            "high": float(r.high) if r.high is not None else None,
            "low": float(r.low) if r.low is not None else None,
            "close": float(r.close) if r.close is not None else None,
            "vol": float(r.vol) if r.vol is not None else None,
            "amount": float(r.amount) if r.amount is not None else None,
        }
        for r in rows
    ]
    return ok({"total": len(items), "page": 1, "page_size": limit, "items": items})


@router.get("/stock/{ts_code}/structure", summary="个股因果价格结构与同行 100 基准线")
async def get_stock_structure(
    ts_code: str,
    limit: int = Query(240, ge=30, le=500),
    risk_budget_yuan: float | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
):
    import pandas as pd
    from sqlalchemy import desc
    from app.models.market import IndexDaily, StockBasic, StockDaily
    from app.services.stock_analysis.research_tools import normalize_ts_code
    from app.services.structure_engine import (
        analyze_stock_structure,
        compute_peer_norm_series,
        load_qfq_daily_frame,
    )
    from app.services.system_rules import load_risk_config, load_strategy_config

    scfg = await load_strategy_config(db)
    rcfg = await load_risk_config(db)
    effective_budget = (
        float(risk_budget_yuan)
        if risk_budget_yuan is not None
        else round(float(scfg["initial_capital"]) * float(rcfg["risk_budget_pct"]) / 100.0, 2)
    )
    min_sr = float(rcfg["min_space_risk_ratio"])
    f_left = int(scfg["fractal_left"])
    f_right = int(scfg["fractal_right"])

    code = normalize_ts_code(ts_code)
    df = await load_qfq_daily_frame(db, code, limit=limit)
    if df.empty:
        return ok({"ts_code": code, "available": False, "peer_norm_rows": []})

    snap = analyze_stock_structure(
        df,
        risk_budget_yuan=effective_budget,
        min_space_risk=min_sr,
        left=f_left,
        right=f_right,
    )
    basic = (await db.execute(select(StockBasic).where(StockBasic.ts_code == code))).scalar_one_or_none()
    industry = basic.industry if basic else None

    # 计算同行「100 基准线」（近 20 个交易日 Rel-100 与 Pivot-100）
    peer_rows: list[dict] = []
    try:
        peer_codes = [code]
        name_map = {code: (basic.name if basic else code)}
        if industry:
            peers = (await db.execute(
                select(StockBasic.ts_code, StockBasic.name)
                .where(StockBasic.industry == industry, StockBasic.list_status == "L", StockBasic.ts_code != code)
                .limit(5)
            )).all()
            for pc, pn in peers:
                peer_codes.append(pc)
                name_map[pc] = pn or pc

        price_map: dict[str, pd.Series] = {}
        pivot_map: dict[str, float] = {}
        rz = snap.get("resistance_zone") or {}
        if rz.get("upper"):
            pivot_map[code] = float(rz["upper"])

        for pc in peer_codes:
            p_df = df if pc == code else await load_qfq_daily_frame(db, pc, limit=90)
            if p_df.empty or len(p_df) < 5:
                continue
            price_map[pc] = pd.Series(p_df["close"].tail(20).to_numpy(dtype=float))
            if pc not in pivot_map:
                p_snap = analyze_stock_structure(p_df, min_space_risk=min_sr, left=f_left, right=f_right)
                p_rz = p_snap.get("resistance_zone") or {}
                if p_rz.get("upper"):
                    pivot_map[pc] = float(p_rz["upper"])

        idx_rows = list(reversed((await db.execute(
            select(IndexDaily.close)
            .where(IndexDaily.ts_code == "000001.SH")
            .order_by(desc(IndexDaily.trade_date))
            .limit(20)
        )).scalars().all()))
        if idx_rows:
            price_map["000001.SH"] = pd.Series([float(x) for x in idx_rows if x is not None])
            name_map["000001.SH"] = "上证指数"

        norm = compute_peer_norm_series(price_map, pivot_map=pivot_map)
        for c, info in norm.items():
            peer_rows.append({
                "ts_code": c,
                "name": name_map.get(c, c),
                "is_self": c == code,
                "is_index": c == "000001.SH",
                **info,
            })
    except Exception:
        peer_rows = []

    snap["ts_code"] = code
    snap["industry"] = industry
    snap["peer_norm_rows"] = peer_rows
    return ok(snap)


def _row_to_dict(row: object, fields: tuple[str, ...]) -> dict:
    from decimal import Decimal

    out: dict = {}
    for f in fields:
        val = getattr(row, f, None)
        if val is None:
            out[f] = None
        elif isinstance(val, (date, datetime)):
            out[f] = str(val)
        elif isinstance(val, Decimal):
            out[f] = round(float(val), 4)
        else:
            out[f] = val
    return out


@router.get("/financial/{ts_code}", summary="查询个股估值与财务报表")
async def get_stock_financial(
    ts_code: str,
    limit: int = Query(12, ge=1, le=40),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import desc
    from app.models.market import (
        BalanceSheet,
        CashFlowStatement,
        IncomeStatement,
        StockBasic,
        StockDailyBasic,
        StockFinaIndicator,
    )
    from app.services.stock_analysis.research_tools import normalize_ts_code

    code = normalize_ts_code(ts_code)
    basic = (await db.execute(select(StockBasic).where(StockBasic.ts_code == code))).scalar_one_or_none()
    db_row = (await db.execute(
        select(StockDailyBasic)
        .where(StockDailyBasic.ts_code == code)
        .order_by(desc(StockDailyBasic.trade_date))
        .limit(1)
    )).scalar_one_or_none()

    fina_rows = (await db.execute(
        select(StockFinaIndicator)
        .where(StockFinaIndicator.ts_code == code)
        .order_by(desc(StockFinaIndicator.end_date))
        .limit(limit)
    )).scalars().all()
    inc_rows = (await db.execute(
        select(IncomeStatement)
        .where(IncomeStatement.ts_code == code)
        .order_by(desc(IncomeStatement.end_date))
        .limit(limit)
    )).scalars().all()
    bs_rows = (await db.execute(
        select(BalanceSheet)
        .where(BalanceSheet.ts_code == code)
        .order_by(desc(BalanceSheet.end_date))
        .limit(limit)
    )).scalars().all()
    cf_rows = (await db.execute(
        select(CashFlowStatement)
        .where(CashFlowStatement.ts_code == code)
        .order_by(desc(CashFlowStatement.end_date))
        .limit(limit)
    )).scalars().all()

    return ok({
        "ts_code": code,
        "basic": (
            {
                "ts_code": basic.ts_code,
                "name": basic.name,
                "industry": basic.industry,
                "market": basic.market,
                "area": basic.area,
                "list_date": basic.list_date,
            }
            if basic
            else None
        ),
        "daily_basic": (
            _row_to_dict(
                db_row,
                (
                    "trade_date", "close", "turnover_rate", "turnover_rate_f",
                    "volume_ratio", "pe", "pe_ttm", "pb", "ps", "ps_ttm",
                    "dv_ratio", "dv_ttm", "total_mv", "circ_mv",
                ),
            )
            if db_row
            else None
        ),
        "fina_indicators": [
            _row_to_dict(
                r,
                (
                    "end_date", "ann_date", "eps", "bps", "roe", "roe_waa", "roe_dt",
                    "roe_yearly", "grossprofit_margin", "netprofit_margin",
                    "debt_to_assets", "current_ratio", "quick_ratio",
                    "netprofit_yoy", "dt_netprofit_yoy", "or_yoy", "tr_yoy",
                    "q_sales_yoy", "profit_dedt", "ocfps", "ebit", "arturn", "invturn",
                ),
            )
            for r in fina_rows
        ],
        "income_statements": [
            _row_to_dict(
                r,
                (
                    "end_date", "ann_date", "f_ann_date", "report_type",
                    "total_revenue", "revenue", "total_cogs", "operate_profit",
                    "n_income", "n_income_attr_p", "basic_eps", "diluted_eps",
                ),
            )
            for r in inc_rows
        ],
        "balance_sheets": [
            _row_to_dict(
                r,
                (
                    "end_date", "ann_date", "f_ann_date", "report_type",
                    "total_assets", "total_liab", "total_hldr_eqy_exc_min_int",
                    "money_cap", "accounts_receiv", "inventories",
                    "total_cur_assets", "total_nca", "total_cur_liab", "total_ncl",
                ),
            )
            for r in bs_rows
        ],
        "cash_flows": [
            _row_to_dict(
                r,
                (
                    "end_date", "ann_date", "f_ann_date", "report_type",
                    "n_cashflow_act", "n_cashflow_inv_act", "n_cash_flows_fnc_act",
                    "c_fr_sale_sg", "c_cash_equ_end_period",
                ),
            )
            for r in cf_rows
        ],
    })


@router.post("/sync-financial/{ts_code}", summary="同步单股财务报表与指标")
async def sync_stock_financial(ts_code: str, db: AsyncSession = Depends(get_db)):
    from app.services.stock_analysis.research_tools import normalize_ts_code

    code = normalize_ts_code(ts_code)
    try:
        fina_count = await _svc.sync_fina_indicator(db, code)
        stmt_res = await _svc.sync_statements(db, code, years=3)
        cf_count = await _svc.sync_cashflow(db, code)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Tushare 财务同步失败: {e}")

    db_count = 0
    try:
        end_str = date.today().strftime("%Y%m%d")
        start_str = (date.today() - timedelta(days=30)).strftime("%Y%m%d")
        db_count = await _svc.sync_daily_basic_single_range(db, code, start_str, end_str)
    except Exception:
        db_count = 0

    return ok({
        "ts_code": code,
        "fina_indicator": fina_count,
        "income": stmt_res.get("income", 0),
        "balance_sheet": stmt_res.get("balance_sheet", 0),
        "cashflow": cf_count,
        "daily_basic": db_count,
    })

from app.routers.cockpit import router as _cockpit_router  # noqa: E402
router.include_router(_cockpit_router)
