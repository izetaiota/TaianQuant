"""市场情绪模型 — 给每个交易日的短线情绪打分，并整理连板梯队与题材热度

这是一套规则模型，不是经过回测验证的预测器：它描述「当天市场处在什么状态」，
分值用于跨交易日横向比较，不直接构成买卖信号。

     总分 = 热度 × 35% + 赚钱效应 × 40% + 结构 × 25% − 跌停压力

冷热程度按单日分数判定，方向按「当日分数相对前三个交易日均值的变化」判定：
只和三天前比，一根大阳线或大阴线之后方向会连着错好几天。

每个因子先按绝对锚点映射到 0~100；历史样本足够时再与历史分位各占一半——
只看绝对值，冷清年份里天天低分；只看分位，横盘市里也会被强行拉开。
锚点与权重都是可调的默认值，全部原始指标保存在快照的 raw 字段里，调整后无需重新取数即可重算。
"""
from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

MODEL_VERSION = "emotion-v1"

GROUP_WEIGHTS = {"heat": 0.35, "profit": 0.40, "structure": 0.25}
# 与历史分位混合所需的最少历史样本数
MIN_HISTORY_FOR_PERCENTILE = 60
HISTORY_WINDOW = 250
# 全市场涨跌幅条数达到这个数才算有广度数据
MIN_BREADTH_ROWS = 1000

# 绝对锚点：(因子取值, 映射分)，分段线性；默认值按 A 股近年的常见区间设定，可调
ANCHORS: dict[str, list[tuple[float, float]]] = {
    "limit_up": [(0, 0), (20, 25), (45, 50), (80, 75), (150, 100)],
    "seal_rate": [(40, 0), (60, 35), (75, 65), (90, 100)],
    "lianban": [(0, 0), (8, 35), (18, 65), (30, 100)],
    "max_height": [(1, 0), (3, 30), (5, 60), (7, 85), (10, 100)],
    "advance_ratio": [(10, 0), (35, 35), (50, 50), (65, 70), (90, 100)],
    "median_change": [(-4, 0), (-1, 25), (0, 50), (1.5, 75), (3.5, 100)],
    "limit_premium": [(-6, 0), (-2, 25), (0, 50), (3, 80), (6, 100)],
    "promotion_rate": [(0, 0), (10, 25), (20, 50), (35, 75), (50, 100)],
    "ladder_integrity": [(0, 0), (40, 40), (70, 75), (100, 100)],
    "theme_concentration": [(0, 20), (25, 50), (50, 80), (75, 100)],
    "lhb_net_yi": [(-30, 0), (0, 50), (30, 100)],
    "limit_down": [(0, 0), (10, 4), (30, 12), (60, 25), (100, 25)],
}

FACTOR_META = {
    "limit_up": ("涨停家数", "heat"),
    "seal_rate": ("封板率", "heat"),
    "lianban": ("连板家数", "heat"),
    "max_height": ("最高连板数", "heat"),
    "advance_ratio": ("上涨家数占比", "profit"),
    "median_change": ("全市场涨幅中位数", "profit"),
    "limit_premium": ("昨日涨停股今日表现", "profit"),
    "promotion_rate": ("连板晋级率", "profit"),
    "ladder_integrity": ("梯队完整度", "structure"),
    "theme_concentration": ("题材集中度", "structure"),
    "lhb_net_yi": ("龙虎榜净买入", "structure"),
    "limit_down": ("跌停家数", "penalty"),
}
GROUP_LABELS = {"heat": "热度", "profit": "赚钱效应", "structure": "结构", "penalty": "跌停压力"}
PHASE_LABELS = ("冰点", "修复", "升温", "高潮", "回落", "退潮")


# ──────────────────────────────────────────────
# 映射工具
# ──────────────────────────────────────────────

def piecewise(value: float, anchors: list[tuple[float, float]]) -> float:
    """按锚点分段线性映射，超出两端按端点取值。"""
    if value <= anchors[0][0]:
        return float(anchors[0][1])
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if value <= x1:
            return y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return float(anchors[-1][1])


def percentile(value: float, history: list[float]) -> float | None:
    """取值在历史序列中的分位（0~100）：有多少比例的历史值不高于它。"""
    if len(history) < MIN_HISTORY_FOR_PERCENTILE:
        return None
    return sum(1 for h in history if h <= value) / len(history) * 100


