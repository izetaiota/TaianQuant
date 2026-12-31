"""证据层 — 把一只股票的可用资料整理成带编号的证据目录

设计原则：
1. 数值一律由程序计算并注明来源与日期，模型只负责解读，不负责算数。
2. 每份证据有唯一编号（如 m-price、f-fina、e-report-1）。模型的每条论断都要引用编号，
   程序据此校验「引用是否真实存在」（见 validation.py）。
3. 取不到的数据记入 missing，作为证据缺口交给模型，而不是让模型凭印象补全。
"""
from __future__ import annotations

import logging
import math
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable

from sqlalchemy import desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.stock_analysis.config import get_depth_budget

logger = logging.getLogger(__name__)

EVIDENCE_PROTOCOL_VERSION = "evidence-v1"

# 可直接支撑 fact 的证据类别：由程序计算或来自官方披露
FACT_KINDS = frozenset({"metric", "financial", "valuation", "limit", "theme", "flow", "lhb", "holder", "event", "market"})
# 第三方内容，只能支撑 opinion
OPINION_KINDS = frozenset({"report", "post"})

# 可用于价格方案的价格锚点（只能引用这里出现的编号）
PLAN_ANCHORS = (
    "last_close", "ma20", "ma60", "range_high_60", "range_low_60",
    "struct_r_upper", "struct_r_lower", "struct_s_upper", "struct_s_lower",
    "thrust_low", "last_rebound_high", "next_resistance_lower",
)
MIN_PEERS = 3          # 同业对比至少需要的样本数（不含本股）

_MAX_CONTENT_CHARS = 6000

# 证据的呈现顺序：行情 → 因果结构 → 资金与资金行为 → 基本面 → 事件 → 观点 → 大盘
_ORDER = (
    "m-price", "m-struct", "m-limit", "m-themes", "m-flow", "m-market",
    "f-valuation", "f-fina", "f-cashflow", "f-statement",
    "m-report-summary", "e-report", "e-lhb",
    "e-notice", "e-dzjy", "e-dividend", "e-holder", "e-unlock", "e-forecast", "e-douyin", "e-x",
)


def _order_key(item: "Evidence") -> tuple[int, str]:
    for idx, prefix in enumerate(_ORDER):
        if item.id == prefix or item.id.startswith(prefix + "-"):
            return idx, item.id
    return len(_ORDER), item.id


# ──────────────────────────────────────────────
# 基础工具
# ──────────────────────────────────────────────

def limit_percent(ts_code: str) -> float:
    """各板块涨跌幅限制（%）。主板 ST 自 2026 年起同为 10%，不再有 5% 档（已用涨跌停价数据核对）。"""
    if ts_code[:3] in ("300", "301", "688", "689"):
        return 20.0
    if ts_code[:1] in ("8", "4") or ts_code.startswith("92"):
        return 30.0
    return 10.0


def limit_prices(pre_close: float, ts_code: str) -> tuple[float, float]:
    """按交易所规则推算涨停价 / 跌停价：昨收 × (1 ± 幅度) 后四舍五入到分。

    只是官方涨跌停价（stock_price_limit）缺失时的兜底；四舍五入不能用银行家舍入。
    """
    pct = limit_percent(ts_code)
    up = math.floor(pre_close * (1 + pct / 100) * 100 + 0.5) / 100
    down = math.floor(pre_close * (1 - pct / 100) * 100 + 0.5) / 100
    return up, down


def _num(value, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(f) else f


def _f(value, nd: int = 2, suffix: str = "") -> str:
    v = _num(value)
    return "—" if v is None else f"{v:,.{nd}f}{suffix}"


def _pct(value, nd: int = 2) -> str:
    v = _num(value)
    return "—" if v is None else f"{v:+.{nd}f}%"


def _yi(value) -> str:
    """元 → 亿元"""
    v = _num(value)
    return "—" if v is None else f"{v / 1e8:,.2f} 亿"


def _pct_rank(current: float | None, history: list[float]) -> str:
    """当前值在历史序列中的分位（0~100），分母只算有效值。"""
    v = _num(current)
    if v is None or not history:
        return "—"
    return f"{sum(1 for h in history if h <= v) / len(history) * 100:.0f}%"


@dataclass
class Evidence:
    id: str
    kind: str
    title: str
    source: str
    published_at: str
    content: str

    def to_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "title": self.title,
            "source": self.source, "published_at": self.published_at, "content": self.content,
        }


@dataclass
class EvidencePack:
    items: list[Evidence] = field(default_factory=list)
    anchors: dict[str, float] = field(default_factory=dict)
    latest_trade_date: date | None = None
    missing: list[str] = field(default_factory=list)
    # 行情落后最近交易日的天数：过期行情上的任何结论都要打折扣
    price_lag_days: int = 0
    depth: str = "standard"
    budget: dict[str, int] = field(default_factory=lambda: get_depth_budget("standard"))

    @property
    def by_id(self) -> dict[str, Evidence]:
        return {item.id: item for item in self.items}

    def anchor_lines(self) -> str:
        return "、".join(f"{name}={price:.2f}" for name, price in self.anchors.items())

    def to_prompt(self) -> str:
        """拼成给模型看的证据材料。"""
        blocks = [
            f"【证据 {item.id}】{item.title}（来源：{item.source}；日期：{item.published_at}）\n{item.content}"
            for item in self.items
        ]
        if self.missing:
            blocks.append("【未获取到的数据】" + "、".join(self.missing) + "。这些方面属于证据缺口，不得凭印象补充。")
        return "\n\n".join(blocks)

    def to_dicts(self) -> list[dict]:
        return [item.to_dict() for item in self.items]


# ──────────────────────────────────────────────
# 各类证据
# ──────────────────────────────────────────────

