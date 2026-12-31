"""持仓巡检 — 四维评分与程序复算总分

四个维度（持仓状态、抗风险、分散度、风格匹配）全部由程序计算，总分由这四项加权复算，不由任何模型自己给总分。
「持仓状态」优先采用最近 30 天内 AI 个股分析的评级；没有分析或已过期的仓位退回到技术面状态，并注明覆盖率。

风格参考值（单只上限、现金下限等）是经验值，只是对照的标尺。巡检描述组合的现状与问题，不给买卖指令。
"""
from __future__ import annotations

import calendar
import hashlib
import json
import logging
import math
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

MODEL_VERSION = "inspection-v1"
ANALYSIS_MAX_AGE_DAYS = 30      # 超过这个天数的 AI 分析不再当作「当前评级」
VOL_WINDOW = 60                 # 年化波动率用的日收益数
CORR_WINDOW = 60                # 相关性用的日收益数
CORR_MIN_OVERLAP = 20
HIGH_CORR = 0.7
HIGH_VOL = 60.0                 # 年化波动率 ≥ 60% 视为高波动
SHORT_TERM_LOOKBACK = 10        # 近 10 个交易日上过涨跌停池或龙虎榜的，计为短线 / 题材仓位
DRAWDOWN_WINDOW = 60            # 回撤相对近 60 日最高价
DEEP_LOSS = -20.0               # 浮动亏损 ≤ -20% 视为高风险
TRADING_DAYS_PER_YEAR = 250

RATING_SCORES = {"买入": 85, "持有": 65, "观望": 50, "减仓": 35, "卖出": 20}
GRADE_SCORES = {"机会": 75.0, "观察": 55.0, "风险": 30.0}

# 三种风格的参考值：单只与前三大的仓位上限、现金下限、高波动与短线仓位上限、止损风险预算（占总资产 %）、单一题材上限
PROFILES: dict[str, dict[str, Any]] = {
    "aggressive": {"label": "进取", "max_single": 40, "max_top3": 80, "min_cash": 5, "max_high_risk": 60,
                   "max_stop_risk": 12.0, "max_short_term": 60, "theme_limit": 65},
    "balanced": {"label": "稳健", "max_single": 30, "max_top3": 70, "min_cash": 20, "max_high_risk": 40,
                 "max_stop_risk": 8.0, "max_short_term": 40, "theme_limit": 50},
    "steady": {"label": "保守", "max_single": 20, "max_top3": 50, "min_cash": 40, "max_high_risk": 20,
               "max_stop_risk": 5.0, "max_short_term": 20, "theme_limit": 40},
}
SCORE_WEIGHTS = {"state": 0.45, "resilience": 0.25, "diversification": 0.20, "style": 0.10}
DIMENSION_LABELS = {"state": "持仓状态", "resilience": "抗风险", "diversification": "分散度", "style": "风格匹配"}


# ──────────────────────────────────────────────
# 纯计算
# ──────────────────────────────────────────────