# ──────────────────────────────────────────────
# 取数
# ──────────────────────────────────────────────

@dataclass
class DayInputs:
    """一个交易日的原始指标。缺的数据留空，由 evaluate 决定各因子是否可用。"""

    trade_date: date
    pool: list[dict] = field(default_factory=list)            # 当日涨跌停池
    prev_limit_up: dict[str, int] = field(default_factory=dict)   # 上一交易日涨停股 → 当时的连板数
    pct_chg: dict[str, float] = field(default_factory=dict)       # 当日全市场涨跌幅
    amount: float = 0.0                                            # 当日全市场成交额（千元）
    themes: dict[str, str] = field(default_factory=dict)           # 涨停股 → 开盘啦标注的题材
    lhb_net: float | None = None                                   # 龙虎榜净买入合计（元）

    @property
    def has_breadth(self) -> bool:
        return len(self.pct_chg) >= MIN_BREADTH_ROWS

    def ups(self) -> list[dict]:
        return [p for p in self.pool if p["limit_type"] == "U"]

    def downs(self) -> list[dict]:
        return [p for p in self.pool if p["limit_type"] == "D"]

    def broken(self) -> list[dict]:
        return [p for p in self.pool if p["limit_type"] == "Z"]


async def collect_inputs(db: AsyncSession, trade_date: date, prev_date: date | None) -> DayInputs:
    """从本地表读取一个交易日的全部原始指标（不调用外部接口）。"""
    from app.models.market import StockDaily
    from app.models.short_term import StockKplLimit, StockLimitPool, StockTopList

    day = DayInputs(trade_date=trade_date)
    pool = (await db.execute(select(StockLimitPool).where(StockLimitPool.trade_date == trade_date))).scalars().all()
    day.pool = [
        {"ts_code": p.ts_code, "name": p.name, "industry": p.industry, "limit_type": p.limit_type,
         "limit_times": int(p.limit_times or 1), "first_time": p.first_time, "open_times": int(p.open_times or 0)}
        for p in pool
    ]
    if prev_date:
        rows = (await db.execute(
            select(StockLimitPool.ts_code, StockLimitPool.limit_times).where(
                StockLimitPool.trade_date == prev_date, StockLimitPool.limit_type == "U",
            )
        )).all()
        day.prev_limit_up = {code: int(times or 1) for code, times in rows}

    breadth = (await db.execute(
        select(StockDaily.ts_code, StockDaily.pct_chg, StockDaily.amount).where(StockDaily.trade_date == trade_date)
    )).all()
    if len(breadth) >= MIN_BREADTH_ROWS:
        day.pct_chg = {code: float(pct) for code, pct, _ in breadth if pct is not None}
        day.amount = float(sum((amt or 0) for _, _, amt in breadth))

    day.themes = {
        code: theme for code, theme in (await db.execute(
            select(StockKplLimit.ts_code, StockKplLimit.theme).where(StockKplLimit.trade_date == trade_date)
        )).all() if theme
    }
    lhb = (await db.execute(
        select(func.sum(StockTopList.net_amount)).where(StockTopList.trade_date == trade_date)
    )).scalar()
    day.lhb_net = float(lhb) if lhb is not None else None
    return day


# ──────────────────────────────────────────────
# 打分（纯函数）
# ──────────────────────────────────────────────

@dataclass
class Factor:
    key: str
    value: float | None
    absolute: float | None
    percentile: float | None = None
    detail: str = ""

    @property
    def name(self) -> str:
        return FACTOR_META[self.key][0]

    @property
    def group(self) -> str:
        return FACTOR_META[self.key][1]

    @property
    def score(self) -> float | None:
        """最终得分：有历史分位时与绝对分各占一半，否则只用绝对分。"""
        if self.absolute is None:
            return None
        if self.percentile is None:
            return round(self.absolute, 1)
        return round(self.absolute * 0.5 + self.percentile * 0.5, 1)

    def to_dict(self) -> dict:
        return {
            "name": self.name, "group": self.group, "value": self.value, "score": self.score,
            "absolute": self.absolute, "percentile": self.percentile, "detail": self.detail,
        }


