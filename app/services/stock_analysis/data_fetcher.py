"""从本地 PostgreSQL 数据库抓取股票数据，供 Agent 节点使用"""
import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select, desc, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def _fmt(v) -> str:
    if v is None:
        return "N/A"
    if isinstance(v, Decimal):
        return f"{float(v):.4g}"
    return str(v)


async def fetch_price_data(db: AsyncSession, ts_code: str, days: int = 60) -> str:
    """返回近 N 个交易日的 OHLCV + 技术指标文本，供 LLM 阅读"""
    from app.models.market import StockDaily, StockIndicator

    since = date.today() - timedelta(days=days + 30)

    # 日线行情
    rows = (
        await db.execute(
            select(StockDaily)
            .where(StockDaily.ts_code == ts_code, StockDaily.trade_date >= since)
            .order_by(desc(StockDaily.trade_date))
            .limit(days)
        )
    ).scalars().all()

    if not rows:
        return f"【价格数据】{ts_code} 暂无数据，请检查数据同步状态。"

    # 技术指标
    indic_map: dict[date, object] = {}
    indic_rows = (
        await db.execute(
            select(StockIndicator)
            .where(StockIndicator.ts_code == ts_code, StockIndicator.trade_date >= since)
            .order_by(desc(StockIndicator.trade_date))
            .limit(days)
        )
    ).scalars().all()
    for r in indic_rows:
        indic_map[r.trade_date] = r

    lines = [f"【近期价格与技术指标 — {ts_code}】（最新 {len(rows)} 个交易日）"]
    lines.append("日期       | 开     | 高     | 低     | 收     | 涨跌% | 量(万手)| MA5   | MA20  | MACD柱| RSI14 | KDJ_K")
    lines.append("-" * 110)
    for r in rows:
        ind = indic_map.get(r.trade_date)
        lines.append(
            f"{r.trade_date} | {_fmt(r.open):6} | {_fmt(r.high):6} | {_fmt(r.low):6} | "
            f"{_fmt(r.close):6} | {_fmt(r.pct_chg):5}% | "
            f"{float(r.vol)/10000:.1f}万 | "
            f"{_fmt(ind.ma5 if ind else None):6} | {_fmt(ind.ma20 if ind else None):6} | "
            f"{_fmt(ind.macd_bar if ind else None):6} | {_fmt(ind.rsi14 if ind else None):5} | "
            f"{_fmt(ind.kdj_k if ind else None):5}"
        )

    latest = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    lines.append("")
    lines.append(f"最新收盘: {_fmt(latest.close)}  涨跌幅: {_fmt(latest.pct_chg)}%")
    if indic_map.get(latest.trade_date):
        ind = indic_map[latest.trade_date]
        lines.append(f"MA5={_fmt(ind.ma5)} MA20={_fmt(ind.ma20)} MA60={_fmt(ind.ma60)}")
        lines.append(f"MACD_DIF={_fmt(ind.macd_dif)} MACD_DEA={_fmt(ind.macd_dea)} MACD柱={_fmt(ind.macd_bar)}")
        lines.append(f"RSI6={_fmt(ind.rsi6)} RSI14={_fmt(ind.rsi14)}")
        lines.append(f"KDJ K={_fmt(ind.kdj_k)} D={_fmt(ind.kdj_d)} J={_fmt(ind.kdj_j)}")
        lines.append(f"BOLL上={_fmt(ind.boll_upper)} 中={_fmt(ind.boll_mid)} 下={_fmt(ind.boll_lower)}")

    return "\n".join(lines)