async def _price_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """行情、量价与技术指标；同时产出价格锚点。"""
    from app.models.market import StockDaily, StockIndicator, StockPriceLimit, TradeCalendar

    bars_limit = max(65, int(pack.budget.get("daily_bars", 80)))
    table_rows = max(10, int(pack.budget.get("table_rows", 40)))
    rows = list(reversed((await db.execute(
        select(StockDaily).where(StockDaily.ts_code == ts_code).order_by(desc(StockDaily.trade_date)).limit(bars_limit)
    )).scalars().all()))
    if not rows:
        return None
    inds = {
        ind.trade_date: ind for ind in (await db.execute(
            select(StockIndicator).where(StockIndicator.ts_code == ts_code)
            .order_by(desc(StockIndicator.trade_date)).limit(bars_limit)
        )).scalars().all()
    }

    latest = rows[-1]
    closes = [c for c in (_num(r.close) for r in rows) if c is not None]
    highs = [h for h in (_num(r.high) for r in rows[-60:]) if h is not None]
    lows = [l for l in (_num(r.low) for r in rows[-60:]) if l is not None]
    vols = [v for v in (_num(r.vol) for r in rows[-20:]) if v is not None]
    close = _num(latest.close)
    if close is None or not highs or not lows:
        return None

    ind = inds.get(latest.trade_date)
    ma20, ma60 = (_num(ind.ma20), _num(ind.ma60)) if ind else (None, None)
    high60, low60 = max(highs), min(lows)

    pack.latest_trade_date = latest.trade_date
    pack.anchors = {"last_close": close}
    if ma20:
        pack.anchors["ma20"] = ma20
    if ma60:
        pack.anchors["ma60"] = ma60
    pack.anchors["range_high_60"] = high60
    pack.anchors["range_low_60"] = low60

    def ret(n: int) -> float | None:
        if len(closes) <= n:
            return None
        base = closes[-1 - n]
        return (close / base - 1) * 100 if base else None

    def cell(value, width: int = 6) -> str:
        v = _num(value)
        return "—" if v is None else f"{v:>{width}.2f}"

    def vol_cell(value) -> str:
        v = _num(value)
        return "—" if v is None else f"{v / 10000:>8.1f}"

    lines: list[str] = [f"（共 {len(rows)} 个交易日，下表为最近 {min(len(rows), table_rows)} 日，升序；价格为不复权，单位：元，成交量单位：万手）"]
    lines.append("日期 | 开盘 | 最高 | 最低 | 收盘 | 涨跌% | 量(万手) | MA5 | MA20 | MA60 | MACD柱 | RSI14")
    for r in rows[-table_rows:]:
        i = inds.get(r.trade_date)
        lines.append(
            f"{r.trade_date} | {cell(r.open)} | {cell(r.high)} | {cell(r.low)} | {cell(r.close)} | {cell(r.pct_chg)} | "
            f"{vol_cell(r.vol)} | {cell(i.ma5 if i else None)} | {cell(i.ma20 if i else None)} | "
            f"{cell(i.ma60 if i else None)} | {cell(i.macd_bar if i else None)} | {cell(i.rsi14 if i else None, 5)}"
        )

    facts = [f"最新交易日 {latest.trade_date}：收盘 {close:.2f}，当日 {_pct(latest.pct_chg)}"]
    facts.append(f"近 5 日 {_pct(ret(5))}、近 20 日 {_pct(ret(20))}、近 60 日 {_pct(ret(60))}")
    if ma20:
        facts.append(f"收盘价相对 MA20（{ma20:.2f}）{(close / ma20 - 1) * 100:+.2f}%")
    if ma60:
        facts.append(f"收盘价相对 MA60（{ma60:.2f}）{(close / ma60 - 1) * 100:+.2f}%")
    if ma20 and ma60:
        facts.append("均线结构：" + ("收盘价在 MA20 与 MA60 之上" if close > ma20 > ma60 else
                                    "收盘价在 MA20 与 MA60 之下" if close < ma20 < ma60 else "均线交错，无明确多头或空头排列"))
    facts.append(f"近 60 日区间 {low60:.2f} ~ {high60:.2f}，收盘价位于区间的 {(close - low60) / (high60 - low60) * 100:.0f}% 位置" if high60 > low60 else "近 60 日价格区间过窄")
    prior = closes[:-61] if len(closes) > 61 else []
    if prior:
        facts.append("收盘价创近 60 日新高" if close > max(closes[-61:-1]) else "收盘价创近 60 日新低" if close < min(closes[-61:-1]) else "收盘价处于近 60 日区间内部")
    if len(vols) >= 10:
        ratio = sum(vols[-5:]) / 5 / (sum(vols[-20:]) / 20) if sum(vols[-20:]) else None
        facts.append(f"5 日均量 / 20 日均量 = {_f(ratio)}")
    atr = _num(ind.atr14) if ind else None
    if atr:
        facts.append(f"ATR14 = {atr:.2f}（约相当于收盘价的 {atr / close * 100:.2f}%）")

    lim = (await db.execute(
        select(StockPriceLimit).where(StockPriceLimit.ts_code == ts_code, StockPriceLimit.trade_date == latest.trade_date)
    )).scalar_one_or_none()
    if lim and _num(lim.up_limit):
        up, down, lim_note = _num(lim.up_limit), _num(lim.down_limit), "官方涨跌停价"
    else:
        up, down = limit_prices(_num(latest.pre_close, close), ts_code)
        lim_note = f"按 {limit_percent(ts_code):.0f}% 幅度推算"
    facts.append(f"涨停价 {up:.2f}（距收盘 {abs(up / close - 1) * 100:.2f}%）、跌停价 {down:.2f}（距收盘 {abs(down / close - 1) * 100:.2f}%），{lim_note}")

    # 行情时效：落后最近一个交易日太多时，模型不应把它当成当前价格
    latest_open = (await db.execute(
        select(TradeCalendar.cal_date).where(TradeCalendar.is_open == 1, TradeCalendar.cal_date <= date.today())
        .order_by(desc(TradeCalendar.cal_date)).limit(1)
    )).scalar_one_or_none()
    if latest_open and latest_open > latest.trade_date:
        behind = (await db.execute(
            select(TradeCalendar.cal_date).where(
                TradeCalendar.is_open == 1, TradeCalendar.cal_date > latest.trade_date,
                TradeCalendar.cal_date <= latest_open,
            )
        )).scalars().all()
        pack.price_lag_days = len(behind)
        facts.append(f"注意：行情截至 {latest.trade_date}，落后最近交易日 {latest_open} 共 {len(behind)} 个交易日")

    if ind:
        extra_bits = []
        if getattr(ind, "cci14", None) is not None:
            extra_bits.append(f"CCI14={_f(ind.cci14)}")
        if getattr(ind, "wr14", None) is not None:
            extra_bits.append(f"WR14={_f(ind.wr14)}")
        if getattr(ind, "dmi_pdi", None) is not None and getattr(ind, "adx14", None) is not None:
            extra_bits.append(f"DMI +DI={_f(ind.dmi_pdi, 1)}/-DI={_f(ind.dmi_mdi, 1)}/ADX={_f(ind.adx14, 1)}")
        if getattr(ind, "bias12", None) is not None:
            extra_bits.append(f"BIAS12={_f(ind.bias12)}%")
        if getattr(ind, "psy12", None) is not None:
            extra_bits.append(f"PSY12={_f(ind.psy12, 1)}%")
        if getattr(ind, "supertrend", None) is not None:
            st_dir = "看多" if (_num(ind.supertrend_dir, 0.0) or 0.0) >= 0 else "偏空"
            extra_bits.append(f"SuperTrend={_f(ind.supertrend)}({st_dir})")
        facts.append(
            f"最新指标：MA5={_f(ind.ma5)} MA20={_f(ind.ma20)} MA60={_f(ind.ma60)}；"
            f"MACD DIF={_f(ind.macd_dif, 3)} DEA={_f(ind.macd_dea, 3)} 柱={_f(ind.macd_bar, 3)}；"
            f"RSI6={_f(ind.rsi6)} RSI14={_f(ind.rsi14)}；KDJ K={_f(ind.kdj_k)} D={_f(ind.kdj_d)} J={_f(ind.kdj_j)}；"
            f"BOLL 上={_f(ind.boll_upper)} 中={_f(ind.boll_mid)} 下={_f(ind.boll_lower)}"
            + ("；" + "；".join(extra_bits) if extra_bits else "")
        )
    facts.append("口径说明：以上数值均由程序根据日线计算，请直接引用，不要自行重算或换算。")

    content = "\n".join(lines) + "\n\n程序计算的事实：\n" + "\n".join(f"- {f}" for f in facts)
    return Evidence("m-price", "metric", "近期价格与技术指标", "Tushare 日线 / 本地技术指标", str(latest.trade_date), content)