def factor_lines(factors: dict) -> list[str]:
    """把因子写成几句可读的指标描述。接受 Factor 映射，也接受快照 raw 里的字典结构。"""
    def value(key: str):
        item = factors.get(key) or {}
        return item.get("value") if isinstance(item, dict) else getattr(item, "value", None)

    def show(key: str, fmt: str = "{:.0f}") -> str:
        v = value(key)
        return "—" if v is None else fmt.format(v)

    lines = [
        f"涨停 {show('limit_up')} 家、封板率 {show('seal_rate', '{:.1f}')}%、连板 {show('lianban')} 家、"
        f"最高 {show('max_height')} 连板、跌停 {show('limit_down')} 家",
        f"上涨家数占比 {show('advance_ratio')}%、涨幅中位数 {show('median_change', '{:+.2f}')}%、"
        f"连板晋级率 {show('promotion_rate')}%、昨日涨停股今日平均 {show('limit_premium', '{:+.2f}')}%",
    ]
    if value("theme_concentration") is not None:
        lines.append(f"涨停最多的三个题材占全部题材标注的 {show('theme_concentration')}%")
    if value("lhb_net_yi") is not None:
        lines.append(f"龙虎榜上榜个股净买入合计 {show('lhb_net_yi', '{:+.2f}')} 亿元")
    missing = []
    for key, (name, _) in FACTOR_META.items():
        item = factors.get(key) or {}
        if value(key) is None and isinstance(item, dict) and item.get("detail"):
            missing.append(f"{name}（{item['detail']}）")
    if missing:
        lines.append("缺少数据的指标：" + "、".join(missing))
    return lines


def compute_factors(day: DayInputs) -> dict[str, Factor]:
    """把原始指标换算成因子。数据不够的因子 value 为 None，不参与打分。"""
    ups, downs, broken = day.ups(), day.downs(), day.broken()
    heights = [p["limit_times"] for p in ups]
    up_codes = {p["ts_code"] for p in ups}
    lianban = sum(1 for h in heights if h >= 2)
    max_height = max(heights) if heights else 0
    factors: dict[str, Factor] = {}

    def put(key: str, value: float | None, detail: str = "") -> None:
        anchors = ANCHORS[key]
        factors[key] = Factor(key, value, None if value is None else piecewise(value, anchors), detail=detail)

    has_pool = bool(ups) or bool(broken)
    put("limit_up", float(len(ups)) if has_pool else None, f"涨停 {len(ups)} 家")
    seal = len(ups) / (len(ups) + len(broken)) * 100 if has_pool else None
    put("seal_rate", seal, f"涨停 {len(ups)} 家、炸板 {len(broken)} 家")
    put("lianban", float(lianban) if has_pool else None, f"连板 {lianban} 家")
    put("max_height", float(max_height) if has_pool else None, f"最高 {max_height} 连板" if max_height else "无涨停")
    put("limit_down", float(len(downs)) if has_pool else None, f"跌停 {len(downs)} 家")

    breadth = day.has_breadth
    if breadth and day.pct_chg:
        values = list(day.pct_chg.values())
        advancing = sum(1 for v in values if v > 0)
        put("advance_ratio", advancing / len(values) * 100, f"上涨 {advancing} 家 / 共 {len(values)} 家")
        put("median_change", float(statistics.median(values)), f"中位数 {statistics.median(values):+.2f}%")
    else:
        put("advance_ratio", None, "缺少全市场涨跌数据")
        put("median_change", None, "缺少全市场涨跌数据")

    premium = [day.pct_chg[c] for c in day.prev_limit_up if c in day.pct_chg]
    if len(premium) >= 5:
        put("limit_premium", sum(premium) / len(premium), f"昨日涨停股今日平均 {sum(premium) / len(premium):+.2f}%（{len(premium)} 只）")
    else:
        put("limit_premium", None, "缺少昨日涨停股或全市场涨跌数据")

    if len(day.prev_limit_up) >= 5:
        promoted = len(day.prev_limit_up.keys() & up_codes)
        put("promotion_rate", promoted / len(day.prev_limit_up) * 100, f"{promoted} / {len(day.prev_limit_up)} 只昨日涨停股今日继续涨停")
    else:
        put("promotion_rate", None, "缺少上一交易日的涨停数据")

    if not has_pool or max_height < 2:
        put("ladder_integrity", 50.0 if has_pool else None, "没有连板，梯队不成立，按中性计" if has_pool else "缺少涨跌停数据")
    else:
        present = {h for h in heights}
        integrity = sum(1 for level in range(1, max_height + 1) if level in present) / max_height * 100
        put("ladder_integrity", integrity, f"1 到 {max_height} 板中有 {sum(1 for level in range(1, max_height + 1) if level in present)} 个层级有股票")

    tagged = [p for p in ups if day.themes.get(p["ts_code"])]
    if len(tagged) >= 5 and len(tagged) >= len(ups) * 0.5:
        counts: dict[str, int] = {}
        for p in tagged:
            for theme in split_themes(day.themes[p["ts_code"]]):
                counts[theme] = counts.get(theme, 0) + 1
        # 一只涨停股可能同时带几个题材，所以分母用题材标注总数而不是股票数
        top3 = sum(sorted(counts.values(), reverse=True)[:3])
        total_tags = sum(counts.values())
        put("theme_concentration", top3 / total_tags * 100,
            f"涨停数最多的三个题材占全部题材标注的 {top3 / total_tags * 100:.0f}%（共 {total_tags} 条标注）")
    else:
        put("theme_concentration", None, "开盘啦题材数据不足")

    if day.lhb_net is not None:
        put("lhb_net_yi", day.lhb_net / 1e8, f"上榜个股净买入合计 {day.lhb_net / 1e8:+.2f} 亿元")
    else:
        put("lhb_net_yi", None, "缺少龙虎榜数据")
    return factors