async def fetch_fundamentals_data(db: AsyncSession, ts_code: str) -> str:
    """返回基本面数据文本：PE/PB/市值 + 最近 4 期利润表 + 资产负债表"""
    from app.models.market import StockDailyBasic, IncomeStatement, BalanceSheet

    lines = [f"【基本面数据 — {ts_code}】"]

    # 估值指标
    basic = (
        await db.execute(
            select(StockDailyBasic)
            .where(StockDailyBasic.ts_code == ts_code)
            .order_by(desc(StockDailyBasic.trade_date))
            .limit(1)
        )
    ).scalar_one_or_none()

    if basic:
        mv_yi = float(basic.total_mv) / 10000 if basic.total_mv else 0
        lines.append(f"估值指标（{basic.trade_date}）：")
        lines.append(f"  总市值 {mv_yi:.2f} 亿元  |  PE={_fmt(basic.pe)}  PE_TTM={_fmt(basic.pe_ttm)}  PB={_fmt(basic.pb)}  PS={_fmt(basic.ps)}")
        lines.append(f"  换手率={_fmt(basic.turnover_rate)}%  量比={_fmt(basic.volume_ratio)}  股息率={_fmt(basic.dv_ratio)}%")
    else:
        lines.append("估值指标：暂无数据")

    # 利润表（最近 4 期）
    income_rows = (
        await db.execute(
            select(IncomeStatement)
            .where(IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1")
            .order_by(desc(IncomeStatement.end_date))
            .limit(4)
        )
    ).scalars().all()

    if income_rows:
        lines.append("\n利润表（最近 4 期，单位：亿元）：")
        lines.append("报告期     | 营业总收入 | 营业收入 | 营业利润 | 净利润   | 归母净利润 | 基本EPS")
        lines.append("-" * 90)
        for r in income_rows:
            def yi(v):
                return f"{float(v)/1e8:.2f}" if v else "N/A"
            lines.append(
                f"{r.end_date} | {yi(r.total_revenue):10} | {yi(r.revenue):8} | "
                f"{yi(r.operate_profit):8} | {yi(r.n_income):8} | "
                f"{yi(r.n_income_attr_p):10} | {_fmt(r.basic_eps)}"
            )
    else:
        lines.append("\n利润表：暂无数据")

    # 资产负债表（最近 1 期）
    bs = (
        await db.execute(
            select(BalanceSheet)
            .where(BalanceSheet.ts_code == ts_code, BalanceSheet.report_type == "1")
            .order_by(desc(BalanceSheet.end_date))
            .limit(1)
        )
    ).scalar_one_or_none()

    if bs:
        def yi(v):
            return f"{float(v)/1e8:.2f}亿" if v else "N/A"
        lines.append(f"\n资产负债表（{bs.end_date}）：")
        lines.append(f"  总资产={yi(bs.total_assets)}  总负债={yi(bs.total_liab)}  归母权益={yi(bs.total_hldr_eqy_exc_min_int)}")
        lines.append(f"  货币资金={yi(bs.money_cap)}  流动资产={yi(bs.total_cur_assets)}  流动负债={yi(bs.total_cur_liab)}")
        if bs.total_assets and bs.total_liab:
            debt_ratio = float(bs.total_liab) / float(bs.total_assets) * 100
            lines.append(f"  资产负债率={debt_ratio:.1f}%")
    else:
        lines.append("\n资产负债表：暂无数据")

    return "\n".join(lines)


async def fetch_news_data(db: AsyncSession, ts_code: str) -> str:
    """返回消息面数据：从 douyin_video 抓相关内容（如无，则返回市场背景提示）"""
    from sqlalchemy import or_, func
    from app.models.news import DouyinVideo

    symbol = ts_code.split(".")[0]
    # 搜索近 30 天涉及该股票的抖音分析视频
    rows = (
        await db.execute(
            select(DouyinVideo)
            .where(
                DouyinVideo.status == "done",
                DouyinVideo.created_at >= text("NOW() - INTERVAL '30 days'"),
                or_(
                    DouyinVideo.title.ilike(f"%{symbol}%"),
                    DouyinVideo.desc.ilike(f"%{symbol}%"),
                ),
            )
            .order_by(desc(DouyinVideo.created_at))
            .limit(5)
        )
    ).scalars().all()

    lines = [f"【消息面数据 — {ts_code}】"]
    if rows:
        lines.append(f"检索到 {len(rows)} 条相关市场内容：")
        for r in rows:
            sentiment = ""
            if r.analysis:
                s = r.analysis.get("sentiment", "")
                score = r.analysis.get("sentiment_score", 0)
                sentiment = f"[{s}/{score:+.1f}]"
            lines.append(f"- {r.publish_time or r.created_at} | {r.author} | {sentiment} {(r.title or '')[:60]}")
            if r.analysis and r.analysis.get("summary"):
                lines.append(f"  摘要: {r.analysis['summary']}")
            if r.analysis and r.analysis.get("investment_signal"):
                lines.append(f"  信号: {r.analysis['investment_signal']}")
    else:
        lines.append("暂无该股票专项舆情数据，请结合宏观市场背景进行分析。")
        lines.append("建议分析维度：行业政策、公司公告、市场情绪、资金流向。")

    return "\n".join(lines)