async def _structure_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """因果价格结构、支撑阻力窄带、未补缺口与 Space/Risk（零未来函数）。"""
    from app.services.structure_engine import (
        analyze_stock_structure,
        format_structure_summary,
        load_qfq_daily_frame,
    )

    df = await load_qfq_daily_frame(db, ts_code, limit=max(160, int(pack.budget.get("daily_bars", 80))))
    if df.empty or len(df) < 15:
        return None
    snap = analyze_stock_structure(df)
    if not snap.get("available"):
        return None

    rz = snap.get("resistance_zone") or {}
    sz = snap.get("support_zone") or {}
    anchor_candidates = {
        "struct_r_upper": rz.get("upper"),
        "struct_r_lower": rz.get("lower"),
        "struct_s_upper": sz.get("upper"),
        "struct_s_lower": sz.get("lower"),
        "thrust_low": snap.get("thrust_low"),
        "last_rebound_high": snap.get("last_rebound_high"),
        "next_resistance_lower": snap.get("next_resistance_lower"),
    }
    for key, val in anchor_candidates.items():
        if val is not None and val > 0:
            pack.anchors[key] = float(val)

    summary = format_structure_summary(snap, ts_code)
    if not summary:
        return None
    summary += "\n口径说明：以上支撑阻力窄带、推动低点与 Space/Risk 均为严格因果算法（仅使用已确认转折点），请作为 m-struct 锚点事实直接引用。"
    return Evidence("m-struct", "metric", "因果价格结构与窄带", "结构引擎(QFQ)/日周双层", str(snap["trade_date"]), summary)


async def _limit_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """近 90 天涨跌停与上榜记录"""
    from app.models.short_term import StockKplLimit, StockLimitPool

    since = date.today() - timedelta(days=90)
    pool = (await db.execute(
        select(StockLimitPool).where(StockLimitPool.ts_code == ts_code, StockLimitPool.trade_date >= since)
        .order_by(desc(StockLimitPool.trade_date)).limit(15)
    )).scalars().all()
    kpl = {
        k.trade_date: k for k in (await db.execute(
            select(StockKplLimit).where(StockKplLimit.ts_code == ts_code, StockKplLimit.trade_date >= since)
        )).scalars().all()
    }
    name = {"U": "涨停", "Z": "炸板", "D": "跌停"}
    ths_reasons: dict[str, dict] = {}
    need_ths_fallback = any(
        p.limit_type == "U" and (not kpl.get(p.trade_date) or (not kpl[p.trade_date].lu_desc and not kpl[p.trade_date].theme))
        for p in pool
    )
    if need_ths_fallback:
        try:
            from app.services.datasource.free_ashare_feeds import get_ths_limit_reason_map

            ths_reasons = await get_ths_limit_reason_map()
        except Exception as exc:
            logger.debug("[evidence] 同花顺涨停原因兜底跳过 %s: %s", ts_code, exc)

    lines = []
    for p in pool:
        k = kpl.get(p.trade_date)
        extra = []
        if k and k.lu_desc:
            extra.append(f"原因「{k.lu_desc}」")
        if k and k.theme:
            extra.append(f"题材「{k.theme}」")
        if not extra and p.limit_type == "U" and ts_code in ths_reasons:
            tr = ths_reasons[ts_code]
            if tr.get("reason_type"):
                extra.append(f"同花顺涨停原因「{tr['reason_type']}」")
            if tr.get("limit_up_type"):
                extra.append(f"板型「{tr['limit_up_type']}」")
        lines.append(
            f"- {p.trade_date} {name.get(p.limit_type, p.limit_type)}"
            f"（连板数 {p.limit_times if p.limit_times is not None else '—'}，首封 {p.first_time or '—'}，"
            f"开板 {p.open_times or 0} 次，成交额 {_yi(p.amount)}）"
            + ("，" + "，".join(extra) if extra else "")
        )
    content = "\n".join(lines) if lines else "近 90 个自然日没有涨停、炸板或跌停记录。"
    if pool:
        count_u = sum(1 for p in pool if p.limit_type == "U")
        content += f"\n统计：近 90 天涨停 {count_u} 次、炸板 {sum(1 for p in pool if p.limit_type == 'Z')} 次、跌停 {sum(1 for p in pool if p.limit_type == 'D')} 次。"
    return Evidence("m-limit", "limit", "涨跌停记录", "Tushare limit_list_d / kpl_list", str(date.today()), content)


async def _theme_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    from app.models.short_term import ThemeKplCons

    latest = (await db.execute(
        select(ThemeKplCons.trade_date).where(ThemeKplCons.con_code == ts_code)
        .order_by(desc(ThemeKplCons.trade_date)).limit(1)
    )).scalar_one_or_none()
    if not latest:
        # 题材库同步过、只是没有收录这只股票：这本身是一条事实，不算数据缺口
        newest = (await db.execute(select(func.max(ThemeKplCons.trade_date)))).scalar()
        if not newest:
            return None
        return Evidence(
            "m-themes", "theme", "题材归属", "Tushare kpl_concept_cons", str(newest),
            f"{newest} 的开盘啦题材库中没有收录该股。",
        )
    rows = (await db.execute(
        select(ThemeKplCons).where(ThemeKplCons.con_code == ts_code, ThemeKplCons.trade_date == latest)
        .order_by(desc(ThemeKplCons.hot_num)).limit(10)
    )).scalars().all()
    lines = [
        f"- {r.name}（题材热度 {_f(r.hot_num, 0)}）" + (f"：{(r.desc or '')[:70]}" if r.desc else "")
        for r in rows
    ]
    content = "\n".join(lines)
    content += "\n口径说明：题材归属与入选原因来自开盘啦题材库，只说明业务关联，不能证明该股当日上涨由该题材驱动。"
    return Evidence("m-themes", "theme", "题材归属", "Tushare kpl_concept_cons", str(latest), content)