def split_themes(text: str) -> list[str]:
    """开盘啦的题材字段可能把多个题材写在一起。"""
    for sep in ("、", ",", "，", ";", "；", "/"):
        text = text.replace(sep, "|")
    return [t.strip() for t in text.split("|") if t.strip()]


def _group_score(factors: dict[str, Factor], group: str) -> tuple[float | None, list[str]]:
    scores = [f.score for f in factors.values() if f.group == group and f.score is not None]
    missing = [f.name for f in factors.values() if f.group == group and f.score is None]
    return (sum(scores) / len(scores) if scores else None), missing


@dataclass
class EmotionResult:
    trade_date: date
    score: float
    heat: float
    profit: float
    structure: float
    smoothed: float          # 近三个交易日总分均值，仅作参考
    phase: str
    confidence: str
    history_samples: int
    factors: dict[str, Factor]
    trend: float | None
    missing: list[str]
    raw_phase: str = ""
    phase_note: str = ""

    def to_row(self) -> dict:
        return {
            "trade_date": self.trade_date,
            "model_version": MODEL_VERSION,
            "emotion_score": round(self.score, 2),
            "heat": round(self.heat, 2),
            "profit": round(self.profit, 2),
            "structure": round(self.structure, 2),
            "phase": self.phase,
            "confidence": self.confidence,
            "history_samples": self.history_samples,
            "raw": {
                "weights": GROUP_WEIGHTS,
                "smoothed_score": self.smoothed,
                "trend_vs_prev3": self.trend,
                "raw_phase": self.raw_phase or self.phase,
                "phase_note": self.phase_note,
                "missing": self.missing,
                "factors": {key: f.to_dict() for key, f in self.factors.items()},
                "groups": {
                    "heat": round(self.heat, 2), "profit": round(self.profit, 2),
                    "structure": round(self.structure, 2),
                    "limit_down_penalty": self.factors["limit_down"].score or 0.0,
                },
            },
        }

    def headline(self) -> str:
        """给证据层与简报用的一段话。"""
        trend = f"，较前三日均值 {self.trend:+.1f}" if self.trend is not None else ""
        return "；".join([
            *factor_lines(self.factors),
            f"阶段「{self.phase}」（当日 {self.score:.1f}，三日均分 {self.smoothed:.1f}{trend}；置信度 {self.confidence}）",
        ])


