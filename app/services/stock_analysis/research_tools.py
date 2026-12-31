"""投研分析工具集 — 数据质量自检 / 公司一页纸与财务健康诊断 / 多股横向对比 / A股晨会纪要。

设计原则：
1. 数据质量自检依据交易所、板块涨跌幅制度与法定披露截止期判定，不用固定一刀切阈值；
2. 财务与估值工具共享本地财务快照与估值基线，严格记录报告期、公告日、来源与单位；
   历史事实缺失时保留 null 并显式记入 data_gaps，绝不脑补假设；
3. 多股横向对比与晨会纪要逐项标注交易日与报告期口径。
"""
from __future__ import annotations

import asyncio
import logging
import math
import statistics
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.stock_analysis.evidence import limit_percent
from app.services.tushare_service import TushareService, latest_disclosed_period

logger = logging.getLogger(__name__)


def normalize_ts_code(raw: str) -> str:
    """将 6 位数字或小写代码规范化为 Tushare TS 代码（XXXXXX.SH/SZ/BJ）。"""
    code = (raw or "").strip().upper()
    if not code:
        return ""
    if "." in code:
        return code
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    if code.startswith(("8", "4", "92")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def classify_board(ts_code: str, name: str | None = None) -> dict[str, Any]:
    """根据代码前缀与股票名称判定所属板块与法定涨跌幅限制（与 evidence.limit_percent 同源）。"""
    code = normalize_ts_code(ts_code)
    upper_name = (name or "").upper()
    is_st = "ST" in upper_name

    if code.endswith(".BJ") or code.startswith(("8", "4", "92")):
        board = "北交所"
    elif code.startswith("688"):
        board = "科创板"
    elif code.startswith("30"):
        board = "创业板"
    elif code.endswith(".SH"):
        board = "沪市主板"
    elif code.endswith(".SZ"):
        board = "深市主板"
    else:
        board = "A股"

    # 主板 ST 自 2026 年起同为 10%（与 evidence.limit_percent 保持单一真源）
    limit_pct = limit_percent(code)
    return {"board": f"{board}{' (ST)' if is_st else ''}", "limit_pct": limit_pct, "is_st": is_st}


def _sf(value: Any, nd: int | None = 2) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        val = float(value)
    else:
        try:
            val = float(value)
        except (TypeError, ValueError):
            return None
    if not math.isfinite(val):
        return None
    return round(val, nd) if nd is not None else val


def _yi(value: Any, nd: int = 2) -> float | None:
    val = _sf(value, None)
    return round(val / 1e8, nd) if val is not None else None


def _mv_yi(value: Any, nd: int = 2) -> float | None:
    """StockDailyBasic.total_mv / circ_mv 单位为万元，换算成亿元。"""
    val = _sf(value, None)
    return round(val / 1e4, nd) if val is not None else None


def _pct_rank_num(current: float | None, history: list[float]) -> float | None:
    if current is None or len(history) < 10:
        return None
    below = sum(1 for v in history if v <= current)
    return round(below / len(history) * 100, 1)


def _period_str_to_date(period: str | None) -> date | None:
    if not period:
        return None
    clean = period.strip().replace("-", "")
    try:
        return datetime.strptime(clean, "%Y%m%d").date()
    except ValueError:
        return None


def _calc_window_return(closes_desc: list[float], window: int) -> float | None:
    """closes_desc 为按交易日降序排列的收盘价列表，计算近 window 日区间涨跌幅%。"""
    if len(closes_desc) <= window:
        return None
    latest = closes_desc[0]
    base = closes_desc[window]
    if not base or base <= 0:
        return None
    return round((latest / base - 1.0) * 100, 2)


# ---------------------------------------------------------------------------
# 1. 数据质量自检 (data-review)
# ---------------------------------------------------------------------------


async def check_stock_data_quality(
    db: AsyncSession,
    raw_code: str,
    *,
    period: str | None = None,
) -> dict[str, Any]:
    """按交易所板块与法定报告期校验个股行情、指标、估值与财务数据完整性、时效性与有效性。"""
    from app.models.market import (
        BalanceSheet,
        CashFlowStatement,
        IncomeStatement,
        StockBasic,
        StockDaily,
        StockDailyBasic,
        StockFinaIndicator,
        StockIndicator,
        TradeCalendar,
    )

    ts_code = normalize_ts_code(raw_code)
    basic_row = (
        await db.execute(select(StockBasic).where(StockBasic.ts_code == ts_code))
    ).scalar_one_or_none()
    stock_name = basic_row.name if basic_row else ts_code
    board_info = classify_board(ts_code, basic_row.name if basic_row else None)

    latest_mkt_day = await TushareService().latest_trading_day(db, date.today())
    target_period = period or latest_disclosed_period()
    target_period_dt = _period_str_to_date(target_period)

    checks: list[dict[str, Any]] = []

    # 1) 基础档案校验
    basic_issues: list[str] = []
    basic_status = "ok"
    if not basic_row:
        basic_status = "missing"
        basic_issues.append("stock_basic 中未找到该标的记录，请先同步股票基础信息")
    elif basic_row.list_status and basic_row.list_status != "L":
        basic_status = "warning"
        basic_issues.append(f"股票上市状态为 {basic_row.list_status}（非正常上市 L）")
    checks.append({
        "module": "basic",
        "label": "基础档案",
        "status": basic_status,
        "blocking": False,
        "data_date": basic_row.list_date if basic_row else None,
        "count": 1 if basic_row else 0,
        "issues": basic_issues,
    })

    # 2) 日线行情校验（按板块涨跌幅阈值检查 OHLC 异常，并对照交易日历检查滞后）
    daily_rows = (
        await db.execute(
            select(StockDaily)
            .where(StockDaily.ts_code == ts_code)
            .order_by(desc(StockDaily.trade_date))
            .limit(90)
        )
    ).scalars().all()
    price_issues: list[str] = []
    price_status = "ok"
    price_blocking = False
    latest_daily_date = daily_rows[0].trade_date if daily_rows else None

    if not daily_rows:
        price_status = "missing"
        price_blocking = True
        price_issues.append("缺少日线行情（0 条），技术分析模块不可运行")
    else:
        if len(daily_rows) < 30:
            price_status = "warning"
            price_issues.append(f"本地仅 {len(daily_rows)} 个交易日数据（不足 30 日，趋势指标参考价值受限）")

        if latest_mkt_day and latest_daily_date and latest_daily_date < latest_mkt_day:
            open_lag = (
                await db.execute(
                    select(func.count()).select_from(TradeCalendar).where(
                        TradeCalendar.cal_date > latest_daily_date,
                        TradeCalendar.cal_date <= latest_mkt_day,
                        TradeCalendar.is_open == 1,
                    )
                )
            ).scalar() or 0
            if open_lag > 2:
                price_status = "stale"
                price_issues.append(
                    f"日线最新至 {latest_daily_date}，落后最近开市日 {latest_mkt_day} 达 {open_lag} 个交易日"
                )

        # 检查 OHLC 合法性与板块涨跌幅越界（放宽 +2% 容差避免除权/尾盘集合竞价微幅波动误报，并剔除 IPO 前 5 个交易日无涨跌幅窗口）
        limit_cap = board_info["limit_pct"] + 2.0
        ipo_date: date | None = None
        if basic_row and getattr(basic_row, "list_date", None):
            try:
                s_dt = str(basic_row.list_date).strip()
                if len(s_dt) == 8 and s_dt.isdigit():
                    ipo_date = datetime.strptime(s_dt, "%Y%m%d").date()
            except ValueError:
                ipo_date = None
        bad_ohlc = []
        outlier_pct = []
        for idx, r in enumerate(daily_rows[:60]):
            c = _sf(r.close, 4)
            h = _sf(r.high, 4)
            l = _sf(r.low, 4)
            pct = _sf(r.pct_chg, 2)
            in_ipo_window = ipo_date is not None and (r.trade_date - ipo_date).days <= 8
            if c is None or c <= 0 or (h is not None and l is not None and h < l):
                bad_ohlc.append(str(r.trade_date))
            elif (
                pct is not None
                and not in_ipo_window
                and abs(pct) > limit_cap
                and idx < len(daily_rows) - 1
            ):
                outlier_pct.append(f"{r.trade_date}({pct:+.2f}%)")
        if bad_ohlc:
            price_status = "invalid"
            price_blocking = True
            price_issues.append(f"存在无效 OHLC/收盘价（<=0 或 high<low）：{', '.join(bad_ohlc[:3])}")
        if outlier_pct:
            if price_status == "ok":
                price_status = "warning"
            price_issues.append(
                f"近60日存在超出{board_info['board']}(±{board_info['limit_pct']:g}%)涨跌幅的记录（请核对复权/临停/新股）：{', '.join(outlier_pct[:3])}"
            )

    checks.append({
        "module": "price",
        "label": "日线行情",
        "status": price_status,
        "blocking": price_blocking,
        "data_date": latest_daily_date.isoformat() if latest_daily_date else None,
        "count": len(daily_rows),
        "issues": price_issues,
    })

    # 3) 技术指标校验
    latest_ind = (
        await db.execute(
            select(StockIndicator.trade_date)
            .where(StockIndicator.ts_code == ts_code)
            .order_by(desc(StockIndicator.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    ind_issues: list[str] = []
    ind_status = "ok"
    if not latest_ind:
        ind_status = "missing"
        ind_issues.append("暂无已计算的本地技术指标（stock_indicator），将影响技术分析细节")
    elif latest_daily_date and latest_ind < latest_daily_date:
        ind_status = "stale"
        ind_issues.append(f"技术指标滞后于日线（指标 {latest_ind} vs 日线 {latest_daily_date}）")
    checks.append({
        "module": "indicator",
        "label": "技术指标",
        "status": ind_status,
        "blocking": False,
        "data_date": latest_ind.isoformat() if latest_ind else None,
        "count": 1 if latest_ind else 0,
        "issues": ind_issues,
    })

    # 4) 每日估值校验
    latest_val = (
        await db.execute(
            select(StockDailyBasic)
            .where(StockDailyBasic.ts_code == ts_code)
            .order_by(desc(StockDailyBasic.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    val_issues: list[str] = []
    val_status = "ok"
    if not latest_val:
        val_status = "missing"
        val_issues.append("缺少每日估值指标（PE/PB/总市值），同业对比与估值分位将受限")
    else:
        if latest_daily_date and latest_val.trade_date < latest_daily_date:
            val_status = "stale"
            val_issues.append(f"估值指标滞后于日线（估值 {latest_val.trade_date} vs 日线 {latest_daily_date}）")
        if _sf(latest_val.total_mv) is None or (_sf(latest_val.total_mv) or 0) <= 0:
            val_status = "invalid"
            val_issues.append("最新记录总市值为空或非正值")
    checks.append({
        "module": "valuation",
        "label": "估值与市值",
        "status": val_status,
        "blocking": False,
        "data_date": latest_val.trade_date.isoformat() if latest_val else None,
        "count": 1 if latest_val else 0,
        "issues": val_issues,
    })

    # 5) 财务快照校验（对照法定披露截止期）
    latest_inc = (
        await db.execute(
            select(IncomeStatement.end_date)
            .where(IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1")
            .order_by(desc(IncomeStatement.end_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_bal = (
        await db.execute(
            select(BalanceSheet.end_date)
            .where(BalanceSheet.ts_code == ts_code, BalanceSheet.report_type == "1")
            .order_by(desc(BalanceSheet.end_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_fina = (
        await db.execute(
            select(StockFinaIndicator.end_date)
            .where(StockFinaIndicator.ts_code == ts_code)
            .order_by(desc(StockFinaIndicator.end_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_cf = (
        await db.execute(
            select(CashFlowStatement.end_date)
            .where(CashFlowStatement.ts_code == ts_code, CashFlowStatement.report_type == "1")
            .order_by(desc(CashFlowStatement.end_date))
            .limit(1)
        )
    ).scalar_one_or_none()

    fin_issues: list[str] = []
    fin_status = "ok"
    fin_blocking = False
    fin_dates = [d for d in (latest_inc, latest_bal, latest_fina) if d is not None]
    fin_latest = max(fin_dates) if fin_dates else None

    if not fin_dates:
        fin_status = "missing"
        fin_blocking = True
        fin_issues.append("利润表、资产负债表与财务指标均缺失，基本面/财务健康诊断不可用")
    else:
        missing_parts = []
        if not latest_inc:
            missing_parts.append("利润表")
        if not latest_bal:
            missing_parts.append("资产负债表")
        if not latest_fina:
            missing_parts.append("财务指标")
        if not latest_cf:
            missing_parts.append("现金流量表")
        if missing_parts:
            fin_status = "warning"
            fin_issues.append(f"缺少分表：{', '.join(missing_parts)}")
        if target_period_dt and fin_latest and fin_latest < target_period_dt:
            if fin_status == "ok":
                fin_status = "stale"
            fin_issues.append(f"最新财务报告期为 {fin_latest}，落后于法定已披露截止期 {target_period_dt}")

    checks.append({
        "module": "financial",
        "label": "财务快照",
        "status": fin_status,
        "blocking": fin_blocking,
        "data_date": fin_latest.isoformat() if fin_latest else None,
        "count": len(fin_dates),
        "issues": fin_issues,
    })

    blocking_modules = [c["module"] for c in checks if c["blocking"]]
    if blocking_modules:
        overall = "blocked"
    elif any(c["status"] != "ok" for c in checks):
        overall = "warning"
    else:
        overall = "ok"

    return {
        "ts_code": ts_code,
        "stock_name": stock_name,
        "market_board": board_info["board"],
        "limit_pct": board_info["limit_pct"],
        "latest_market_date": latest_mkt_day.isoformat() if latest_mkt_day else None,
        "latest_disclosed_period": target_period,
        "overall_status": overall,
        "blocking_modules": blocking_modules,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# 2. 公司一页纸 & 财务健康诊断 (tear-sheet + ratio-analysis)
# ---------------------------------------------------------------------------


def _diagnose_financial_health(latest: dict[str, Any]) -> list[dict[str, str]]:
    """完全基于服务端已核对指标的规则化财务健康诊断（不虚构任何预测）。"""
    notes: list[dict[str, str]] = []
    roe = latest.get("roe_waa")
    gm = latest.get("grossprofit_margin")
    debt = latest.get("debt_to_assets")
    cr = latest.get("current_ratio")
    rev_yoy = latest.get("or_yoy")
    np_yoy = latest.get("netprofit_yoy")
    cash_q = latest.get("cash_to_profit")

    if roe is not None:
        if roe >= 15:
            notes.append({"level": "good", "title": "盈利回报优秀", "detail": f"加权 ROE 为 {roe:.2f}%，处于较强资本回报区间。"})
        elif roe < 5:
            notes.append({"level": "warn", "title": "资本回报偏低", "detail": f"加权 ROE 为 {roe:.2f}%，需关注资产周转或利润率承压原因。"})

    if gm is not None and gm >= 40:
        notes.append({"level": "good", "title": "毛利护城河较高", "detail": f"毛利率达 {gm:.2f}%，具备较强产品定价权。"})

    if rev_yoy is not None and np_yoy is not None:
        if rev_yoy > 10 and np_yoy > 15:
            notes.append({"level": "good", "title": "营收利润双增", "detail": f"营收同比 {rev_yoy:+.2f}%、归母净利同比 {np_yoy:+.2f}%。"})
        elif rev_yoy < 0 and np_yoy < 0:
            notes.append({"level": "risk", "title": "业绩双降提示", "detail": f"营收同比 {rev_yoy:+.2f}%、归母净利同比 {np_yoy:+.2f}%，处于收缩期。"})

    if cash_q is not None:
        if cash_q >= 1.0:
            notes.append({"level": "good", "title": "净利润含金量充足", "detail": f"经营现金流/归母净利为 {cash_q:.2f}x，利润回款扎实。"})
        elif cash_q < 0.5:
            notes.append({"level": "warn", "title": "现金流覆盖偏弱", "detail": f"经营现金流/归母净利仅 {cash_q:.2f}x，留意应收款或存货占用。"})

    if debt is not None:
        if debt >= 70:
            notes.append({"level": "risk", "title": "资产负债率偏高", "detail": f"资产负债率 {debt:.2f}%（流动比率 {cr if cr is not None else '—'}），关注偿债弹性。"})
        elif debt <= 45 and (cr is None or cr >= 1.5):
            notes.append({"level": "good", "title": "资产负债结构稳健", "detail": f"资产负债率 {debt:.2f}%，财务杠杆可控。"})

    return notes


async def build_tear_sheet(
    db: AsyncSession,
    raw_code: str,
    *,
    period: str | None = None,
) -> dict[str, Any]:
    """构建个股「公司一页纸 + 财务健康诊断」结构化报告。"""
    from app.models.event import HolderTrade, PerformanceForecast, ShareFloat
    from app.models.institution import InstitutionHolding
    from app.models.market import (
        BalanceSheet,
        CashFlowStatement,
        IncomeStatement,
        StockBasic,
        StockDaily,
        StockDailyBasic,
        StockFinaIndicator,
    )

    ts_code = normalize_ts_code(raw_code)
    quality = await check_stock_data_quality(db, ts_code, period=period)
    data_gaps: list[str] = []

    basic = (await db.execute(select(StockBasic).where(StockBasic.ts_code == ts_code))).scalar_one_or_none()
    board_info = classify_board(ts_code, basic.name if basic else None)

    # 行情与估值
    daily_rows = (
        await db.execute(
            select(StockDaily).where(StockDaily.ts_code == ts_code).order_by(desc(StockDaily.trade_date)).limit(70)
        )
    ).scalars().all()
    closes_desc = [_sf(r.close, 4) or 0.0 for r in daily_rows if _sf(r.close, 4) is not None]
    latest_daily = daily_rows[0] if daily_rows else None

    val_latest = (
        await db.execute(
            select(StockDailyBasic)
            .where(StockDailyBasic.ts_code == ts_code)
            .order_by(desc(StockDailyBasic.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()

    hist_rows = (
        await db.execute(
            select(StockDailyBasic.pe_ttm, StockDailyBasic.pb)
            .where(StockDailyBasic.ts_code == ts_code, StockDailyBasic.pe_ttm > 0, StockDailyBasic.pb > 0)
            .order_by(desc(StockDailyBasic.trade_date))
            .limit(750)
        )
    ).all()
    pe_hist = [float(r[0]) for r in hist_rows if r[0] is not None]
    pb_hist = [float(r[1]) for r in hist_rows if r[1] is not None]
    if len(pe_hist) < 250:
        data_gaps.append(f"本地正值估值历史样本仅 {len(pe_hist)} 个交易日（不足一年，分位数仅供参考）")

    valuation = {
        "trade_date": (
            val_latest.trade_date.isoformat() if val_latest
            else (latest_daily.trade_date.isoformat() if latest_daily else None)
        ),
        "close": _sf(latest_daily.close if latest_daily else (val_latest.close if val_latest else None)),
        "pct_chg": _sf(latest_daily.pct_chg if latest_daily else None),
        "pct_5d": _calc_window_return(closes_desc, 5),
        "pct_20d": _calc_window_return(closes_desc, 20),
        "pct_60d": _calc_window_return(closes_desc, 60),
        "total_mv_yi": _mv_yi(val_latest.total_mv) if val_latest else None,
        "circ_mv_yi": _mv_yi(val_latest.circ_mv) if val_latest else None,
        "pe": _sf(val_latest.pe) if val_latest else None,
        "pe_ttm": _sf(val_latest.pe_ttm) if val_latest else None,
        "pb": _sf(val_latest.pb) if val_latest else None,
        "ps_ttm": _sf(val_latest.ps_ttm) if val_latest else None,
        "dv_ratio": _sf(val_latest.dv_ratio) if val_latest else None,
        "turnover_rate": _sf(val_latest.turnover_rate) if val_latest else None,
        "pe_ttm_percentile": _pct_rank_num(_sf(val_latest.pe_ttm) if val_latest else None, pe_hist),
        "pb_percentile": _pct_rank_num(_sf(val_latest.pb) if val_latest else None, pb_hist),
        "hist_samples": len(pe_hist),
        "source": "Tushare daily / daily_basic（本地库）",
    }

    # 财务快照（利润表 + 资产负债表 + 财务指标 + 现金流，按报告期对齐）
    target_dt = _period_str_to_date(period)
    fina_stmt = select(StockFinaIndicator).where(StockFinaIndicator.ts_code == ts_code)
    inc_stmt = select(IncomeStatement).where(IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1")
    bal_stmt = select(BalanceSheet).where(BalanceSheet.ts_code == ts_code, BalanceSheet.report_type == "1")
    cf_stmt = select(CashFlowStatement).where(CashFlowStatement.ts_code == ts_code, CashFlowStatement.report_type == "1")
    if target_dt:
        fina_stmt = fina_stmt.where(StockFinaIndicator.end_date <= target_dt)
        inc_stmt = inc_stmt.where(IncomeStatement.end_date <= target_dt)
        bal_stmt = bal_stmt.where(BalanceSheet.end_date <= target_dt)
        cf_stmt = cf_stmt.where(CashFlowStatement.end_date <= target_dt)

    fina_rows = (await db.execute(fina_stmt.order_by(desc(StockFinaIndicator.end_date)).limit(6))).scalars().all()
    inc_rows = (await db.execute(inc_stmt.order_by(desc(IncomeStatement.end_date)).limit(6))).scalars().all()
    bal_rows = (await db.execute(bal_stmt.order_by(desc(BalanceSheet.end_date)).limit(6))).scalars().all()
    cf_rows = (await db.execute(cf_stmt.order_by(desc(CashFlowStatement.end_date)).limit(6))).scalars().all()

    inc_map = {r.end_date: r for r in inc_rows}
    bal_map = {r.end_date: r for r in bal_rows}
    fina_map = {r.end_date: r for r in fina_rows}
    cf_map = {r.end_date: r for r in cf_rows}
    all_periods = sorted({*inc_map, *bal_map, *fina_map, *cf_map}, reverse=True)[:6]

    if not all_periods:
        data_gaps.append("缺少合并财务报表与财务指标快照")

    financial_periods: list[dict[str, Any]] = []
    for p in all_periods:
        f = fina_map.get(p)
        inc = inc_map.get(p)
        bal = bal_map.get(p)
        cf = cf_map.get(p)
        n_attr = _yi(inc.n_income_attr_p) if inc else None
        ocf = _yi(cf.n_cashflow_act) if cf else None
        cash_q = round(ocf / n_attr, 2) if (ocf is not None and n_attr is not None and abs(n_attr) > 1e-6) else None
        ann = (
            (inc.f_ann_date or inc.ann_date) if inc else None
        ) or (f.ann_date if f else None) or (bal.ann_date if bal else None)
        financial_periods.append({
            "end_date": p.isoformat(),
            "ann_date": ann.isoformat() if ann else None,
            "revenue_yi": _yi(inc.total_revenue or inc.revenue) if inc else None,
            "n_income_attr_p_yi": n_attr,
            "eps": _sf(f.eps if f else (inc.basic_eps if inc else None), 3),
            "roe_waa": _sf(f.roe_waa) if f else None,
            "grossprofit_margin": _sf(f.grossprofit_margin) if f else None,
            "netprofit_margin": _sf(f.netprofit_margin) if f else None,
            "or_yoy": _sf(f.or_yoy) if f else None,
            "netprofit_yoy": _sf(f.netprofit_yoy) if f else None,
            "dt_netprofit_yoy": _sf(f.dt_netprofit_yoy) if f else None,
            "debt_to_assets": _sf(f.debt_to_assets) if f else None,
            "current_ratio": _sf(f.current_ratio) if f else None,
            "quick_ratio": _sf(f.quick_ratio) if f else None,
            "ocf_yi": ocf,
            "cash_to_profit": cash_q,
            "total_assets_yi": _yi(bal.total_assets) if bal else None,
            "money_cap_yi": _yi(bal.money_cap) if bal else None,
        })

    latest_fin = financial_periods[0] if financial_periods else {}
    diagnosis = _diagnose_financial_health(latest_fin) if latest_fin else []
    if latest_fin and latest_fin.get("ocf_yi") is None:
        data_gaps.append(f"报告期 {latest_fin.get('end_date')} 现金流量表暂缺，净利润含金量未计算")

    # 风险与催化证据（近 180 天增减持、解禁、预告、最新季报十大流通股东）
    since_180 = date.today() - timedelta(days=180)
    holder_trades = (
        await db.execute(
            select(HolderTrade)
            .where(HolderTrade.ts_code == ts_code, HolderTrade.ann_date >= since_180)
            .order_by(desc(HolderTrade.ann_date))
            .limit(5)
        )
    ).scalars().all()
    share_floats = (
        await db.execute(
            select(ShareFloat)
            .where(ShareFloat.ts_code == ts_code, ShareFloat.float_date >= since_180)
            .order_by(desc(ShareFloat.float_date))
            .limit(5)
        )
    ).scalars().all()
    forecasts = (
        await db.execute(
            select(PerformanceForecast)
            .where(PerformanceForecast.ts_code == ts_code)
            .order_by(desc(PerformanceForecast.end_date))
            .limit(2)
        )
    ).scalars().all()
    latest_inst_row = (
        await db.execute(
            select(InstitutionHolding)
            .where(InstitutionHolding.ts_code == ts_code)
            .order_by(desc(InstitutionHolding.period))
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_inst_period = latest_inst_row.period if latest_inst_row else None
    inst_holders = []
    if latest_inst_row and isinstance(latest_inst_row.holders, list):
        inst_holders = [
            {
                "holder_name": h.get("holder_name"),
                "holder_type": h.get("holder_type"),
                "hold_ratio": _sf(h.get("hold_ratio")),
                "hold_change": _sf(h.get("hold_change")),
            }
            for h in latest_inst_row.holders[:5]
            if isinstance(h, dict)
        ]

    for chk in quality["checks"]:
        for iss in chk["issues"]:
            if iss not in data_gaps:
                data_gaps.append(f"[{chk['label']}] {iss}")

    return {
        "profile": {
            "ts_code": ts_code,
            "name": basic.name if basic else ts_code,
            "industry": basic.industry if basic else None,
            "area": basic.area if basic else None,
            "market": basic.market if basic else None,
            "board": board_info["board"],
            "limit_pct": board_info["limit_pct"],
            "list_date": basic.list_date if basic else None,
        },
        "valuation": valuation,
        "financial_latest": latest_fin,
        "financial_periods": financial_periods,
        "financial_source": "Tushare income / balancesheet / fina_indicator / cashflow（合并报表，单位：亿元/%）",
        "diagnosis": diagnosis,
        "events": {
            "holder_trades": [
                {
                    "ann_date": h.ann_date.isoformat() if h.ann_date else None,
                    "holder_name": h.holder_name,
                    "in_de": h.in_de,
                    "change_vol": _sf(h.change_vol),
                    "change_ratio": _sf(h.change_ratio),
                }
                for h in holder_trades
            ],
            "share_floats": [
                {
                    "float_date": f.float_date.isoformat() if f.float_date else None,
                    "float_share": _sf(f.float_share),
                    "float_ratio": _sf(f.float_ratio),
                    "share_type": f.share_type,
                }
                for f in share_floats
            ],
            "forecasts": [
                {
                    "end_date": fc.end_date.isoformat() if fc.end_date else None,
                    "ann_date": fc.ann_date.isoformat() if fc.ann_date else None,
                    "type": fc.type,
                    "p_change_min": _sf(fc.p_change_min),
                    "p_change_max": _sf(fc.p_change_max),
                }
                for fc in forecasts
            ],
            "institution_period": latest_inst_period.isoformat() if latest_inst_period else None,
            "top_holders": inst_holders,
        },
        "quality": quality,
        "data_gaps": data_gaps,
    }


# ---------------------------------------------------------------------------
# 3. 多股票横向对比 (stock-comparison & peer-candidates)
# ---------------------------------------------------------------------------


async def get_peer_candidates(db: AsyncSession, raw_code: str, limit: int = 8) -> dict[str, Any]:
    """根据所属行业按最新总市值排序推荐可比公司候选。"""
    from app.models.market import StockBasic, StockDailyBasic

    ts_code = normalize_ts_code(raw_code)
    target = (await db.execute(select(StockBasic).where(StockBasic.ts_code == ts_code))).scalar_one_or_none()
    if not target or not target.industry:
        return {"ts_code": ts_code, "industry": None, "peers": []}

    latest_day = (await db.execute(select(func.max(StockDailyBasic.trade_date)))).scalar_one_or_none()
    if not latest_day:
        rows = (
            await db.execute(
                select(StockBasic)
                .where(StockBasic.industry == target.industry, StockBasic.ts_code != ts_code)
                .limit(limit)
            )
        ).scalars().all()
        return {
            "ts_code": ts_code,
            "industry": target.industry,
            "peers": [{"ts_code": r.ts_code, "name": r.name, "total_mv_yi": None} for r in rows],
        }

    q = (
        await db.execute(
            select(StockBasic.ts_code, StockBasic.name, StockDailyBasic.total_mv, StockDailyBasic.pe_ttm)
            .join(StockDailyBasic, StockDailyBasic.ts_code == StockBasic.ts_code)
            .where(
                StockBasic.industry == target.industry,
                StockBasic.ts_code != ts_code,
                StockDailyBasic.trade_date == latest_day,
            )
            .order_by(desc(StockDailyBasic.total_mv))
            .limit(limit)
        )
    ).all()
    return {
        "ts_code": ts_code,
        "industry": target.industry,
        "trade_date": latest_day.isoformat(),
        "peers": [
            {
                "ts_code": r[0],
                "name": r[1],
                "total_mv_yi": _mv_yi(r[2]),
                "pe_ttm": _sf(r[3]),
            }
            for r in q
        ],
    }


async def compare_stocks(
    db: AsyncSession,
    raw_codes: list[str],
    *,
    period: str | None = None,
) -> dict[str, Any]:
    """多股票横向对比（估值、盈利质量、成长性与区间动量）。"""
    from app.models.market import (
        CashFlowStatement,
        IncomeStatement,
        StockBasic,
        StockDaily,
        StockDailyBasic,
        StockFinaIndicator,
    )

    codes: list[str] = []
    for c in raw_codes:
        nc = normalize_ts_code(c)
        if nc and nc not in codes:
            codes.append(nc)
    if len(codes) < 2:
        raise ValueError("多股横向对比至少需要 2 只股票")
    if len(codes) > 8:
        codes = codes[:8]

    target_dt = _period_str_to_date(period)
    rows_out: list[dict[str, Any]] = []
    data_gaps: list[str] = []

    for code in codes:
        basic = (await db.execute(select(StockBasic).where(StockBasic.ts_code == code))).scalar_one_or_none()
        val = (
            await db.execute(
                select(StockDailyBasic)
                .where(StockDailyBasic.ts_code == code)
                .order_by(desc(StockDailyBasic.trade_date))
                .limit(1)
            )
        ).scalar_one_or_none()
        daily_list = (
            await db.execute(
                select(StockDaily.trade_date, StockDaily.close, StockDaily.pct_chg)
                .where(StockDaily.ts_code == code)
                .order_by(desc(StockDaily.trade_date))
                .limit(65)
            )
        ).all()
        closes = [float(d[1]) for d in daily_list if d[1] is not None]

        f_q = select(StockFinaIndicator).where(StockFinaIndicator.ts_code == code)
        inc_q = select(IncomeStatement).where(IncomeStatement.ts_code == code, IncomeStatement.report_type == "1")
        cf_q = select(CashFlowStatement).where(CashFlowStatement.ts_code == code, CashFlowStatement.report_type == "1")
        if target_dt:
            f_q = f_q.where(StockFinaIndicator.end_date <= target_dt)
            inc_q = inc_q.where(IncomeStatement.end_date <= target_dt)
            cf_q = cf_q.where(CashFlowStatement.end_date <= target_dt)

        fina = (await db.execute(f_q.order_by(desc(StockFinaIndicator.end_date)).limit(1))).scalar_one_or_none()
        inc = (await db.execute(inc_q.order_by(desc(IncomeStatement.end_date)).limit(1))).scalar_one_or_none()
        cf = (await db.execute(cf_q.order_by(desc(CashFlowStatement.end_date)).limit(1))).scalar_one_or_none()

        n_attr = _yi(inc.n_income_attr_p) if inc else None
        ocf = _yi(cf.n_cashflow_act) if cf else None
        cash_q = None
        if inc and cf and inc.end_date == cf.end_date and ocf is not None and n_attr and abs(n_attr) > 1e-6:
            cash_q = round(ocf / n_attr, 2)

        trade_dt = val.trade_date if val else (daily_list[0][0] if daily_list else None)
        fin_dt = fina.end_date if fina else (inc.end_date if inc else None)
        if not val:
            data_gaps.append(f"{code} 缺少估值数据")
        if not fina:
            data_gaps.append(f"{code} 缺少财务指标快照")

        rows_out.append({
            "ts_code": code,
            "name": basic.name if basic else code,
            "industry": basic.industry if basic else None,
            "trade_date": trade_dt.isoformat() if trade_dt else None,
            "report_period": fin_dt.isoformat() if fin_dt else None,
            "close": _sf(daily_list[0][1] if daily_list else (val.close if val else None)),
            "pct_chg": _sf(daily_list[0][2] if daily_list else None),
            "pct_5d": _calc_window_return(closes, 5),
            "pct_20d": _calc_window_return(closes, 20),
            "pct_60d": _calc_window_return(closes, 60),
            "total_mv_yi": _mv_yi(val.total_mv) if val else None,
            "circ_mv_yi": _mv_yi(val.circ_mv) if val else None,
            "pe_ttm": _sf(val.pe_ttm) if val else None,
            "pb": _sf(val.pb) if val else None,
            "ps_ttm": _sf(val.ps_ttm) if val else None,
            "dv_ratio": _sf(val.dv_ratio) if val else None,
            "turnover_rate": _sf(val.turnover_rate) if val else None,
            "roe_waa": _sf(fina.roe_waa) if fina else None,
            "grossprofit_margin": _sf(fina.grossprofit_margin) if fina else None,
            "netprofit_margin": _sf(fina.netprofit_margin) if fina else None,
            "or_yoy": _sf(fina.or_yoy) if fina else None,
            "netprofit_yoy": _sf(fina.netprofit_yoy) if fina else None,
            "debt_to_assets": _sf(fina.debt_to_assets) if fina else None,
            "cash_to_profit": cash_q,
        })

    # 统计同组均值/中位及领跑标的高亮
    stat_fields = [
        ("total_mv_yi", "max"),
        ("pe_ttm", "min_pos"),
        ("pb", "min_pos"),
        ("dv_ratio", "max"),
        ("roe_waa", "max"),
        ("grossprofit_margin", "max"),
        ("or_yoy", "max"),
        ("netprofit_yoy", "max"),
        ("pct_20d", "max"),
    ]
    summary_stats: dict[str, dict[str, Any]] = {}
    highlights: dict[str, str] = {}
    for field_name, mode in stat_fields:
        valid = [(r["ts_code"], r[field_name]) for r in rows_out if r.get(field_name) is not None]
        vals = [v for _, v in valid]
        if vals:
            summary_stats[field_name] = {
                "mean": round(sum(vals) / len(vals), 2),
                "median": round(statistics.median(vals), 2),
            }
            if mode == "max":
                highlights[field_name] = max(valid, key=lambda x: x[1])[0]
            elif mode == "min_pos":
                pos = [(c, v) for c, v in valid if v > 0]
                if pos:
                    highlights[field_name] = min(pos, key=lambda x: x[1])[0]

    distinct_periods = sorted({r["report_period"] for r in rows_out if r.get("report_period")})
    if len(distinct_periods) > 1:
        data_gaps.append(f"注意：所选标的报告期未完全对齐（存在 {', '.join(distinct_periods)}）")

    return {
        "ts_codes": codes,
        "requested_period": period,
        "distinct_periods": distinct_periods,
        "rows": rows_out,
        "summary_stats": summary_stats,
        "highlights": highlights,
        "data_gaps": data_gaps,
    }


# ---------------------------------------------------------------------------
# 4. A 股晨会纪要 (china-morning-note)
# ---------------------------------------------------------------------------


async def _fetch_live_news_safe(limit: int = 8) -> list[dict[str, Any]]:
    try:
        from app.services.cockpit_feeds import fetch_news

        items = await asyncio.wait_for(fetch_news(size=max(12, limit)), timeout=4.0)
        return list(items[:limit]) if items else []
    except Exception as exc:
        logger.debug("[morning_note] 实时快讯跳过: %s", exc)
        return []


async def _synthesize_morning_brief_with_llm(
    db: AsyncSession,
    provider_id: str | None,
    markdown_facts: str,
) -> tuple[str | None, str | None]:
    """可选调用系统已配置大模型润色晨会导语；无配置或超时自动降级。"""
    import httpx

    from app.services.stock_analysis.runner import _load_provider_cfg

    if not provider_id:
        return None, "未指定大模型，仅展示结构化数据纪要"

    api_key, base_url, model = await _load_provider_cfg(db, provider_id)
    if not api_key or not base_url or not model:
        return None, f"模型 {provider_id} 密钥或地址未配置，已降级为结构化数据纪要"

    endpoint = base_url.rstrip("/") + "/chat/completions"
    prompt = (
        "你是 A 股买方投研晨会主持人。基于以下带明确交易日和来源的结构化行情、情绪、资金与快讯，"
        "写出 4 句话以内的「晨会策略导语」（聚焦市场情绪位置、资金态度与今日观察主线）。\n"
        "严格约束：只引用给定文本里的数字与日期，缺失的板块明确说暂缺，不要编造任何个股或数字。\n\n"
        f"{markdown_facts}"
    )
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0.2,
                    "max_tokens": 350,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            text = (payload.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
            return (text or None), None
    except Exception as exc:
        logger.warning("[morning_note] LLM 生成导语失败，降级返回纯数据版: %s", exc)
        return None, f"AI 导语生成失败（{str(exc)[:100]}），已保留完整结构化数据"


def _compute_a_share_environment_score(
    *,
    market_amount_yi: float | None,
    market_amount_ma20_yi: float | None,
    emotion_score: float | None,
    emotion_phase: str | None,
    up_cnt: int,
    down_cnt: int,
    broken_cnt: int,
    max_board: int,
    top_themes: list[dict[str, Any]],
    etf_net_yi: float | None,
    has_limit_pool: bool,
) -> dict[str, Any]:
    """基于纯 A 股内生数据计算盘前/盘中作战环境评分与防守否决闸门。"""
    amount_ratio: float | None = None
    if market_amount_yi is not None and market_amount_ma20_yi and market_amount_ma20_yi > 0:
        amount_ratio = round(market_amount_yi / market_amount_ma20_yi, 3)

    limit_total = up_cnt + broken_cnt
    broken_rate = round(broken_cnt / limit_total * 100.0, 1) if limit_total > 0 else None
    max_theme_cnt = max((int(t.get("count") or 0) for t in top_themes), default=0)

    dimensions: list[dict[str, Any]] = []

    def _add_dim(key: str, label: str, score: int | None, value_text: str) -> None:
        status = "missing" if score is None else ("good" if score == 2 else "neutral" if score == 1 else "weak")
        dimensions.append({
            "key": key,
            "label": label,
            "score": score,
            "max": 2,
            "value_text": value_text,
            "status": status,
        })

    # 1. 两市成交额与20日量能比
    if market_amount_yi is not None:
        ratio_txt = f"（20日均额比 {amount_ratio:.2f}x）" if amount_ratio is not None else ""
        if market_amount_yi >= 12000 or (amount_ratio is not None and amount_ratio >= 1.0 and market_amount_yi >= 8000):
            s_amt = 2
        elif market_amount_yi >= 8000 and (amount_ratio is None or amount_ratio >= 0.85):
            s_amt = 1
        else:
            s_amt = 0
        _add_dim("turnover", "两市成交额", s_amt, f"{round(market_amount_yi)} 亿元{ratio_txt}")
    else:
        _add_dim("turnover", "两市成交额", None, "暂缺")

    # 2. 市场情绪总分
    if emotion_score is not None:
        s_emo = 2 if emotion_score >= 60 else (1 if emotion_score >= 40 else 0)
        phase_txt = f" · {emotion_phase}" if emotion_phase else ""
        _add_dim("emotion", "情绪定位", s_emo, f"{emotion_score:.1f} 分{phase_txt}")
    else:
        _add_dim("emotion", "情绪定位", None, "暂缺")

    # 3. 涨跌停与炸板率生态
    if has_limit_pool:
        br_txt = f" / 炸板率 {broken_rate:.1f}%" if broken_rate is not None else ""
        if up_cnt >= 50 and (broken_rate is None or broken_rate <= 25.0) and up_cnt > down_cnt * 2:
            s_eco = 2
        elif up_cnt >= 25 and (broken_rate is None or broken_rate <= 35.0) and up_cnt >= down_cnt:
            s_eco = 1
        else:
            s_eco = 0
        _add_dim("limit_eco", "涨跌停生态", s_eco, f"涨停 {up_cnt} / 跌停 {down_cnt}{br_txt}")
    else:
        _add_dim("limit_eco", "涨跌停生态", None, "暂缺")

    # 4. 主线梯队与连板高度
    if has_limit_pool:
        if max_board >= 4 and max_theme_cnt >= 5:
            s_lead = 2
        elif max_board >= 2 and max_theme_cnt >= 3:
            s_lead = 1
        else:
            s_lead = 0
        top_name = top_themes[0]["theme"] if top_themes else "无主线"
        _add_dim("mainline", "主线梯队", s_lead, f"最高 {max_board} 板 · {top_name}({max_theme_cnt}家)")
    else:
        _add_dim("mainline", "主线梯队", None, "暂缺")

    # 5. 宽基/行业 ETF 资金态度
    if etf_net_yi is not None:
        s_etf = 2 if etf_net_yi >= 10 else (1 if etf_net_yi > -10 else 0)
        _add_dim("etf_flow", "ETF 净申赎", s_etf, f"{etf_net_yi:+.2f} 亿元")
    else:
        _add_dim("etf_flow", "ETF 净申赎", None, "暂缺")

    scored = [d["score"] for d in dimensions if d["score"] is not None]
    total_score = sum(scored)
    available_max = len(scored) * 2
    ratio_pct = round(total_score / available_max * 100.0, 1) if available_max > 0 else 0.0

    # 防守否决闸门（任一触发均提示控仓或防守）
    defense_gates = [
        {
            "key": "low_turnover",
            "label": "两市成交萎缩（<20日均额85%）",
            "triggered": amount_ratio is not None and amount_ratio < 0.85,
            "detail": f"当前比值 {amount_ratio:.2f}x" if amount_ratio is not None else "缺20日均值对比",
        },
        {
            "key": "weak_theme",
            "label": "主线缺乏跟风梯队（最强题材<3家涨停）",
            "triggered": has_limit_pool and up_cnt > 0 and max_theme_cnt < 3,
            "detail": f"最强题材仅 {max_theme_cnt} 家涨停" if has_limit_pool else "缺涨停池",
        },
        {
            "key": "high_broken_rate",
            "label": "涨停炸板率过高（>35%）",
            "triggered": limit_total >= 10 and broken_rate is not None and broken_rate > 35.0,
            "detail": f"炸板 {broken_cnt}/{limit_total}（{broken_rate:.1f}%）" if broken_rate is not None else "样本不足",
        },
        {
            "key": "down_limit_spread",
            "label": "跌停蔓延（跌停≥20家或超过涨停数）",
            "triggered": has_limit_pool and (down_cnt >= 20 or (down_cnt > up_cnt and down_cnt > 0)),
            "detail": f"跌停 {down_cnt} vs 涨停 {up_cnt}",
        },
        {
            "key": "emotion_ice",
            "label": "市场情绪处于冰点/退潮（<35分）",
            "triggered": (emotion_score is not None and emotion_score < 35.0) or (emotion_phase in {"冰点", "退潮"}),
            "detail": f"情绪分 {emotion_score:.1f}（{emotion_phase or '—'}）" if emotion_score is not None else "缺情绪分",
        },
    ]
    triggered_cnt = sum(1 for g in defense_gates if g["triggered"])

    if available_max == 0:
        stance, stance_level = "数据不足", "neutral"
        action_hint = "请先同步指数日线、市场情绪与涨跌停池数据。"
    elif triggered_cnt >= 2 or ratio_pct < 40.0:
        stance, stance_level = "偏弱防守", "defense"
        action_hint = "触发多项防守闸门或内生评分偏弱，建议降低仓位至 20%–40%，以控回撤和等待主线重聚为主。"
    elif triggered_cnt == 1 or ratio_pct < 70.0:
        stance, stance_level = "中性震荡", "neutral"
        action_hint = "存在结构性分歧或局部防守约束，建议控制半仓以内，仅低吸强主线核心或缩量回踩标的。"
    else:
        stance, stance_level = "偏强积极", "strong"
        action_hint = "量能、情绪、梯队与资金形成共振且无防守闸门触发，可围绕主线中军与核心梯队正常参与。"

    return {
        "total_score": total_score,
        "max_score": available_max,
        "ratio_pct": ratio_pct,
        "stance": stance,
        "stance_level": stance_level,
        "action_hint": action_hint,
        "market_amount_yi": round(market_amount_yi, 2) if market_amount_yi is not None else None,
        "market_amount_ma20_yi": round(market_amount_ma20_yi, 2) if market_amount_ma20_yi is not None else None,
        "market_amount_ratio": amount_ratio,
        "broken_rate_pct": broken_rate,
        "dimensions": dimensions,
        "defense_gates": defense_gates,
        "triggered_gate_count": triggered_cnt,
    }


async def build_morning_note(
    db: AsyncSession,
    *,
    trade_date: str | None = None,
    with_ai: bool = False,
    provider: str | None = None,
) -> dict[str, Any]:
    """生成 A 股晨会纪要，逐项标注交易日与数据来源。"""
    from app.models.institution import EtfDailyShare, HsgtMoneyFlow
    from app.models.market import IndexDaily
    from app.models.short_term import MarketEmotionSnapshot, StockKplLimit, StockLimitPool, StockTopList

    svc = TushareService()
    target_day = await svc.resolve_trade_date(db, trade_date)
    if target_day is None:
        target_day = (await db.execute(select(func.max(IndexDaily.trade_date)))).scalar_one_or_none() or date.today()

    # 1) 核心指数（取 <= target_day 的最近一日）
    idx_day = (
        await db.execute(
            select(func.max(IndexDaily.trade_date)).where(IndexDaily.trade_date <= target_day)
        )
    ).scalar_one_or_none()
    idx_rows = []
    if idx_day:
        name_map = {item["ts_code"]: item["name"] for item in svc.INDEX_LIST}
        rows = (await db.execute(select(IndexDaily).where(IndexDaily.trade_date == idx_day))).scalars().all()
        idx_rows = [
            {
                "ts_code": r.ts_code,
                "name": name_map.get(r.ts_code, r.ts_code),
                "trade_date": r.trade_date.isoformat(),
                "close": _sf(r.close),
                "pct_chg": _sf(r.pct_chg),
                "amount_yi": round((_sf(r.amount, 2) or 0.0) / 1e5, 2) if r.amount is not None else None,
            }
            for r in rows
        ]

    # 2) 市场情绪 & 涨跌停统计 & 热门题材 & 龙虎榜
    emo = (
        await db.execute(
            select(MarketEmotionSnapshot)
            .where(MarketEmotionSnapshot.trade_date <= target_day)
            .order_by(desc(MarketEmotionSnapshot.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    emo_day = emo.trade_date if emo else idx_day

    up_cnt = down_cnt = broken_cnt = max_board = 0
    top_themes: list[dict[str, Any]] = []
    lhb_top: list[dict[str, Any]] = []
    if emo_day:
        pool_rows = (
            await db.execute(select(StockLimitPool).where(StockLimitPool.trade_date == emo_day))
        ).scalars().all()
        for p in pool_rows:
            if p.limit_type == "U":
                up_cnt += 1
                max_board = max(max_board, int(p.limit_times or 1))
            elif p.limit_type == "D":
                down_cnt += 1
            elif p.limit_type == "Z":
                broken_cnt += 1

        kpl_rows = (
            await db.execute(select(StockKplLimit.theme).where(StockKplLimit.trade_date == emo_day))
        ).all()
        theme_counts: dict[str, int] = {}
        for (theme_val,) in kpl_rows:
            if theme_val:
                theme_counts[theme_val] = theme_counts.get(theme_val, 0) + 1
        top_themes = [
            {"theme": k, "count": v}
            for k, v in sorted(theme_counts.items(), key=lambda x: x[1], reverse=True)[:6]
        ]

        lhb_rows = (
            await db.execute(
                select(StockTopList)
                .where(StockTopList.trade_date == emo_day)
                .order_by(desc(StockTopList.net_amount))
                .limit(5)
            )
        ).scalars().all()
        lhb_top = [
            {
                "ts_code": r.ts_code,
                "name": r.name,
                "pct_chg": _sf(getattr(r, "pct_change", None)),
                "net_amount_wan": round((_sf(r.net_amount, 2) or 0.0) / 1e4, 1) if r.net_amount is not None else None,
            }
            for r in lhb_rows
        ]

    # 3) 沪深港通 & 宽基 ETF 资金代理
    hsgt = (
        await db.execute(
            select(HsgtMoneyFlow)
            .where(HsgtMoneyFlow.trade_date <= target_day)
            .order_by(desc(HsgtMoneyFlow.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()
    etf_day = (
        await db.execute(
            select(func.max(EtfDailyShare.trade_date)).where(EtfDailyShare.trade_date <= target_day)
        )
    ).scalar_one_or_none()
    etf_net_yi: float | None = None
    if etf_day:
        etf_sum = (
            await db.execute(
                select(func.sum(EtfDailyShare.net_inflow_amt)).where(EtfDailyShare.trade_date == etf_day)
            )
        ).scalar_one_or_none()
        etf_net_yi = _sf(etf_sum)

    # 3b) A 股两市近 20 个交易日总成交额均值（用于量能对比与防守闸门）
    market_amount_yi: float | None = None
    market_amount_ma20_yi: float | None = None
    if idx_day:
        sh_sz = [r["amount_yi"] for r in idx_rows if r["ts_code"] in ("000001.SH", "399001.SZ") and r["amount_yi"] is not None]
        if sh_sz:
            market_amount_yi = round(sum(sh_sz), 2)
        amt_hist_rows = (
            await db.execute(
                select(IndexDaily.trade_date, func.sum(IndexDaily.amount))
                .where(
                    IndexDaily.ts_code.in_(["000001.SH", "399001.SZ"]),
                    IndexDaily.trade_date <= idx_day,
                )
                .group_by(IndexDaily.trade_date)
                .order_by(desc(IndexDaily.trade_date))
                .limit(20)
            )
        ).all()
        valid_days = [round(float(tot) / 1e5, 2) for _, tot in amt_hist_rows if tot is not None and float(tot) > 0]
        if valid_days:
            if market_amount_yi is None:
                market_amount_yi = valid_days[0]
            market_amount_ma20_yi = round(sum(valid_days) / len(valid_days), 2)

    env_scorecard = _compute_a_share_environment_score(
        market_amount_yi=market_amount_yi,
        market_amount_ma20_yi=market_amount_ma20_yi,
        emotion_score=_sf(emo.emotion_score, 1) if emo else None,
        emotion_phase=emo.phase if emo else None,
        up_cnt=up_cnt,
        down_cnt=down_cnt,
        broken_cnt=broken_cnt,
        max_board=max_board,
        top_themes=top_themes,
        etf_net_yi=etf_net_yi,
        has_limit_pool=emo_day is not None,
    )

    # 4) 7x24 快讯
    news_items = await _fetch_live_news_safe(limit=8)

    # 组装 Markdown
    md_lines: list[str] = [f"# A股投研晨会纪要（基准日：{target_day.isoformat()}）", ""]
    md_lines.append("## 零、A 股作战环境评分与防守闸门（纯 A 股内生口径）")
    md_lines.append(
        f"- 综合评分：**{env_scorecard['total_score']} / {env_scorecard['max_score']}**（{env_scorecard['ratio_pct']}%）"
        f" · 定档：**{env_scorecard['stance']}** · 触发防守闸门：**{env_scorecard['triggered_gate_count']}** 项"
    )
    md_lines.append(f"- 执行建议：{env_scorecard['action_hint']}")
    dim_summary = " ｜ ".join(f"{d['label']}({d['score'] if d['score'] is not None else '—'}/2:{d['value_text']})" for d in env_scorecard["dimensions"])
    md_lines.append(f"- 分项得分：{dim_summary}")
    triggered_labels = [f"{g['label']}({g['detail']})" for g in env_scorecard["defense_gates"] if g["triggered"]]
    md_lines.append(
        f"- 防守否决闸门：{'；'.join(triggered_labels) if triggered_labels else '全部通过，未触发强制防守规则'}"
    )
    md_lines.append("")
    if emo:
        emo_score = _sf(emo.emotion_score, 1)
        md_lines.append(f"## 一、市场情绪定位（交易日：{emo.trade_date}｜来源：情绪快照）")
        md_lines.append(
            f"- 情绪总分：**{emo_score}**（阶段：**{emo.phase}**，置信度：{emo.confidence}｜热度 {_sf(emo.heat, 1)} / 赚钱效应 {_sf(emo.profit, 1)} / 结构 {_sf(emo.structure, 1)}）"
        )
        md_lines.append(
            f"- 短线生态（{emo_day}）：涨停 **{up_cnt}** 家、跌停 **{down_cnt}** 家、炸板 **{broken_cnt}** 家、最高连板 **{max_board}** 板"
        )
    else:
        md_lines.append("## 一、市场情绪定位")
        md_lines.append("- 暂无情绪快照数据，请先同步涨跌停池并计算市场情绪。")

    md_lines.append("")
    md_lines.append(f"## 二、核心指数与量能（交易日：{idx_day or '暂缺'}｜来源：Tushare index_daily）")
    if idx_rows:
        for r in idx_rows:
            amt_txt = f"，成交额 {r['amount_yi']} 亿元" if r["amount_yi"] is not None else ""
            pct_txt = f"{r['pct_chg']:+.2f}%" if r["pct_chg"] is not None else "—"
            md_lines.append(f"- **{r['name']}**（{r['ts_code']}）：{r['close']}（{pct_txt}{amt_txt}）")
    else:
        md_lines.append("- 暂无指数日线记录。")

    md_lines.append("")
    md_lines.append(f"## 三、热点题材与龙虎榜（交易日：{emo_day or '暂缺'}｜来源：开盘啦 / Tushare top_list）")
    if top_themes:
        theme_str = "、".join(f"{t['theme']}({t['count']}家)" for t in top_themes)
        md_lines.append(f"- 涨停集中题材：{theme_str}")
    else:
        md_lines.append("- 热门题材数据暂缺。")
    if lhb_top:
        lhb_str = "、".join(
            f"{x['name']}({x['ts_code']}, 净买{x['net_amount_wan']}万)" for x in lhb_top
        )
        md_lines.append(f"- 龙虎榜净买入前列：{lhb_str}")

    md_lines.append("")
    md_lines.append("## 四、资金风向（分口径交易日独立标注）")
    if hsgt:
        md_lines.append(
            f"- 沪深港通（{hsgt.trade_date}｜Tushare moneyflow_hsgt）：北向成交合计 {_sf(hsgt.north_money)} 百万元，南向 {_sf(hsgt.south_money)} 百万元"
        )
    else:
        md_lines.append("- 沪深港通资金流向数据暂缺。")
    if etf_day and etf_net_yi is not None:
        md_lines.append(
            f"- 宽基/行业 ETF 份额估算净申赎（{etf_day}｜匿名代理口径）：**{etf_net_yi:+.2f} 亿元**"
        )
    else:
        md_lines.append("- ETF 每日份额净申赎估算暂缺。")

    md_lines.append("")
    md_lines.append("## 五、隔夜/实时财经快讯（来源：新浪 / 华尔街见闻）")
    if news_items:
        for n in news_items[:6]:
            t_str = n.get("time") or ""
            txt = (n.get("title") or n.get("content") or "").strip().replace("\n", " ")[:120]
            if txt:
                md_lines.append(f"- [{t_str}] {txt}")
    else:
        md_lines.append("- 实时快讯暂未拉取到内容（可检查网络或数据源状态）。")

    markdown = "\n".join(md_lines)
    ai_brief = None
    ai_note = None
    if with_ai:
        ai_brief, ai_note = await _synthesize_morning_brief_with_llm(db, provider, markdown)
        if ai_brief:
            markdown = f"## 核心策略导语（AI 摘要）\n{ai_brief}\n\n{markdown}"

    return {
        "target_date": target_day.isoformat(),
        "data_dates": {
            "index": idx_day.isoformat() if idx_day else None,
            "emotion": emo.trade_date.isoformat() if emo else None,
            "hsgt": hsgt.trade_date.isoformat() if hsgt else None,
            "etf_share": etf_day.isoformat() if etf_day else None,
        },
        "emotion": {
            "trade_date": emo.trade_date.isoformat(),
            "score": _sf(emo.emotion_score, 1),
            "heat": _sf(emo.heat, 1),
            "profit": _sf(emo.profit, 1),
            "structure": _sf(emo.structure, 1),
            "phase": emo.phase,
            "confidence": emo.confidence,
            "up_count": up_cnt,
            "down_count": down_cnt,
            "broken_count": broken_cnt,
            "max_board": max_board,
        } if emo else None,
        "indices": idx_rows,
        "top_themes": top_themes,
        "lhb_top": lhb_top,
        "funds": {
            "hsgt_date": hsgt.trade_date.isoformat() if hsgt else None,
            "north_money_m": _sf(hsgt.north_money) if hsgt else None,
            "south_money_m": _sf(hsgt.south_money) if hsgt else None,
            "etf_date": etf_day.isoformat() if etf_day else None,
            "etf_est_net_yi": etf_net_yi,
        },
        "news": news_items,
        "environment_score": env_scorecard,
        "ai_brief": ai_brief,
        "ai_note": ai_note,
        "markdown": markdown,
    }