async def _valuation_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    from app.models.market import StockBasic, StockDailyBasic

    basic = (await db.execute(
        select(StockDailyBasic).where(StockDailyBasic.ts_code == ts_code).order_by(desc(StockDailyBasic.trade_date)).limit(1)
    )).scalar_one_or_none()
    if not basic:
        return None

    hist = (await db.execute(
        select(StockDailyBasic.pe_ttm, StockDailyBasic.pb).where(
            StockDailyBasic.ts_code == ts_code, StockDailyBasic.pe_ttm > 0, StockDailyBasic.pb > 0,
        ).order_by(desc(StockDailyBasic.trade_date)).limit(750)
    )).all()
    pe_hist = [float(h[0]) for h in hist if h[0] is not None]
    pb_hist = [float(h[1]) for h in hist if h[1] is not None]

    facts = [
        f"交易日 {basic.trade_date}：总市值 {_num(basic.total_mv, 0) / 10000:,.2f} 亿元，流通市值 {_num(basic.circ_mv, 0) / 10000:,.2f} 亿元",
        f"PE(静态)={_f(basic.pe)}，PE(TTM)={_f(basic.pe_ttm)}，PB={_f(basic.pb)}，PS(TTM)={_f(basic.ps_ttm)}，股息率={_f(basic.dv_ratio, 2, '%')}",
        f"换手率={_f(basic.turnover_rate, 2, '%')}，量比={_f(basic.volume_ratio)}",
    ]
    if pe_hist and pb_hist:
        facts.append(
            f"历史分位（近 {len(pe_hist)} 个交易日、PE 为正的样本）：PE(TTM) 处于 {_pct_rank(basic.pe_ttm, pe_hist)}，"
            f"PB 处于 {_pct_rank(basic.pb, pb_hist)}"
        )
        if min(len(pe_hist), len(pb_hist)) < 250:
            facts.append("注意：本地估值历史不足一年，分位数只反映这段区间内的相对位置，不能当作长期估值分位")
    elif _num(basic.pe_ttm) is not None and basic.pe_ttm < 0:   # type: ignore[operator]
        facts.append("PE(TTM) 为负，说明近四季净利润为负，分位与同业比较均不适用")

    info = (await db.execute(select(StockBasic.industry, StockBasic.name).where(StockBasic.ts_code == ts_code))).one_or_none()
    if info and info[0]:
        peers = (await db.execute(text(
            "select b.pe_ttm, b.pb from stock_daily_basic b join stock_basic s on s.ts_code = b.ts_code "
            "where s.industry = :industry and b.ts_code <> :code and b.trade_date = :day and b.pe_ttm > 0 and b.pb > 0"
        ), {"industry": info[0], "code": ts_code, "day": basic.trade_date})).all()
        if len(peers) >= MIN_PEERS:
            pes = sorted(float(p[0]) for p in peers)
            pbs = sorted(float(p[1]) for p in peers)
            facts.append(
                f"同业对比（行业「{info[0]}」，除本股外 {len(peers)} 只 PE 为正的样本）：PE(TTM) 中位数 {statistics.median(pes):.2f}，"
                f"PB 中位数 {statistics.median(pbs):.2f}"
            )
        else:
            # 样本太少时中位数没有意义，明确说缺数据，避免模型拿「和自己比」当结论
            pack.missing.append(f"行业「{info[0]}」同业估值数据（本地仅有 {len(peers)} 只同行业个股的估值，不足 {MIN_PEERS} 只）")
    else:
        pack.missing.append("所属行业与同业估值数据")

    content = "\n".join(f"- {f}" for f in facts)
    content += "\n口径说明：分位数与同业中位数由程序计算；PE 分位的样本只含 PE 为正的交易日。"
    return Evidence("f-valuation", "valuation", "估值与历史分位", "Tushare daily_basic", str(basic.trade_date), content)


async def _fina_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    from app.models.market import StockFinaIndicator

    rows = (await db.execute(
        select(StockFinaIndicator).where(StockFinaIndicator.ts_code == ts_code)
        .order_by(desc(StockFinaIndicator.end_date)).limit(8)
    )).scalars().all()
    if not rows:
        return None
    lines = [
        "报告期 | 公告日 | 营收同比% | 归母净利同比% | 扣非净利同比% | 单季营收同比% | 毛利率% | 净利率% | ROE(加权)% | 资产负债率% | 流动比率 | 速动比率 | 每股经营现金流",
        "-" * 150,
    ]
    for r in rows:
        lines.append(
            f"{r.end_date} | {r.ann_date or '—'} | {_f(r.or_yoy)} | {_f(r.netprofit_yoy)} | {_f(r.dt_netprofit_yoy)} | "
            f"{_f(r.q_sales_yoy)} | {_f(r.grossprofit_margin)} | {_f(r.netprofit_margin)} | {_f(r.roe_waa)} | "
            f"{_f(r.debt_to_assets)} | {_f(r.current_ratio)} | {_f(r.quick_ratio)} | {_f(r.ocfps)}"
        )
    content = "\n".join(lines)
    content += "\n口径说明：同比与比率由数据方按合并报表计算；除「单季营收同比」外均为年初至今累计口径，报告期不等于公告日。"
    return Evidence("f-fina", "financial", "财务指标（多期）", "Tushare fina_indicator", str(rows[0].end_date), content)


async def _cashflow_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    from app.models.market import CashFlowStatement, IncomeStatement

    rows = (await db.execute(
        select(CashFlowStatement).where(CashFlowStatement.ts_code == ts_code, CashFlowStatement.report_type == "1")
        .order_by(desc(CashFlowStatement.end_date)).limit(6)
    )).scalars().all()
    if not rows:
        return None
    periods = [r.end_date for r in rows]
    profits = {
        p.end_date: p for p in (await db.execute(
            select(IncomeStatement).where(
                IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1",
                IncomeStatement.end_date.in_(periods),
            )
        )).scalars().all()
    }
    lines = ["报告期 | 经营活动净额 | 投资活动净额 | 筹资活动净额 | 期末现金 | 销售商品收到现金 | 净利润含金量（经营净额 / 归母净利润）", "-" * 110]
    for r in rows:
        profit = _num(profits[r.end_date].n_income_attr_p) if r.end_date in profits else None
        ocf = _num(r.n_cashflow_act)
        quality = "—" if not ocf or not profit else f"{ocf / profit:.2f}"
        lines.append(
            f"{r.end_date} | {_yi(r.n_cashflow_act)} | {_yi(r.n_cashflow_inv_act)} | {_yi(r.n_cash_flows_fnc_act)} | "
            f"{_yi(r.c_cash_equ_end_period)} | {_yi(r.c_fr_sale_sg)} | {quality}"
        )
    positive = sum(1 for r in rows if (_num(r.n_cashflow_act) or 0) > 0)
    content = "\n".join(lines)
    content += f"\n统计：最近 {len(rows)} 个报告期中 {positive} 个报告期经营活动现金流净额为正。"
    content += "\n口径说明：均为年初至今累计口径；净利润含金量由程序计算，大于 1 通常表示利润有现金支撑。"
    return Evidence("f-cashflow", "financial", "现金流（多期）", "Tushare cashflow", str(rows[0].end_date), content)