def phase_of(score: float, trend: float | None) -> str:
    """按冷热程度（当日分数）结合方向（相对前三个交易日均值的变化）划分阶段。

    沿用短线常用的情绪周期说法：冰点 → 修复 → 升温 → 高潮 → 回落 → 退潮 → 冰点。
    冷热看当日分数，方向看相对前三个交易日均值的变化；中高位走弱叫「回落」，中低位走弱叫「退潮」。
    """
    change = trend if trend is not None else 0.0
    if score >= 70:
        return "高潮"
    if score >= 55:
        return "升温" if change >= 0 else "回落"
    if score >= 35:
        return "修复" if change >= 0 else "退潮"
    return "冰点"


def confirm_phase(raw_phase: str, history: list[dict]) -> tuple[str, str]:
    """情绪阶段连续 2 日确认防抖：新阶段至少连续 2 个交易日出现才正式切换（参考 tick-stock-panel）。

    返回 (正式阶段, 说明文字)；history 中不含上一日已确认阶段时退化为直接使用当日初判。
    """
    if not history:
        return raw_phase, ""
    prev_confirmed = history[0].get("phase")
    if not prev_confirmed or raw_phase == prev_confirmed:
        return raw_phase, ""
    prev_raw = history[0].get("raw_phase") or prev_confirmed
    if prev_raw == raw_phase:
        return raw_phase, f"连续 2 个交易日呈现「{raw_phase}」，正式由「{prev_confirmed}」切换"
    return prev_confirmed, f"当日初判为「{raw_phase}」，暂维持「{prev_confirmed}」（需连续 2 日确认切换）"


def evaluate(day: DayInputs, history: list[dict] | None = None) -> EmotionResult:
    """给一个交易日打分。history 是此前各日的快照 raw（按时间倒序），用于分位与趋势。"""
    history = history or []
    factors = compute_factors(day)
    samples = 0
    for key, factor in factors.items():
        values = [h["factors"][key]["value"] for h in history
                  if (h.get("factors") or {}).get(key) and h["factors"][key]["value"] is not None]
        factor.percentile = percentile(factor.value, values) if factor.value is not None else None
        samples = max(samples, len(values))

    heat, miss_heat = _group_score(factors, "heat")
    profit, miss_profit = _group_score(factors, "profit")
    structure, miss_structure = _group_score(factors, "structure")
    # 某一组完全没有数据时按中性的 50 分计，同时在置信度上体现
    heat = 50.0 if heat is None else heat
    profit = 50.0 if profit is None else profit
    structure = 50.0 if structure is None else structure
    penalty = factors["limit_down"].score or 0.0
    score = max(0.0, min(100.0, heat * GROUP_WEIGHTS["heat"] + profit * GROUP_WEIGHTS["profit"]
                         + structure * GROUP_WEIGHTS["structure"] - penalty))

    # 方向：当日分数相对前三个交易日（有多少算多少）均值的变化；三日均分只作参考
    previous = [float(h["score"]) for h in history[:3] if h.get("score") is not None]
    recent = [score] + previous[:2]
    smoothed = round(sum(recent) / len(recent), 2)
    trend = round(score - sum(previous) / len(previous), 2) if previous else None
    raw_phase = phase_of(score, trend)
    phase, phase_note = confirm_phase(raw_phase, history)

    missing = miss_heat + miss_profit + miss_structure
    if not day.has_breadth or len(history) < 30 or not (day.ups() or day.broken()):
        confidence = "较低"
    elif len(history) >= MIN_HISTORY_FOR_PERCENTILE and not missing:
        confidence = "正式"
    else:
        confidence = "中等"

    return EmotionResult(
        trade_date=day.trade_date, score=round(score, 2), heat=heat, profit=profit, structure=structure,
        smoothed=smoothed, phase=phase, confidence=confidence, history_samples=samples, factors=factors,
        trend=trend, missing=missing, raw_phase=raw_phase, phase_note=phase_note,
    )


# ──────────────────────────────────────────────
# 连板梯队与题材热度（纯函数）
# ──────────────────────────────────────────────