def _f(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def _clip(value: float) -> int:
    return int(round(max(0.0, min(100.0, value))))


def diminishing(penalties: list[float], limit: float) -> float:
    """多项扣分叠加时逐项打折：最重的一项全算，第二项减半，其余按四分之一，并设总上限。"""
    total = 0.0
    for index, penalty in enumerate(sorted(penalties, reverse=True)):
        total += penalty * (1.0 if index == 0 else 0.5 if index == 1 else 0.25)
    return min(limit, total)


def holding_state_score(holding: dict) -> tuple[float, str]:
    """单只持仓的状态分：有近期 AI 评级的按评级，否则按当日技术信号并叠加回撤与浮亏的扣分。"""
    rating = holding.get("rating")
    if rating in RATING_SCORES:
        return float(RATING_SCORES[rating]), f"按 {holding.get('rating_date')} 的 AI 分析评级「{rating}」"
    score = GRADE_SCORES.get(holding.get("grade") or "", 60.0)
    notes = [f"无近期 AI 分析，按当日技术信号（{holding.get('grade') or '无信号'}）计分"]
    if holding.get("drawdown_pct") is not None and holding["drawdown_pct"] <= -20:
        score -= 15
        notes.append(f"距 60 日高点回撤 {holding['drawdown_pct']:.0f}%")
    pnl = holding.get("pnl_pct")
    if pnl is None and holding.get("cost_price") and holding.get("close"):
        pnl = (holding["close"] / holding["cost_price"] - 1) * 100
    if pnl is not None and pnl <= -15:
        score -= 10
        notes.append(f"浮动亏损 {pnl:.1f}%")
    return float(_clip(score)), "；".join(notes)


def risk_reasons(
    holding: dict,
    *,
    high_vol: float = HIGH_VOL,
    deep_loss: float = DEEP_LOSS,
) -> list[str]:
    """这只持仓为什么被算作高风险；返回空列表表示不算。"""
    signals = holding.get("signals") or {}
    reasons = []
    pnl = holding.get("pnl_pct")
    if pnl is None and holding.get("cost_price") and holding.get("close"):
        pnl = (holding["close"] / holding["cost_price"] - 1) * 100
    if pnl is not None and pnl <= deep_loss:
        reasons.append(f"浮动亏损 {pnl:.1f}%")
    if "limit_down" in signals:
        reasons.append("当日跌停")
    if "plan_stop_break" in signals:
        reasons.append("跌破止损参考价")
    if holding.get("vol_pct") is not None and holding["vol_pct"] >= high_vol:
        reasons.append(f"年化波动率 {holding['vol_pct']:.0f}%")
    if holding.get("drawdown_pct") is not None and holding["drawdown_pct"] <= -25:
        reasons.append(f"距 60 日高点回撤 {holding['drawdown_pct']:.0f}%")
    if holding.get("grade") == "风险":
        reasons.append("当日技术信号偏空")
    return reasons


def a_share_reverse_repo_window(
    trade_date: date,
    *,
    upcoming_open_dates: list[date] | None = None,
) -> dict[str, Any]:
    """判断当前是否为 A 股国债逆回购（GC001/R-001）高息或节前免息窗口。"""
    days_in_month = calendar.monthrange(trade_date.year, trade_date.month)[1]
    is_month_end = (days_in_month - trade_date.day) <= 3
    is_quarter_end = trade_date.month in (3, 6, 9, 12) and is_month_end

    holiday_t2 = False
    holiday_t1 = False
    holiday_days = 0
    if upcoming_open_dates:
        d1 = upcoming_open_dates[0]
        gap1 = (d1 - trade_date).days
        if gap1 >= 4:
            holiday_t1 = True
            holiday_days = gap1
        if len(upcoming_open_dates) >= 2:
            d2 = upcoming_open_dates[1]
            gap2 = (d2 - d1).days
            if gap2 >= 4:
                holiday_t2 = True
                holiday_days = max(holiday_days, gap2)

    active = holiday_t2 or is_quarter_end or is_month_end or holiday_t1
    if holiday_t2:
        hint = f"今日为法定长假前第 2 个交易日（T-2）：尾盘买入 1 天期国债逆回购（GC001/R-001）可覆盖约 {holiday_days} 天假期计息，资金次一交易日可用。"
        level = "hot"
    elif is_quarter_end:
        hint = "季末资金面窗口：沪深国债逆回购尾盘利率易冲高，闲置现金可优先配置 1–3 天期。"
        level = "warm"
    elif is_month_end:
        hint = "月末资金面窗口：国债逆回购收益率通常优于平时，可关注尾盘闲置现金理财。"
        level = "warm"
    elif holiday_t1:
        hint = "今日为假前最后交易日（T-1），节前买 1 天期已不享假期利息（仅计节后首日 1 天）。"
        level = "info"
    else:
        hint = "常规交易日窗口：若长期留有 ≥30% 现金缓冲，建议在月末/季末及法定节假日前第 2 个交易日重点利用 GC001/R-001 增厚现金收益。"
        level = "normal"

    return {
        "active": active,
        "level": level,
        "holiday_t2": holiday_t2,
        "holiday_t1": holiday_t1,
        "holiday_days": holiday_days,
        "is_month_end": is_month_end,
        "is_quarter_end": is_quarter_end,
        "hint": hint,
    }


REVIEW_4Q_TEMPLATE = {
    "per_trade": [
        "1. 买入理由（结构/资金/基本面核心逻辑是什么？）",
        "2. 卖出理由（严格执行纪律离场，还是受盘中情绪驱动？）",
        "3. 这笔做对了什么（值得固化的优势环节）",
        "4. 最大错误是什么（违背了哪条规则或误判了哪项信号）",
    ],
    "weekly_monthly": [
        "1. 哪些操作模式持续赚钱可以固化成规则？",
        "2. 哪些错误在重复发生，如何从结构上隔离？",
        "3. 本阶段是否严格执行了止损与仓位上限？",
        "4. 下一阶段只专注改进哪一个最致命的弱点？",
    ],
}


def high_correlations(holdings: list[dict], *, high_corr: float = HIGH_CORR) -> list[dict]:
    """两两日收益相关性 ≥ 阈值 的持仓对，重叠交易日不足的不算。"""
    pairs = []
    for left in range(len(holdings)):
        for right in range(left + 1, len(holdings)):
            a, b = holdings[left], holdings[right]
            other = dict(b.get("returns") or [])
            xs, ys = [], []
            for day, ret in (a.get("returns") or []):
                if day in other:
                    xs.append(ret)
                    ys.append(other[day])
            if len(xs) < CORR_MIN_OVERLAP:
                continue
            corr = float(np.corrcoef(xs, ys)[0, 1])
            if not math.isfinite(corr) or corr < high_corr:
                continue
            pairs.append({"left": a["ts_code"], "left_name": a["name"], "right": b["ts_code"], "right_name": b["name"],
                          "correlation": round(corr, 2), "combined_pct": round(a["weight_pct"] + b["weight_pct"], 1)})
    pairs.sort(key=lambda p: -p["correlation"])
    return pairs[:8]


def score(
    holdings: list[dict],
    profile: str,
    cash_amount: float = 0.0,
    *,
    custom_rules: dict[str, Any] | None = None,
) -> dict:
    """给一组持仓打四维评分并复算总分。holdings 里每只需带 close、shares、vol_pct、grade 等事实。"""
    rules = dict(PROFILES[profile])
    if custom_rules:
        rules.update({k: v for k, v in custom_rules.items() if v is not None})
    high_vol = float(rules.get("high_vol_threshold", HIGH_VOL))
    deep_loss = float(rules.get("deep_loss_threshold", DEEP_LOSS))
    high_corr = float(rules.get("high_corr_threshold", HIGH_CORR))
    warnings: list[str] = []
    notes: list[str] = []
    valid = [h for h in holdings if h.get("close") and h.get("shares")]
    valid_ids = {id(h) for h in valid}
    skipped = [{"ts_code": h["ts_code"], "name": h.get("name"), "reason": h.get("error") or "缺少行情或股数"}
               for h in holdings if id(h) not in valid_ids]

    total_assets = cash_amount + sum(h["close"] * h["shares"] for h in valid)
    for h in valid:
        h["market_value"] = round(h["close"] * h["shares"], 2)
        h["weight_pct"] = round(h["market_value"] / total_assets * 100, 2) if total_assets else 0.0
        if h.get("cost_price"):
            h["pnl_pct"] = round((h["close"] / h["cost_price"] - 1) * 100, 2)
        reasons = risk_reasons(h, high_vol=high_vol, deep_loss=deep_loss)
        h["high_risk"] = bool(reasons)
        h["risk_reasons"] = reasons
        h["state_score"], h["state_basis"] = holding_state_score(h)
        if not h.get("rating"):
            notes.append(f"{h['name']} 没有近期 AI 分析，持仓状态按技术面估算")
    valid.sort(key=lambda h: -h["weight_pct"])

    weights = [h["weight_pct"] for h in valid]
    metrics: dict[str, Any] = {
        "holdings": len(valid), "total_assets": round(total_assets, 2), "cash_amount": round(cash_amount, 2),
        "position_pct": round(sum(weights), 2), "cash_pct": round(cash_amount / total_assets * 100, 2) if total_assets else 100.0,
        "max_single_pct": round(max(weights), 2) if weights else 0.0,
        "top3_pct": round(sum(weights[:3]), 2),
        "hhi": round(sum((w / sum(weights)) ** 2 for w in weights) * 10000, 1) if weights and sum(weights) > 0 else 0.0,
        "weighted_vol_pct": None, "stop_risk_pct": 0.0, "stop_coverage_pct": 0.0, "high_risk_pct": 0.0,
        "short_term_pct": 0.0, "ai_coverage_pct": 0.0,
    }
    vol_weight = stop_weight = ai_weight = 0.0
    for h in valid:
        if h.get("vol_pct") is not None:
            vol_weight += h["weight_pct"]
            metrics["weighted_vol_pct"] = (metrics["weighted_vol_pct"] or 0.0) + h["weight_pct"] * h["vol_pct"]
        if h.get("stop_pct") is not None:
            stop_weight += h["weight_pct"]
            metrics["stop_risk_pct"] += h["weight_pct"] * max(0.0, h["stop_pct"]) / 100      # 已跌破止损的，这部分按 0 计
        if h.get("rating") in RATING_SCORES:
            ai_weight += h["weight_pct"]
        if h["high_risk"]:
            metrics["high_risk_pct"] += h["weight_pct"]
        if h.get("short_term"):
            metrics["short_term_pct"] += h["weight_pct"]
    if vol_weight:
        metrics["weighted_vol_pct"] = round(metrics["weighted_vol_pct"] / vol_weight, 1)
    if sum(weights):
        share = sum(weights) / 100
        metrics["stop_coverage_pct"] = round(stop_weight / share, 1)
        metrics["ai_coverage_pct"] = round(ai_weight / share, 1)
    metrics["stop_risk_pct"] = round(metrics["stop_risk_pct"], 2)
    metrics["high_risk_pct"] = round(metrics["high_risk_pct"], 2)
    metrics["short_term_pct"] = round(metrics["short_term_pct"], 2)

    themes: dict[str, dict] = {}
    for h in valid:
        key = h.get("theme") or "行业未知"
        entry = themes.setdefault(key, {"theme": key, "weight_pct": 0.0, "count": 0})
        entry["weight_pct"] = round(entry["weight_pct"] + h["weight_pct"], 2)
        entry["count"] += 1
    metrics["themes"] = sorted(themes.values(), key=lambda t: -t["weight_pct"])
    metrics["high_correlations"] = high_correlations(valid, high_corr=high_corr)
    avg_corr: dict[str, list[float]] = {}
    for pair in metrics["high_correlations"]:
        avg_corr.setdefault(pair["left"], []).append(pair["correlation"])
        avg_corr.setdefault(pair["right"], []).append(pair["correlation"])
    contributions = []
    for h in valid:
        vol = h.get("vol_pct") or 0.0
        corr = max(avg_corr.get(h["ts_code"], [0.0]))
        contributions.append({"ts_code": h["ts_code"], "name": h["name"], "weight_pct": h["weight_pct"],
                              "risk": h["weight_pct"] * vol * (0.7 + 0.3 * corr)})
    total_risk = sum(c["risk"] for c in contributions)
    for c in contributions:
        c["share_pct"] = round(c["risk"] / total_risk * 100, 1) if total_risk else 0.0
        del c["risk"]
    metrics["risk_contributions"] = sorted(contributions, key=lambda c: -c["share_pct"])

    # ── 四个维度
    state = sum(h["state_score"] * h["weight_pct"] for h in valid) / sum(weights) if weights else 50.0
    weighted_vol = metrics["weighted_vol_pct"] or 0.0
    resilience_penalties = [
        min(35, max(0.0, weighted_vol - 40) * 1.1),
        min(20, max(0.0, metrics["stop_risk_pct"] - rules["max_stop_risk"] - 1) * 2),
        min(15, max(0.0, metrics["high_risk_pct"] - rules["max_high_risk"] - 5) * 0.25),
    ]
    if weighted_vol >= 70:
        warnings.append("持仓的加权波动率偏高")
    if metrics["stop_risk_pct"] > rules["max_stop_risk"]:
        warnings.append("组合的止损风险预算偏高")
    if metrics["high_risk_pct"] > rules["max_high_risk"]:
        warnings.append("高风险持仓的仓位偏高")

    diversification_penalties = [min(50, max(0.0, metrics["max_single_pct"] - rules["max_single"] - 5) * 0.8)]
    if metrics["max_single_pct"] > rules["max_single"]:
        warnings.append("单只持仓仓位超过该风格的参考上限")
    if len(valid) >= 4:
        diversification_penalties.append(min(15, max(0.0, metrics["top3_pct"] - rules["max_top3"] - 5) * 0.35))
        if metrics["top3_pct"] > rules["max_top3"]:
            warnings.append("前三大持仓集中度偏高")
    # 持仓只有一两只时额外扣分；单只已经因为仓位上限被扣过分的，不重复扣
    if len(valid) == 1:
        warnings.append("只有一只持仓，没有分散可言")
        if metrics["max_single_pct"] <= rules["max_single"]:
            diversification_penalties.append(30)
    elif len(valid) == 2:
        diversification_penalties.append(15)
    elif len(valid) == 3:
        diversification_penalties.append(5)
    theme_penalty = 0.0
    for theme in metrics["themes"]:
        if theme["count"] < 2 or theme["weight_pct"] <= rules["theme_limit"]:
            continue
        warnings.append(f"「{theme['theme']}」的持仓集中度偏高")
        theme_penalty = max(theme_penalty, min(20, max(0.0, theme["weight_pct"] - rules["theme_limit"] - 5) * 0.6))
    diversification_penalties.append(theme_penalty)
    correlation_penalty = 0.0
    for pair in metrics["high_correlations"]:
        if pair["correlation"] < 0.8 or pair["combined_pct"] < 35:
            continue
        warnings.append(f"{pair['left_name']} 与 {pair['right_name']} 高相关，合计仓位偏高")
        correlation_penalty = max(correlation_penalty, min(15, (pair["correlation"] - 0.8) * 50 + (pair["combined_pct"] - 35) * 0.15))
    diversification_penalties.append(correlation_penalty)

    style_penalties = [min(20, max(0.0, rules["min_cash"] - metrics["cash_pct"] - 3))]
    if metrics["cash_pct"] < rules["min_cash"]:
        warnings.append("现金缓冲低于该风格的参考值")
    style_penalties.append(min(20, max(0.0, metrics["short_term_pct"] - rules["max_short_term"] - 5) * 0.25))
    if metrics["short_term_pct"] > rules["max_short_term"]:
        warnings.append("短线 / 题材仓位超过该风格的偏好")

    scores = {
        "state": _clip(state),
        "resilience": _clip(100 - diminishing(resilience_penalties, 55)),
        "diversification": _clip(100 - diminishing(diversification_penalties, 65)),
        "style": _clip(100 - diminishing(style_penalties, 40)),
    }
    total = sum(scores[key] * SCORE_WEIGHTS[key] for key in SCORE_WEIGHTS)
    capped = metrics["stop_risk_pct"] > rules["max_stop_risk"] * 2 or (weighted_vol >= 80 and metrics["high_risk_pct"] >= 70)
    if capped:
        warnings.append("组合风险处于极端水平，总分被封顶在 50")
    scores["total"] = min(50, _clip(total)) if capped else _clip(total)
    scores["capped"] = capped
    scores["weights"] = SCORE_WEIGHTS

    if metrics["stop_coverage_pct"] < 100:
        notes.append(f"{100 - metrics['stop_coverage_pct']:.1f}% 的仓位没有可用的止损参考价，止损风险只覆盖已知部分")
    if skipped:
        notes.append("有持仓缺少行情或股数，未计入：" + "、".join(f"{s['name'] or s['ts_code']}" for s in skipped))

    # 账户级 15% 回撤停手熔断提醒（基于持仓加权浮亏与重仓回撤，不影响既定评分口径）
    pnl_pairs = [(h["weight_pct"], h["pnl_pct"]) for h in valid if h.get("pnl_pct") is not None]
    w_pnl_sum = sum(w for w, _ in pnl_pairs)
    weighted_pnl = round(sum(w * p for w, p in pnl_pairs) / w_pnl_sum, 2) if w_pnl_sum > 0 else None
    heavy_loss_names = [h["name"] for h in valid if h["weight_pct"] >= 10.0 and (h.get("pnl_pct") is not None and h["pnl_pct"] <= -15.0)]
    drawdown_pause_triggered = (weighted_pnl is not None and weighted_pnl <= -15.0) or bool(heavy_loss_names)
    metrics["weighted_pnl_pct"] = weighted_pnl
    metrics["drawdown_pause_alert"] = {
        "triggered": drawdown_pause_triggered,
        "weighted_pnl_pct": weighted_pnl,
        "heavy_loss_holdings": heavy_loss_names,
        "message": (
            f"触发 15% 回撤停手纪律警戒（持仓加权浮亏 {weighted_pnl if weighted_pnl is not None else '—'}%，重仓深亏：{'、'.join(heavy_loss_names) or '无'}）：建议立即降仓至轻仓防守并停止新开仓，用「4+4 复盘模板」完成纠偏后再恢复。"
            if drawdown_pause_triggered
            else "未触及账户 15% 停手熔断阈值，继续维持单只与组合止损预算纪律。"
        ),
    }
    metrics["review_4q_template"] = REVIEW_4Q_TEMPLATE

    unique_warnings = list(dict.fromkeys(warnings))
    return {
        "profile": profile, "profile_label": rules["label"], "model_version": MODEL_VERSION,
        "holdings": valid, "skipped": skipped, "metrics": metrics, "scores": scores,
        "warnings": unique_warnings, "notes": notes,
    }


def fingerprint(profile: str, holdings: list[dict], cash_amount: float) -> str:
    payload = json.dumps({"profile": profile, "cash": round(cash_amount, 2),
                          "holdings": sorted([h["ts_code"], h.get("shares"), _f(h.get("cost_price"))] for h in holdings)},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()[:16]


def fmt_pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def result_text(result: dict, trade_date: date | None = None) -> str:
    """把巡检结果拼成通知正文。"""
    scores, metrics = result["scores"], result["metrics"]
    lines = [f"【持仓巡检 {trade_date}】" if trade_date else "【持仓巡检】"]
    lines.append(f"风格「{result['profile_label']}」，{metrics['holdings']} 只持仓，仓位 {metrics['position_pct']:.1f}%，"
                 f"现金 {metrics['cash_pct']:.1f}%。")
    detail = "、".join(f"{DIMENSION_LABELS[key]} {scores[key]}" for key in SCORE_WEIGHTS)
    weights_text = " + ".join(f"{DIMENSION_LABELS[key]}×{int(SCORE_WEIGHTS[key] * 100)}%" for key in SCORE_WEIGHTS)
    lines.append(f"四维评分：{detail}，加权总分 {scores['total']}（{weights_text}，总分由程序复算）。")
    lines.append(f"单只最大仓位 {metrics['max_single_pct']:.1f}%，前三大 {metrics['top3_pct']:.1f}%，"
                 f"加权年化波动率 {fmt_pct(metrics['weighted_vol_pct'])}，"
                 f"止损风险预算 {metrics['stop_risk_pct']:.2f}%（{metrics['stop_coverage_pct']:.0f}% 的仓位有止损参考价）。")
    risky = [h for h in result["holdings"] if h["high_risk"]]
    if risky:
        lines.append("高风险持仓：" + "、".join(f"{h['name']}（{'、'.join(h['risk_reasons'])}）" for h in risky) + "。")
    if result["warnings"]:
        lines.append("问题：" + "；".join(result["warnings"]) + "。")
    if result["notes"]:
        lines.append("说明：" + "；".join(result["notes"]) + "。")
    lines.append("评分由程序按固定规则计算，风格参考值是经验值；不构成投资建议。")
    return "\n".join(lines)


# ──────────────────────────────────────────────
# 读库
# ──────────────────────────────────────────────

async def load_holdings(db: AsyncSession, positions: list[dict], trade_date: date) -> list[dict]:
    """给每只持仓补上评分需要的事实：行情、波动率、回撤、当日信号、止损距离、行业、近期评级。"""
    from app.models.market import StockBasic, StockDaily
    from app.models.short_term import StockLimitPool, StockTopList
    from app.services.monitor_engine import _load_bars, event_signals, fired_on_last_bar, grade, latest_analyses, load_support

    codes = [p["ts_code"] for p in positions]
    bars = await _load_bars(db, codes, trade_date)
    analyses = await latest_analyses(db, codes)
    info = {r[0]: (r[1], r[2]) for r in (await db.execute(select(
        StockBasic.ts_code, StockBasic.name, StockBasic.industry).where(StockBasic.ts_code.in_(codes))
    )).all()}
    recent_days = (await db.execute(select(StockDaily.trade_date).where(
        StockDaily.trade_date <= trade_date).distinct().order_by(desc(StockDaily.trade_date)).limit(SHORT_TERM_LOOKBACK)
    )).scalars().all()
    active_codes: set[str] = set()
    if recent_days:
        for model in (StockLimitPool, StockTopList):
            active_codes.update((await db.execute(select(model.ts_code).where(
                model.ts_code.in_(codes), model.trade_date >= recent_days[-1], model.trade_date <= trade_date
            ))).scalars().all())
    pools = {r[0]: (r[1], r[2]) for r in (await db.execute(select(StockLimitPool.ts_code, StockLimitPool.limit_type, StockLimitPool.limit_times)
                                            .where(StockLimitPool.ts_code.in_(codes), StockLimitPool.trade_date == trade_date))).all()}
    top_codes = set((await db.execute(select(StockTopList.ts_code).where(
        StockTopList.ts_code.in_(codes), StockTopList.trade_date == trade_date))).scalars().all())

    support = await load_support(db)          # 与收盘评估同一口径：本地历史否定其方向的信号不计分
    holdings: list[dict] = []
    for position in positions:
        name, industry = info.get(position["ts_code"], (None, None))
        holding = {**position, "name": position.get("name") or name or position["ts_code"], "theme": industry,
                   "signals": {}, "grade": "无信号", "rating": None}
        frame = bars.get(position["ts_code"])
        last = frame.iloc[-1] if frame is not None and len(frame) else None
        close = _f(last["close"]) if last is not None else None
        if last is None or close is None:
            holding["error"] = "本地没有该标的的日线数据"
            holdings.append(holding)
            continue
        holding["close"] = close
        if last["trade_date"] != trade_date:
            holding["stale"] = str(last["trade_date"])
        if len(frame) >= VOL_WINDOW + 1:
            ret = frame["close"].pct_change().dropna().tail(VOL_WINDOW)
            holding["vol_pct"] = round(float(ret.std(ddof=0)) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100, 1)
            holding["returns"] = [(d, round(float(r), 6)) for d, r in zip(frame["trade_date"].iloc[-CORR_WINDOW:], frame["close"].pct_change().iloc[-CORR_WINDOW:]) if r == r]
        if len(frame) >= DRAWDOWN_WINDOW:
            highest = float(frame["high"].tail(DRAWDOWN_WINDOW).max())
            if math.isfinite(highest) and highest > 0:
                holding["drawdown_pct"] = round((close / highest - 1) * 100, 2)
        analysis = analyses.get(position["ts_code"])
        if last["trade_date"] == trade_date:
            holding["signals"] = {key: "触发" for key in sorted(fired_on_last_bar(frame))}
            found, plan = event_signals(position["ts_code"], close, pools.get(position["ts_code"]),
                                        position["ts_code"] in top_codes, analysis, trade_date)
            holding["signals"].update(found)
            if plan:
                holding["stop_pct"] = round((close - plan["stop"]) / close * 100, 2)
        if position["ts_code"] in active_codes:
            holding["short_term"] = True
        if analysis and analysis.get("date") and (trade_date - analysis["date"]).days <= ANALYSIS_MAX_AGE_DAYS:
            holding["rating"] = analysis.get("rating")
            holding["rating_date"] = str(analysis["date"])
        holding["grade"], holding["net"] = grade(holding["signals"], _f(last.get("pct_chg")), support)
        holdings.append(holding)
    return holdings


async def inspect(db: AsyncSession, trade_date: date, profile: str = "balanced", cash_amount: float = 0.0,
                  positions: list[dict] | None = None) -> dict:
    """巡检一组持仓。positions 为空时取监控池里填了股数的持仓。"""
    from app.models.monitor import MonitorItem

    if profile not in PROFILES:
        raise ValueError(f"未知的风格：{profile}，可选 {tuple(PROFILES)}")
    for position in positions or []:
        if not position.get("ts_code") or not position.get("shares") or float(position["shares"]) <= 0:
            raise ValueError("临时试算的持仓需要填写 ts_code 和大于 0 的 shares")
    if positions is None:
        items = (await db.execute(select(MonitorItem).where(
            MonitorItem.kind == "position", MonitorItem.enabled.is_(True), MonitorItem.shares.isnot(None), MonitorItem.shares > 0,
        ).order_by(MonitorItem.sort_order, MonitorItem.id))).scalars().all()
        positions = [{"ts_code": i.ts_code, "name": i.name, "shares": int(i.shares), "cost_price": _f(i.cost_price)} for i in items]
    holdings = await load_holdings(db, positions, trade_date) if positions else []
    custom_rules: dict[str, Any] = {}
    try:
        from app.services.system_rules import load_risk_config

        rcfg = await load_risk_config(db)
        custom_rules.update({
            "high_vol_threshold": float(rcfg["high_vol_threshold"]),
            "high_corr_threshold": float(rcfg["high_corr_threshold"]),
            "deep_loss_threshold": float(rcfg["deep_loss_threshold"]),
        })
        if rcfg.get("default_profile") == profile:
            custom_rules.update({
                "max_single": float(rcfg["max_single_pct"]),
                "max_top3": float(rcfg["max_top3_pct"]),
                "min_cash": float(rcfg["min_cash_pct"]),
                "max_high_risk": float(rcfg["max_high_risk_pct"]),
                "max_stop_risk": float(rcfg["max_stop_risk_pct"]),
                "max_short_term": float(rcfg["max_short_term_pct"]),
                "theme_limit": float(rcfg["theme_limit_pct"]),
            })
    except Exception:
        custom_rules = {}
    result = score(holdings, profile, cash_amount, custom_rules=custom_rules or None)
    try:
        from app.models.market import TradeCalendar

        upcoming = (
            await db.execute(
                select(TradeCalendar.cal_date)
                .where(TradeCalendar.cal_date > trade_date, TradeCalendar.is_open == 1)
                .order_by(TradeCalendar.cal_date.asc())
                .limit(5)
            )
        ).scalars().all()
    except Exception:
        upcoming = []
    result["metrics"]["reverse_repo_window"] = a_share_reverse_repo_window(trade_date, upcoming_open_dates=list(upcoming))
    for holding in result["holdings"]:
        holding.pop("returns", None)          # 对齐用的日收益只用于算相关性，不随结果返回
    result.update({"trade_date": trade_date, "fingerprint": fingerprint(profile, positions, cash_amount), "text": result_text(result, trade_date)})
    return result


async def save_snapshot(db: AsyncSession, result: dict) -> None:
    from app.models.monitor import InspectionSnapshot

    def jsonable(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): jsonable(v) for k, v in value.items() if k != "returns"}
        if isinstance(value, (list, tuple)):
            return [jsonable(v) for v in value]
        if isinstance(value, (date, pd.Timestamp)):
            return str(value)[:10]
        if isinstance(value, (np.floating, np.integer)):
            return value.item()
        return value

    # 存全一份结果所需的字段：读快照时要能原样还原页面与通知正文，不只是分数
    stored = {"holdings": jsonable(result["holdings"]), "metrics": jsonable(result["metrics"]), "scores": jsonable(result["scores"]),
              "warnings": jsonable(result["warnings"]), "notes": jsonable(result.get("notes") or []),
              "skipped": jsonable(result.get("skipped") or [])}
    stmt = insert(InspectionSnapshot).values(
        trade_date=result["trade_date"], profile=result["profile"], fingerprint=result["fingerprint"], **stored,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["trade_date", "fingerprint"],
        set_={key: getattr(stmt.excluded, key) for key in (*stored, "created_at")},
    )
    await db.execute(stmt)
    await db.commit()