async def _statement_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """利润表与资产负债表原值，同比由程序用去年同期同口径数据计算。"""
    from app.models.market import BalanceSheet, IncomeStatement

    incomes = (await db.execute(
        select(IncomeStatement).where(IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1")
        .order_by(desc(IncomeStatement.end_date)).limit(4)
    )).scalars().all()
    if not incomes:
        return None
    by_period = {
        p.end_date: p for p in (await db.execute(
            select(IncomeStatement).where(
                IncomeStatement.ts_code == ts_code, IncomeStatement.report_type == "1",
                IncomeStatement.end_date >= date(incomes[-1].end_date.year - 1, 1, 1),
            )
        )).scalars().all()
    }

    def yoy(cur, prev) -> str:
        c, p = _num(cur), _num(prev)
        return "—" if not c or not p else f"{(c / abs(p) - 1) * 100:+.1f}%"

    def yi(v) -> str:
        n = _num(v)
        return "N/A" if n is None else f"{n / 1e8:.2f}"

    def year_ago(day: date) -> date:
        try:
            return day.replace(year=day.year - 1)
        except ValueError:   # 2 月 29 日
            return day.replace(year=day.year - 1, day=28)

    lines = ["利润表（单位：亿元；同比 = 相对去年同报告期，由程序计算）", "-" * 120]
    for r in incomes:
        last = by_period.get(year_ago(r.end_date))
        lines.append(
            f"- {r.end_date}（公告 {r.ann_date or '—'}）：营业总收入 {yi(r.total_revenue)}（同比 {yoy(r.total_revenue, last.total_revenue if last else None)}），"
            f"归母净利润 {yi(r.n_income_attr_p)}（同比 {yoy(r.n_income_attr_p, last.n_income_attr_p if last else None)}），"
            f"营业利润 {yi(r.operate_profit)}，基本 EPS {_f(r.basic_eps)}"
        )

    bs = (await db.execute(
        select(BalanceSheet).where(BalanceSheet.ts_code == ts_code, BalanceSheet.report_type == "1")
        .order_by(desc(BalanceSheet.end_date)).limit(1)
    )).scalar_one_or_none()
    if bs:
        assets, liab = _num(bs.total_assets), _num(bs.total_liab)
        cur_assets, cur_liab = _num(bs.total_cur_assets), _num(bs.total_cur_liab)
        lines.append(f"资产负债表（{bs.end_date}）：总资产 {_yi(assets)}，总负债 {_yi(liab)}，归母权益 {_yi(bs.total_hldr_eqy_exc_min_int)}，货币资金 {_yi(bs.money_cap)}")
        if assets and liab:
            lines.append(f"- 资产负债率 {liab / assets * 100:.1f}%")
        if cur_assets and cur_liab:
            lines.append(f"- 流动比率 {cur_assets / cur_liab:.2f}")

    content = "\n".join(lines)
    content += "\n口径说明：各期为年初至今累计值，不同期之间不能直接相减比较；上期基数为负时同比仅作参考。"
    return Evidence("f-statement", "financial", "利润表与资产负债表", "Tushare income / balancesheet", str(incomes[0].end_date), content)


def _rating_bucket(rating: str | None) -> str:
    """把各家券商的评级说法归入三类；归不进去的记为未标注。"""
    if not rating:
        return "未标注"
    text = rating.upper()
    if any(k in text for k in ("买入", "买进", "增持", "强推", "推荐", "跑赢", "优于", "BUY", "OUTPERFORM", "OVERWEIGHT")):
        return "买入类"
    if any(k in text for k in ("中性", "观望", "持有", "同步", "区间操作", "NEUTRAL", "HOLD")):
        return "中性类"
    if any(k in text for k in ("卖出", "减持", "弱于", "跑输", "SELL", "UNDERPERFORM")):
        return "卖出类"
    return "未标注"


async def _report_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> list[Evidence]:
    """卖方研报：每份一条证据，便于精确引用。研报只代表第三方观点。"""
    from app.models.event import ResearchReport

    scoped = ResearchReport.ts_code == ts_code
    groups = (await db.execute(
        select(ResearchReport.rating, func.count()).where(scoped).group_by(ResearchReport.rating)
    )).all()
    if not groups:
        return []

    buckets = {"买入类": 0, "中性类": 0, "卖出类": 0, "未标注": 0}
    for rating, n in groups:
        buckets[_rating_bucket(rating)] += n
    total = sum(n for _, n in groups)
    raw = "、".join(f"{rating or '未标注'} {n} 份" for rating, n in sorted(groups, key=lambda g: -g[1]))

    summary = [
        f"近 180 天共 {total} 份研报；按说法归类：买入类 {buckets['买入类']} 份、中性类 {buckets['中性类']} 份、"
        f"卖出类 {buckets['卖出类']} 份、未标注 {buckets['未标注']} 份",
        f"原始评级分布：{raw}",
    ]
    low, high = (await db.execute(
        select(func.min(ResearchReport.min_price), func.max(ResearchReport.max_price)).where(scoped)
    )).one()
    if low and high:
        summary.append(f"研报给出的预测价格范围 {float(low):.2f} ~ {float(high):.2f}（各机构各报告期的汇总，属于第三方观点，不是估值结论）")

    rep_limit = max(2, int(pack.budget.get("max_reports", 6)))
    rows = (await db.execute(
        select(ResearchReport).where(scoped).order_by(desc(ResearchReport.report_date)).limit(rep_limit)
    )).scalars().all()
    items = [Evidence(
        "m-report-summary", "metric", "研报概况", "Tushare report_rc", str(rows[0].report_date or date.today()),
        "\n".join(summary),
    )]
    for idx, r in enumerate(rows, start=1):
        detail = f"标题：{r.report_title}\n机构：{r.org_name or '—'}　评级：{r.rating or '—'}　日期：{r.report_date or '—'}"
        if _num(r.min_price) or _num(r.max_price):
            detail += f"\n预测价格：{_f(r.min_price)} ~ {_f(r.max_price)}"
        items.append(Evidence(
            f"e-report-{idx}", "report", f"研报：{(r.report_title or '')[:30]}", f"{r.org_name or '未知机构'}",
            str(r.report_date or "—"), detail,
        ))
    return items


# 名录里混着的通用席位名，本身不是游资称号
_GENERIC_SEATS = frozenset({"机构专用", "深股通专用", "沪股通专用"})


def _match_trader(exalter: str | None, directory: list[tuple[str, str]]) -> str:
    """用游资名录识别营业部：两边都去掉公司后缀后做包含匹配。"""
    if not exalter:
        return ""
    def norm(s: str) -> str:
        for suffix in ("股份有限公司", "有限责任公司", "有限公司", "证券营业部", "公司"):
            s = s.replace(suffix, "")
        return s.replace(" ", "")
    seat = norm(exalter)
    hits: list[str] = []
    for name, org in directory:
        if name in _GENERIC_SEATS or not norm(org):
            continue
        if norm(org) in seat and name not in hits:
            hits.append(name)
    return f"（游资名录：{'、'.join(hits)}）" if hits else ""


async def _lhb_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> list[Evidence]:
    from app.models.short_term import StockTopInst, StockTopList, TraderDirectory

    since = date.today() - timedelta(days=90)
    tops = (await db.execute(
        select(StockTopList).where(StockTopList.ts_code == ts_code, StockTopList.trade_date >= since)
        .order_by(desc(StockTopList.trade_date)).limit(5)
    )).scalars().all()
    if not tops:
        return []
    directory = [
        (d.name, org) for d in (await db.execute(select(TraderDirectory))).scalars().all()
        for org in (d.orgs or [])
    ]
    items = []
    for idx, t in enumerate(tops, start=1):
        # 同一天可能有单日榜与多日累计榜两套明细，只取与这条上榜记录原因相同的那套
        seats = (await db.execute(
            select(StockTopInst).where(
                StockTopInst.ts_code == ts_code, StockTopInst.trade_date == t.trade_date,
                StockTopInst.reason == t.reason,
            )
        )).scalars().all()
        buys = sorted([s for s in seats if s.side == "0"], key=lambda s: _num(s.buy, 0.0) or 0.0, reverse=True)[:3]
        sells = sorted([s for s in seats if s.side == "1"], key=lambda s: _num(s.sell, 0.0) or 0.0, reverse=True)[:3]

        def line(s) -> str:
            return f"{s.exalter}{_match_trader(s.exalter, directory)}（买入 {_yi(s.buy)}，卖出 {_yi(s.sell)}）"

        lines = [
            f"{t.trade_date} 上榜原因：{t.reason}；当日 {_pct(t.pct_change)}",
            f"龙虎榜净买入 {_yi(t.net_amount)}（买入 {_yi(t.l_buy)}，卖出 {_yi(t.l_sell)}）",
            "买方前列（按买入额）：" + "；".join(line(s) for s in buys),
            "卖方前列（按卖出额）：" + "；".join(line(s) for s in sells),
        ]
        content = "\n".join(lines)
        content += (
            "\n口径说明：营业部身份来自游资名录的名称匹配，未匹配到的不代表不是游资；"
            "交易所只披露达到上榜条件的营业部，席位买卖不等于该营业部的全部交易；上榜资金不能直接推断次日走势。"
        )
        items.append(Evidence(f"e-lhb-{idx}", "lhb", f"龙虎榜 {t.trade_date}", "Tushare top_list / top_inst / hm_list", str(t.trade_date), content))
    return items


def _signed_yi(value: float) -> str:
    return f"{value / 10000:+,.2f} 亿"


async def _flow_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """个股资金流向。

    两个容易误读的地方由程序先行处理：
    1. 净流入额由数据方单独计算，无法由大单与超大单的买卖金额推出，两者分开表述。
    2. 封板当日成交几乎全部打在涨跌停价的挂单队列上，按成交方向判定会把整天算成单边成交，
       净流入额的绝对值接近甚至等于当日成交额（实测连板股多日如此）。这类数值不代表资金方向，
       统计时剔除并逐日列出。
    """
    from app.models.event import StockMoneyflow
    from app.models.market import StockDaily
    from app.models.short_term import StockLimitPool

    rows = list(reversed((await db.execute(
        select(StockMoneyflow).where(StockMoneyflow.ts_code == ts_code).order_by(desc(StockMoneyflow.trade_date)).limit(20)
    )).scalars().all()))   # 时间升序
    if not rows:
        return None
    days = [r.trade_date for r in rows]
    # StockDaily.amount 单位是千元，换成万元与资金流表对齐
    turnover = {
        d: (_num(a) or 0.0) / 10 for d, a in (await db.execute(
            select(StockDaily.trade_date, StockDaily.amount).where(
                StockDaily.ts_code == ts_code, StockDaily.trade_date.in_(days),
            )
        )).all()
    }
    limit_state = {p.trade_date: p.limit_type for p in (await db.execute(
        select(StockLimitPool).where(StockLimitPool.ts_code == ts_code, StockLimitPool.trade_date.in_(days))
    )).scalars().all()}
    limit_name = {"U": "涨停", "Z": "炸板", "D": "跌停"}

    def diff(r, size: str) -> float:
        return (_num(getattr(r, f"buy_{size}_amount"), 0.0) or 0.0) - (_num(getattr(r, f"sell_{size}_amount"), 0.0) or 0.0)

    def distorted(r) -> bool:
        net, total = abs(_num(r.net_mf_amount, 0.0) or 0.0), turnover.get(r.trade_date, 0.0)
        return total > 0 and net >= total * 0.9

    mf = [_num(r.net_mf_amount, 0.0) or 0.0 for r in rows]
    lg = [diff(r, "lg") for r in rows]
    elg = [diff(r, "elg") for r in rows]
    bad = [i for i, r in enumerate(rows) if distorted(r)]
    valid = [i for i in range(len(rows)) if i not in bad]

    def total(values, idxs) -> str:
        return _signed_yi(sum(values[i] for i in idxs))

    lines = [
        f"统计区间 {rows[0].trade_date} ~ {rows[-1].trade_date}，共 {len(rows)} 个交易日（下文折算为亿元）",
        f"- 剔除失真日后的 {len(valid)} 个有效交易日：数据方口径的净流入额合计 {total(mf, valid)}，"
        f"为正 {sum(1 for i in valid if mf[i] > 0)} 日；大单买卖差额合计 {total(lg, valid)}；超大单买卖差额合计 {total(elg, valid)}",
        f"- 最近 5 个有效交易日：净流入额合计 {total(mf, valid[-5:])}；大单 {total(lg, valid[-5:])}；超大单 {total(elg, valid[-5:])}",
    ]
    if bad:
        marks = "、".join(
            f"{rows[i].trade_date}（净流入额 {_signed_yi(mf[i])}，当日{limit_name.get(limit_state.get(rows[i].trade_date, ''), '涨跌停状态未知')}）"
            for i in bad
        )
        lines.append(f"- 失真日 {len(bad)} 天，未计入上述合计：{marks}")
    lines.append("最近 5 日明细：")
    for i in range(max(0, len(rows) - 5), len(rows)):
        flag = "（失真，不计入）" if i in bad else ""
        lines.append(f"- {rows[i].trade_date}：净流入额 {_signed_yi(mf[i])}，大单 {_signed_yi(lg[i])}，超大单 {_signed_yi(elg[i])}{flag}")

    opposite = sum(1 for i in valid if mf[i] * (lg[i] + elg[i]) < 0)
    content = "\n".join(lines)
    content += (
        "\n口径说明：净流入额由数据方单独计算，无法由大单与超大单的买卖金额推出，两者方向可能不同"
        f"（有效日中有 {opposite} 个交易日方向相反），引用时须写明用的是哪一个。"
        "失真日指净流入额的绝对值达到当日成交额九成以上的交易日，多为封板日，是成交方向判定的产物，不能读作资金流出或流入。"
        "各档按成交单金额大小划分，均不等于机构真实买卖。"
    )
    try:
        from app.services.datasource.free_ashare_feeds import fetch_stock_big_deals

        bd = await fetch_stock_big_deals(ts_code, min_amount_wan=50.0)
        if bd.get("big_deal_count"):
            top_txt = "；".join(
                f"{d['time']} {d['side']} {d['amount_wan']:.1f}万(@{d['price']:.2f})"
                for d in (bd.get("top_deals") or [])[:3]
            )
            content += (
                f"\n即时逐笔大单参考（东方财富分笔，单笔>={bd['min_amount_wan']:.0f}万元，近 {bd['tick_count']} 笔明细）："
                f"主买 {bd['buy_count']} 笔合计 {bd['buy_amount_wan']:.1f} 万元，"
                f"主卖 {bd['sell_count']} 笔合计 {bd['sell_amount_wan']:.1f} 万元，"
                f"逐笔净额 {bd['net_amount_wan']:+.1f} 万元"
                + (f"；最大单笔：{top_txt}" if top_txt else "")
                + "。"
            )
    except Exception as exc:
        logger.debug("[evidence] 逐笔大单补充跳过 %s: %s", ts_code, exc)
    return Evidence("m-flow", "flow", "个股资金流向", "Tushare moneyflow / 东财分笔", str(rows[-1].trade_date), content)


async def _event_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> list[Evidence]:
    from app.models.event import (
        HolderTrade, PerformanceExpress, PerformanceForecast, ShareFloat,
    )

    items: list[Evidence] = []

    today = date.today()

    trades = (await db.execute(
        select(HolderTrade).where(
            HolderTrade.ts_code == ts_code, HolderTrade.ann_date >= today - timedelta(days=730),
        ).order_by(desc(HolderTrade.ann_date)).limit(40)
    )).scalars().all()
    if trades:
        def trade_line(t) -> str:
            who = {"G": "高管", "P": "个人", "C": "公司"}.get(t.holder_type or "", t.holder_type or "类型未知")
            direction = "增持" if t.in_de == "IN" else "减持" if t.in_de == "DE" else t.in_de or "变动方向未知"
            ratio = _num(t.change_ratio)
            share = f"占流通股 {ratio:.2f}%" if ratio is not None else "占流通股比例未知"
            return (
                f"- {t.ann_date} {t.holder_name or '—'}（{who}）{direction} {_num(t.change_vol, 0.0) / 10000:,.2f} 万股，"
                f"{share}，均价 {_f(t.avg_price)}"
            )

        # 个人股东的零星变动没有分析价值，逐条列出只会挤占篇幅，归并成一句
        def trivial(t) -> bool:
            ratio = _num(t.change_ratio)
            return t.holder_type == "P" and ratio is not None and ratio < 0.01

        major = [t for t in trades if not trivial(t)]
        minor = [t for t in trades if trivial(t)]
        lines = [trade_line(t) for t in major[:12]]
        if minor:
            lines.append(
                f"- 另有 {len(minor)} 条个人股东的零星变动（单条占流通股不足 0.01%），"
                f"其中增持 {sum(1 for t in minor if t.in_de == 'IN')} 条、减持 {sum(1 for t in minor if t.in_de == 'DE')} 条"
            )
        lines.append(
            f"统计：近 2 年共 {len(trades)} 条记录，其中增持 {sum(1 for t in trades if t.in_de == 'IN')} 条、"
            f"减持 {sum(1 for t in trades if t.in_de == 'DE')} 条。"
        )
        lines.append("口径说明：交易记录来自公告，只反映已披露的变动。同一股东同一天可能出现多条记录（分笔披露或"
                     "重复披露），数量关系并不确定，请逐条引用，不要把它们相加。")
        items.append(Evidence("e-holder", "holder", "股东增减持记录", "Tushare stk_holdertrade", str(trades[0].ann_date), "\n".join(lines)))

    floats = (await db.execute(
        select(ShareFloat).where(
            ShareFloat.ts_code == ts_code, ShareFloat.float_date >= today - timedelta(days=30),
        ).order_by(ShareFloat.float_date).limit(20)
    )).scalars().all()
    if floats:
        def float_line(f) -> str:
            state = "待解禁" if f.float_date > today else "已解禁"
            return (
                f"- {f.float_date} {state} {_num(f.float_share, 0.0) / 10000:,.2f} 万股（占总股本 {_f(f.float_ratio)}%），"
                f"股东：{f.holder_name or '—'}，类型：{f.share_type or '—'}"
            )

        content = "\n".join(float_line(f) for f in floats)
        content += "\n口径说明：解禁只代表股份获得流通资格，不等于股东会卖出。"
        items.append(Evidence("e-unlock", "event", "限售解禁", "Tushare share_float", str(floats[0].float_date), content))

    forecasts = (await db.execute(
        select(PerformanceForecast).where(
            PerformanceForecast.ts_code == ts_code, PerformanceForecast.ann_date >= today - timedelta(days=730),
        ).order_by(desc(PerformanceForecast.ann_date)).limit(2)
    )).scalars().all()
    expresses = (await db.execute(
        select(PerformanceExpress).where(
            PerformanceExpress.ts_code == ts_code, PerformanceExpress.ann_date >= today - timedelta(days=730),
        ).order_by(desc(PerformanceExpress.ann_date)).limit(2)
    )).scalars().all()
    if forecasts or expresses:
        def stale(day) -> str:
            return "（距公告已超过一年，属历史记录）" if day and day < today - timedelta(days=365) else ""

        lines = []
        for f in forecasts:
            lines.append(
                f"- 业绩预告 {f.ann_date}（报告期 {f.end_date}，类型 {f.type or '—'}）{stale(f.ann_date)}："
                f"净利润变动幅度 {_f(f.p_change_min)}% ~ {_f(f.p_change_max)}%；{(f.summary or '')[:120]}"
            )
        for e in expresses:
            lines.append(
                f"- 业绩快报 {e.ann_date}（报告期 {e.end_date}）{stale(e.ann_date)}：营业总收入 {_yi(e.revenue)}，"
                f"净利润 {_yi(e.n_income)}，净利润同比 {_f(e.yoy_net_profit)}%"
            )
        lines.append("口径说明：预告与快报是未经审计的公司披露，正式财报可能与之存在差异；变动幅度指净利润相对上年同期的变化。")
        items.append(Evidence("e-forecast", "event", "业绩预告与快报", "Tushare forecast / express",
                              str((forecasts or expresses)[0].ann_date), "\n".join(lines)))

    try:
        from app.services.datasource.cninfo_announcements import fetch_cninfo_stock_notices
        from app.services.datasource.free_ashare_feeds import fetch_em_stock_notices

        notices = await fetch_cninfo_stock_notices(
            ts_code,
            days=60,
            limit=5,
            fetch_pdf_excerpt=(pack.depth == "deep"),
            excerpt_limit=1,
            timeout=5.0,
        )
        em_notices = await fetch_em_stock_notices(
            ts_code,
            days=60,
            limit=5,
            fetch_body=True,
            body_limit=2 if pack.depth == "deep" else 1,
            timeout=5.0,
        )
        # 优先使用含正文的公告，按公告标题/日期合并去重
        merged_notices: list[dict] = []
        seen_titles: set[str] = set()
        for src_list in (em_notices, notices):
            for n in src_list:
                t_key = f"{n.get('ann_date')}:{(n.get('title') or '')[:24]}"
                if t_key in seen_titles:
                    continue
                seen_titles.add(t_key)
                merged_notices.append(n)
        merged_notices.sort(key=lambda x: str(x.get("ann_date") or ""), reverse=True)
        merged_notices = merged_notices[:5]

        if merged_notices:
            n_lines = []
            for n in merged_notices:
                tags = f"【风险标签：{'、'.join(n['risk_tags'])}】" if n.get("risk_tags") else ""
                line = f"- {n['ann_date']} {n['title']}{tags}"
                if n.get("excerpt"):
                    line += f"\n  正文摘要：{n['excerpt'][:300]}…"
                n_lines.append(line)
            items.append(
                Evidence(
                    "e-notice",
                    "event",
                    "公司公告与正文风险扫描",
                    "巨潮资讯 / 东方财富公告正文",
                    merged_notices[0]["ann_date"],
                    "\n".join(n_lines),
                )
            )
    except Exception as exc:
        logger.debug("[evidence] 公告正文检索跳过 %s: %s", ts_code, exc)

    try:
        from app.services.datasource.free_ashare_feeds import fetch_stock_dividend_em, fetch_stock_dzjy

        dzjy = await fetch_stock_dzjy(ts_code, days=90, limit=5, timeout=5.0)
        if dzjy.get("items"):
            d_lines = [
                f"近 90 日大宗交易 {dzjy['count']} 笔，合计成交 {dzjy['total_amt_wan']:.2f} 万元，"
                f"平均折溢价率 {dzjy['avg_premium_pct']:+.2f}%（折价 {dzjy['discount_count']} 笔）："
            ]
            for d in dzjy["items"]:
                d_lines.append(
                    f"- {d['trade_date']}：成交价 {d['deal_price']:.2f}（收盘 {d['close_price']:.2f}，折溢价 {d['premium_pct']:+.2f}%），"
                    f"金额 {d['deal_amt_wan']:.1f} 万，买方[{d['buyer_name'] or '—'}]，卖方[{d['seller_name'] or '—'}]"
                )
            items.append(
                Evidence(
                    "e-dzjy",
                    "event",
                    "近期大宗交易折溢价",
                    "东方财富 RPT_DATA_BLOCKTRADE",
                    dzjy["items"][0]["trade_date"] or str(today),
                    "\n".join(d_lines),
                )
            )

        div = await fetch_stock_dividend_em(ts_code, limit=4, timeout=5.0)
        if div.get("items"):
            f_lines = []
            for r in div["items"]:
                f_lines.append(
                    f"- 报告期 {r['report_date'] or '—'}：{r['plan_profile'] or '—'}"
                    + (f"（进度：{r['assign_progress']}，除权除息日：{r['ex_dividend_date'] or '未定'}）")
                )
            items.append(
                Evidence(
                    "e-dividend",
                    "event",
                    "历史与最新分红送转",
                    "东方财富 RPT_SHAREBONUS_DET",
                    div["items"][0].get("ex_dividend_date") or div["items"][0].get("plan_notice_date") or str(today),
                    "\n".join(f_lines),
                )
            )
    except Exception as exc:
        logger.debug("[evidence] 东财大宗/分红补充跳过 %s: %s", ts_code, exc)
    return items


async def _social_evidence(db: AsyncSession, ts_code: str, stock_name: str, pack: EvidencePack) -> list[Evidence]:
    """抖音与 X 上与该股相关的已分析内容：属于第三方观点，只能支撑 opinion。"""
    from app.models.news import DouyinVideo, XPost

    symbol = ts_code.split(".")[0]
    since = datetime.utcnow() - timedelta(days=60)
    items: list[Evidence] = []

    videos = (await db.execute(
        select(DouyinVideo).where(
            DouyinVideo.status == "done", DouyinVideo.created_at >= since,
            or_(DouyinVideo.title.ilike(f"%{symbol}%"), DouyinVideo.title.ilike(f"%{stock_name}%"),
                DouyinVideo.desc.ilike(f"%{symbol}%"), DouyinVideo.desc.ilike(f"%{stock_name}%")),
        ).order_by(desc(DouyinVideo.created_at)).limit(4)
    )).scalars().all()
    for idx, v in enumerate(videos, start=1):
        a = v.analysis or {}
        items.append(Evidence(
            f"e-douyin-{idx}", "post", f"抖音：{(v.title or '')[:30]}", f"抖音 @{v.author or '未知'}",
            (v.publish_time or v.created_at).strftime("%Y-%m-%d") if (v.publish_time or v.created_at) else "—",
            f"标题：{(v.title or '')[:100]}\n摘要：{(a.get('summary') or '')[:160]}\n"
            f"AI 分析情绪：{a.get('sentiment') or '—'}（{a.get('sentiment_score', '—')}）；投资信号：{a.get('investment_signal') or '—'}",
        ))

    post_limit = max(1, int(pack.budget.get("max_posts", 4)))
    posts = (await db.execute(
        select(XPost).where(
            XPost.status == "done", XPost.tweet_time >= since,
            or_(XPost.content.ilike(f"%{stock_name}%"), XPost.content.ilike(f"%{symbol}%")),
        ).order_by(desc(XPost.tweet_time)).limit(post_limit)
    )).scalars().all()
    for idx, p in enumerate(posts, start=1):
        a = p.analysis or {}
        items.append(Evidence(
            f"e-x-{idx}", "post", f"X 推文：@{p.screen_name}", f"X @{p.screen_name}",
            p.tweet_time.strftime("%Y-%m-%d") if p.tweet_time else "—",
            f"正文：{(p.content or '')[:160]}\nAI 分析摘要：{(a.get('summary') or '')[:160]}\n情绪：{a.get('sentiment') or '—'}",
        ))
    return items


async def _market_evidence(db: AsyncSession, ts_code: str, pack: EvidencePack) -> Evidence | None:
    """市场情绪快照（由情绪模型任务每日生成；没有数据时该证据不出现）。"""
    from app.models.short_term import MarketEmotionSnapshot

    row = (await db.execute(
        select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(1)
    )).scalar_one_or_none()
    if not row:
        return None
    from app.services.market_emotion import factor_lines

    trend = (row.raw or {}).get("trend_vs_prev3")
    lines = [
        f"{row.trade_date}：情绪总分 {_f(row.emotion_score, 1)}（热度 {_f(row.heat, 1)}、赚钱效应 {_f(row.profit, 1)}、"
        f"结构 {_f(row.structure, 1)}），阶段「{row.phase or '—'}」"
        + (f"，较前三日均值 {trend:+.1f}" if trend is not None else "")
        + f"，置信度 {row.confidence or '—'}。",
        *factor_lines((row.raw or {}).get("factors") or {}),
        "口径说明：情绪分是规则模型对当日市场状态的描述，用于跨交易日比较，不是对后续走势的预测；"
        "置信度为「较低」时只说明数据不够，不代表市场情绪本身的高低。",
    ]
    return Evidence("m-market", "market", "市场情绪快照", "本地情绪模型", str(row.trade_date), "\n".join(lines))


# ──────────────────────────────────────────────
# 入口
# ──────────────────────────────────────────────

def enforce_evidence_budget(pack: EvidencePack) -> int:
    """按冻结预算裁剪证据总字符数（优先保留核心行情/估值/财务证据），返回裁剪前总字符数。"""
    item_cap = int(pack.budget.get("item_chars", _MAX_CONTENT_CHARS))
    total_cap = int(pack.budget.get("max_total_chars", 12000))
    for item in pack.items:
        if len(item.content) > item_cap:
            item.content = item.content[:item_cap] + "\n…（单条超出预算已截断）"

    raw_total = sum(len(item.content) for item in pack.items)
    if raw_total <= total_cap:
        return raw_total

    # 从后往前缩减次要第三方观点类证据（研报/舆情），保底保留前 4 项核心事实与至少 160 字上下文
    cur_total = raw_total
    for item in reversed(pack.items[4:]):
        if cur_total <= total_cap:
            break
        floor = 160
        if len(item.content) > floor:
            drop = min(len(item.content) - floor, cur_total - total_cap)
            keep = len(item.content) - drop
            item.content = item.content[:keep] + "\n…（按冻结预算精简）"
            cur_total -= drop
    return raw_total


async def build_evidence(
    db: AsyncSession,
    ts_code: str,
    stock_name: str,
    *,
    depth: str = "standard",
) -> EvidencePack:
    """汇总一只股票的全部证据。单个数据源出错不影响其它证据，只记为缺口。"""
    pack = EvidencePack(depth=depth, budget=get_depth_budget(depth))
    single: list[tuple[str, Callable[..., Awaitable[Evidence | None]]]] = [
        ("行情与量价", _price_evidence), ("因果价格结构", _structure_evidence), ("涨跌停记录", _limit_evidence), ("题材归属", _theme_evidence),
        ("估值与历史分位", _valuation_evidence), ("财务指标", _fina_evidence), ("现金流", _cashflow_evidence),
        ("利润表与资产负债表", _statement_evidence), ("个股资金流向", _flow_evidence), ("市场情绪快照", _market_evidence),
    ]
    for label, builder in single:
        try:
            item = await builder(db, ts_code, pack)
            if item:
                pack.items.append(item)
            elif label not in ("涨跌停记录", "因果价格结构"):
                pack.missing.append(label)
        except Exception as exc:
            logger.warning("[evidence] %s 构建失败 %s: %s", label, ts_code, exc)
            pack.missing.append(label)

    multi: list[tuple[str, Callable[..., Awaitable[list[Evidence]]]]] = [
        ("卖方研报", _report_evidence), ("龙虎榜", _lhb_evidence), ("股东与业绩事件", _event_evidence),
    ]
    for label, builder in multi:
        try:
            pack.items.extend(await builder(db, ts_code, pack))
        except Exception as exc:
            logger.warning("[evidence] %s 构建失败 %s: %s", label, ts_code, exc)
            pack.missing.append(label)

    try:
        pack.items.extend(await _social_evidence(db, ts_code, stock_name, pack))
    except Exception as exc:
        logger.warning("[evidence] 舆情构建失败 %s: %s", ts_code, exc)

    if not pack.latest_trade_date:
        pack.missing.insert(0, "行情数据（请先同步该股票日线）")

    # 按固定顺序排列，并执行冻结预算裁剪
    pack.items.sort(key=_order_key)
    enforce_evidence_budget(pack)
    return pack