def build_ladder(day: DayInputs, top_per_level: int = 12) -> dict:
    """连板梯队：按连板数分层，并给出每一层相对上一日的晋级率。"""
    ups = day.ups()
    by_height: dict[int, list[dict]] = {}
    for p in ups:
        by_height.setdefault(p["limit_times"], []).append(p)
    max_height = max(by_height) if by_height else 0
    levels = []
    for height in range(max_height, 0, -1):
        stocks = sorted(by_height.get(height, []), key=lambda p: (p["open_times"], p["first_time"] or ""))
        base = sum(1 for times in day.prev_limit_up.values() if times == height - 1)
        rate = round(len(stocks) / base * 100, 1) if height >= 2 and base else None
        levels.append({
            "height": height, "count": len(stocks), "promotion_rate": rate,
            "stocks": [
                {"ts_code": p["ts_code"], "name": p["name"], "industry": p["industry"],
                 "first_time": p["first_time"], "open_times": p["open_times"],
                 "theme": day.themes.get(p["ts_code"], "")}
                for p in stocks[:top_per_level]
            ],
        })

    def brief(items: list[dict]) -> list[dict]:
        return [{"ts_code": p["ts_code"], "name": p["name"], "industry": p["industry"]} for p in items[:30]]

    return {
        "trade_date": day.trade_date, "limit_up": len(ups), "lianban": sum(1 for p in ups if p["limit_times"] >= 2),
        "max_height": max_height, "broken_count": len(day.broken()), "limit_down_count": len(day.downs()),
        "levels": levels, "broken": brief(day.broken()), "limit_down": brief(day.downs()),
    }


def build_theme_heat(day: DayInputs, top_n: int = 10) -> list[dict]:
    """题材热度：按开盘啦给涨停股标注的题材归类，统计涨停数、连板数与最高连板。"""
    groups: dict[str, dict] = {}
    for p in day.ups():
        for theme in split_themes(day.themes.get(p["ts_code"], "")):
            g = groups.setdefault(theme, {"theme": theme, "limit_up": 0, "lianban": 0, "max_height": 0, "stocks": []})
            g["limit_up"] += 1
            g["lianban"] += p["limit_times"] >= 2
            g["max_height"] = max(g["max_height"], p["limit_times"])
            g["stocks"].append(p)
    ranked = sorted(groups.values(), key=lambda g: (g["limit_up"], g["max_height"]), reverse=True)[:top_n]
    total = max(1, len(day.ups()))
    for g in ranked:
        g["share"] = round(g["limit_up"] / total * 100, 1)
        g["stocks"] = [{"ts_code": p["ts_code"], "name": p["name"], "height": p["limit_times"]}
                       for p in sorted(g["stocks"], key=lambda p: -p["limit_times"])[:8]]
    return ranked


def build_mainline_10min(day: DayInputs, *, prev_themes: list[str] | None = None) -> dict[str, Any]:
    """每日 10 分钟 A 股主线识别清单（早盘涨停梯队 + 当前/潜在主线池 + 陷阱提示）。"""
    ups = day.ups()
    broken = day.broken()
    downs = day.downs()

    # 1. 最早封板前 5 只及题材分布
    early_sorted = sorted(ups, key=lambda p: (0 if p.get("first_time") else 1, p.get("first_time") or "99:99:99", p["ts_code"]))
    early_top5 = [
        {
            "ts_code": p["ts_code"],
            "name": p["name"],
            "first_time": p.get("first_time") or "—",
            "limit_times": p["limit_times"],
            "theme": day.themes.get(p["ts_code"], "") or "未标注",
        }
        for p in early_sorted[:5]
    ]

    # 2. 题材强度分级（当前主线 <=2，潜在主线 <=3）
    prev_set = set(prev_themes or [])
    ranked = build_theme_heat(day, top_n=10)
    current_mainlines: list[dict[str, Any]] = []
    potential_mainlines: list[dict[str, Any]] = []

    for idx, g in enumerate(ranked):
        if idx < 2 and g["limit_up"] >= 3:
            tier = "当前主线"
        elif g["limit_up"] >= 2 or idx < 5:
            tier = "潜在主线"
        else:
            tier = "零星分支"
        g["tier"] = tier
        g["continuity"] = "延续主线" if g["theme"] in prev_set else "新启动"
        if tier == "当前主线" and len(current_mainlines) < 2:
            current_mainlines.append(g)
        elif tier == "潜在主线" and len(potential_mainlines) < 3:
            potential_mainlines.append(g)

    max_height = max((p["limit_times"] for p in ups), default=0)
    top_theme_up = ranked[0]["limit_up"] if ranked else 0
    total_tried = len(ups) + len(broken)
    broken_rate = round(len(broken) / total_tried * 100.0, 1) if total_tried > 0 else None

    traps: list[str] = []
    if max_height >= 3 and top_theme_up < 3:
        traps.append(f"孤军深入警示：连板高度达 {max_height} 板，但单一题材涨停不足 3 只，缺少板块梯队响应")
    if total_tried >= 10 and broken_rate is not None and broken_rate > 35.0:
        traps.append(f"高炸板分歧警示：当日炸板 {len(broken)} 只（炸板率 {broken_rate:.1f}%），追涨接力风险上升")
    if len(downs) >= 15 or (ups and len(downs) > len(ups) / 2):
        traps.append(f"跌停扩散警示：跌停 {len(downs)} 只 vs 涨停 {len(ups)} 只，需防主线高低切换退潮")

    return {
        "trade_date": day.trade_date,
        "limit_up": len(ups),
        "broken_count": len(broken),
        "limit_down_count": len(downs),
        "broken_rate_pct": broken_rate,
        "max_height": max_height,
        "early_limit_ups": early_top5,
        "current_mainlines": current_mainlines,
        "potential_mainlines": potential_mainlines,
        "themes": ranked,
        "traps": traps,
    }


# ──────────────────────────────────────────────
# 落库
# ──────────────────────────────────────────────

async def load_history(db: AsyncSession, before: date | None, limit: int = HISTORY_WINDOW) -> list[dict]:
    """读取某个交易日之前的快照 raw（时间倒序），带当日总分。"""
    from app.models.short_term import MarketEmotionSnapshot

    stmt = select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(limit)
    if before:
        stmt = stmt.where(MarketEmotionSnapshot.trade_date < before)
    rows = (await db.execute(stmt)).scalars().all()
    return [{"trade_date": r.trade_date, "score": float(r.emotion_score) if r.emotion_score is not None else None,
             "phase": r.phase, **(r.raw or {})} for r in rows]


async def save_snapshot(db: AsyncSession, result: EmotionResult) -> None:
    from app.models.short_term import MarketEmotionSnapshot

    row = result.to_row()
    stmt = insert(MarketEmotionSnapshot).values(**row)
    stmt = stmt.on_conflict_do_update(
        index_elements=["trade_date"],
        set_={k: getattr(stmt.excluded, k) for k in row if k != "trade_date"},
    )
    await db.execute(stmt)
    await db.commit()


async def compute_and_save(db: AsyncSession, trade_date: date) -> EmotionResult:
    """计算并保存一个交易日的情绪快照。上一交易日取日历表里最近的一个开市日。"""
    from app.services.tushare_service import TushareService

    prev = await TushareService().latest_trading_day(db, trade_date - timedelta(days=1))
    day = await collect_inputs(db, trade_date, prev)
    if not (day.ups() or day.broken() or day.downs()):
        raise RuntimeError(f"{trade_date} 没有涨跌停数据，请先同步该日的涨跌停池")
    result = evaluate(day, await load_history(db, before=trade_date))
    await save_snapshot(db, result)
    logger.info("情绪快照 %s：%s（%.1f，置信度 %s）", trade_date, result.phase, result.score, result.confidence)
    return result


def snapshot_to_dict(row) -> dict[str, Any]:
    """快照 ORM 对象 → 接口返回用的字典。"""
    raw = row.raw or {}
    return {
        "trade_date": row.trade_date, "model_version": row.model_version,
        "emotion_score": (value := float(row.emotion_score) if row.emotion_score is not None else None),
        "score": value,          # 与历史序列接口的字段名保持一致
        "heat": float(row.heat) if row.heat is not None else None,
        "profit": float(row.profit) if row.profit is not None else None,
        "structure": float(row.structure) if row.structure is not None else None,
        "phase": row.phase, "raw_phase": raw.get("raw_phase") or row.phase, "phase_note": raw.get("phase_note") or "",
        "confidence": row.confidence, "history_samples": row.history_samples,
        "smoothed_score": raw.get("smoothed_score"), "trend_vs_prev3": raw.get("trend_vs_prev3"),
        "missing": raw.get("missing") or [],
        "factors": raw.get("factors") or {},
    }
