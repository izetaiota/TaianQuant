"""收盘后监控评估：信号库、规则求值、分级结论与信号可靠性统计

泰安量化的行情是收盘后入库的日线，涨跌停与龙虎榜也是盘后榜单，所以这里做的是「收盘后评估」，
不是盘中盯盘：每天数据入库后，对监控池里的每只标的计算当天触发了哪些信号，匹配用户写的规则并落事件，
再把信号按方向和权重汇总成一条带理由的分级结论（机会 / 风险 / 观察）。

信号可靠性用本地历史做统计：某个信号出现后 N 个交易日的上涨比例与中位涨幅，并对比同期全市场基准。
它只回答「这个信号过去灵不灵」，样本少时如实标注；权重是经验值，不是拟合出来的最优参数。
分级结论是程序的汇总，不是买卖建议。
"""
from __future__ import annotations

import json
import logging
import math
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import pandas as pd
import talib
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

MODEL_VERSION = "monitor-v1"
MIN_BARS = 62               # 60 日区间与 MA60 需要的最少日线数
POSITION_WINDOW = 60
RADAR_MIN = 2.0             # 净分达到 ±2 才升为「机会」或「风险」
PLAN_MAX_AGE_DAYS = 30      # AI 分析的价格方案超过这个天数就不再用来比对
ENTRY_NEAR_PCT = 2.0        # 收盘价落在入场参考价 ±2% 以内算「回到入场参考价附近」

# ──────────────────────────────────────────────
# 信号库
# ──────────────────────────────────────────────
# direction：对后市的方向含义（1 偏多、-1 偏空、0 只提供背景）；weight：对分级结论的权重（经验值）。
SIGNALS: dict[str, dict[str, Any]] = {
    "ma5_cross_up_ma20":   {"name": "MA5 上穿 MA20", "group": "均线", "direction": 1, "weight": 1.5, "desc": "短线转强，常见于回调结束"},
    "ma5_cross_down_ma20": {"name": "MA5 下穿 MA20", "group": "均线", "direction": -1, "weight": 1.5, "desc": "短线转弱"},
    "ma20_cross_up_ma60":  {"name": "MA20 上穿 MA60", "group": "均线", "direction": 1, "weight": 2.0, "desc": "中线趋势转多"},
    "ma20_cross_down_ma60": {"name": "MA20 下穿 MA60", "group": "均线", "direction": -1, "weight": 2.0, "desc": "中线趋势转空"},
    "macd_golden":         {"name": "MACD 金叉", "group": "动量", "direction": 1, "weight": 1.5, "desc": "动能由弱转强"},
    "macd_dead":           {"name": "MACD 死叉", "group": "动量", "direction": -1, "weight": 1.5, "desc": "动能由强转弱"},
    "boll_break_upper":    {"name": "收盘突破布林上轨", "group": "动量", "direction": 1, "weight": 1.0, "desc": "波动放大，情绪偏亢奋"},
    "boll_break_lower":    {"name": "收盘跌破布林下轨", "group": "动量", "direction": -1, "weight": 1.0, "desc": "处于超卖边缘"},
    "vol_double":          {"name": "放量（成交量 ≥ 前 5 日均量 2 倍）", "group": "量能", "direction": 0, "weight": 0.5, "desc": "方向随当日涨跌"},
    "vol_shrink":          {"name": "缩量（成交量 ≤ 前 5 日均量一半）", "group": "量能", "direction": -1, "weight": 0.5, "desc": "交投转淡"},
    "new_high_60":         {"name": "收盘创 60 日新高", "group": "位置", "direction": 1, "weight": 1.0, "desc": "突破近 60 日区间上沿"},
    "new_low_60":          {"name": "收盘创 60 日新低", "group": "位置", "direction": -1, "weight": 1.0, "desc": "跌破近 60 日区间下沿"},
    "limit_up":            {"name": "涨停", "group": "涨跌停", "direction": 1, "weight": 2.0, "desc": "收盘封住涨停"},
    "limit_down":          {"name": "跌停", "group": "涨跌停", "direction": -1, "weight": 2.5, "desc": "收盘封住跌停"},
    "limit_broken":        {"name": "炸板", "group": "涨跌停", "direction": -1, "weight": 1.5, "desc": "盘中触及涨停但收盘未封住"},
    "lianban":             {"name": "连板（≥2 板）", "group": "涨跌停", "direction": 1, "weight": 1.0, "desc": "连续第二个及以上涨停"},
    "top_list":            {"name": "龙虎榜上榜", "group": "涨跌停", "direction": 0, "weight": 0.0, "desc": "只说明有异动，不给方向"},
    "plan_stop_break":     {"name": "跌破止损参考价", "group": "分析方案", "direction": -1, "weight": 2.5, "desc": "收盘低于近期 AI 分析方案的止损参考价"},
    "plan_target_hit":     {"name": "到达目标参考价", "group": "分析方案", "direction": 1, "weight": 1.0, "desc": "收盘不低于近期 AI 分析方案的目标参考价"},
    "plan_entry_near":     {"name": "回到入场参考价附近", "group": "分析方案", "direction": 0, "weight": 0.0, "desc": "收盘落在入场参考价 ±2% 以内且未跌破止损"},
    # Sequoia-X 六大量价形态（结合精确涨跌停口径）
    "turtle_breakout":     {"name": "海龟突破", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "阳线突破前 20 日收盘新高且成交额 ≥ 1 亿元"},
    "ma_vol_surge":        {"name": "均线放量", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "MA5 上穿 MA20 且成交量 ≥ 前 20 日均量 1.5 倍"},
    "high_tight_flag":     {"name": "高窄旗形", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "近 40 日大幅拉升后近 10 日窄幅缩量整理"},
    "limit_up_washout":    {"name": "涨停洗盘", "group": "量价形态", "direction": 1, "weight": 1.0, "desc": "昨日涨停后今日放量收阴且守住昨收"},
    "uptrend_limit_down":  {"name": "上升趋势跌停", "group": "量价形态", "direction": -1, "weight": 2.0, "desc": "多头均线趋势中放量跌停，注意风险"},
    "rps_breakout":        {"name": "RPS 突破", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "120 日涨幅居全市场前 10% 且接近区间新高"},
    # 因果价格结构与假动作甄别信号
    "box_breakout_confirmed":  {"name": "箱体真突破（第一买点）", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "放量阳线收上因果阻力上沿且日内收盘强度高"},
    "second_buy_rebreak":      {"name": "回踩再起（第二买点）", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "突破后缩量回踩守住原上沿并放量再越前高"},
    "false_breakout_pullback": {"name": "突破退回区间预警", "group": "量价形态", "direction": -1, "weight": 1.5, "desc": "越过阻力上沿后收盘退回阻力内沿下方"},
    "reclaim_support_strong":  {"name": "破位收复转强", "group": "量价形态", "direction": 1, "weight": 1.5, "desc": "跌穿支撑下沿后放量收复支撑内沿上方"},
    "high_vol_upper_stall":    {"name": "高位放量滞涨/假阴线", "group": "量价形态", "direction": -1, "weight": 1.5, "desc": "高位放量但冲高回落或收出高开假阴线"},
    "weak_rebound_relay":      {"name": "下跌中继弱反抽预警", "group": "量价形态", "direction": -1, "weight": 1.0, "desc": "反弹无量且未过前重要反弹高点后再度走弱"},
    "index_regime_exit":       {"name": "大盘转弱联动退出", "group": "大盘协同", "direction": -1, "weight": 1.5, "desc": "基准指数跌破近 10 日低点，触发双退出前置风控"},
}
BAR_SIGNALS = tuple(key for key, meta in SIGNALS.items() if meta["group"] in ("均线", "动量", "量能", "位置", "量价形态"))
POOL_SIGNALS = ("limit_up", "limit_down", "limit_broken", "lianban", "top_list")
PLAN_SIGNALS = ("plan_stop_break", "plan_target_hit", "plan_entry_near")
PLAN_LABELS = {"plan_stop_break": "止损参考", "plan_target_hit": "目标参考", "plan_entry_near": "入场参考"}

# 带阈值的条件规则：field 取自当日事实值，value 由用户填写
THRESHOLD_RULES: dict[str, dict[str, Any]] = {
    "pct_chg_gte":        {"name": "涨跌幅 ≥ x%", "field": "pct_chg", "op": "gte", "unit": "%"},
    "pct_chg_lte":        {"name": "涨跌幅 ≤ x%", "field": "pct_chg", "op": "lte", "unit": "%"},
    "turnover_gte":       {"name": "换手率 ≥ x%", "field": "turnover", "op": "gte", "unit": "%"},
    "volume_ratio_gte":   {"name": "量比 ≥ x", "field": "volume_ratio", "op": "gte", "unit": ""},
    "amount_gte":         {"name": "成交额 ≥ x 亿元", "field": "amount_yi", "op": "gte", "unit": " 亿元"},
    "close_gte":          {"name": "收盘价 ≥ x", "field": "close", "op": "gte", "unit": ""},
    "close_lte":          {"name": "收盘价 ≤ x", "field": "close", "op": "lte", "unit": ""},
    "position60_gte":     {"name": "处于 60 日区间 ≥ x% 的位置", "field": "position_60", "op": "gte", "unit": "%"},
    "position60_lte":     {"name": "处于 60 日区间 ≤ x% 的位置", "field": "position_60", "op": "lte", "unit": "%"},
}

GRADES = ("机会", "风险", "观察", "无信号")
LEVELS = ("info", "warning", "critical")
LEVEL_LABELS = {"info": "提示", "warning": "提醒", "critical": "重要"}


# ──────────────────────────────────────────────
# 纯计算：指标与信号
# ──────────────────────────────────────────────

def _cross_up(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    out = np.zeros(len(a), dtype=bool)
    if len(a) > 1:
        out[1:] = (a[:-1] <= b[:-1]) & (a[1:] > b[1:])
    return out


def _cross_down(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    out = np.zeros(len(a), dtype=bool)
    if len(a) > 1:
        out[1:] = (a[:-1] >= b[:-1]) & (a[1:] < b[1:])
    return out


def _board_limit_ratio(ts_code: str = "", is_st: bool = False) -> float:
    """按板块返回近似涨跌停阈值（未传入精确涨跌停表时的兜底）。"""
    if is_st:
        return 0.048
    code = str(ts_code or "").upper()
    if code.endswith(".BJ"):
        return 0.295
    if code.startswith(("30", "688", "689")):
        return 0.195
    return 0.095


def abnormal_fluctuation_proximity(closes: np.ndarray, ts_code: str = "", is_st: bool = False) -> dict | None:
    """交易所异常波动接近度（近 3 个交易日累计涨跌幅相对 20%/30%/12% 阈值的占比）。"""
    arr = np.asarray(closes, dtype=np.float64)
    if len(arr) < 4 or not np.isfinite(arr[-1]) or not np.isfinite(arr[-4]) or arr[-4] <= 0:
        return None
    ret_3d_pct = (arr[-1] / arr[-4] - 1.0) * 100.0
    code = str(ts_code or "").upper()
    if is_st:
        threshold = 12.0
    elif code.endswith(".BJ") or code.startswith(("30", "688", "689")):
        threshold = 30.0
    else:
        threshold = 20.0
    prox = round(abs(ret_3d_pct) / threshold * 100.0, 1)
    return {
        "ret_3d_pct": round(float(ret_3d_pct), 2),
        "threshold_pct": threshold,
        "proximity_pct": prox,
        "near_trigger": prox >= 80.0,
    }


def bar_signals(
    close: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    vol: np.ndarray,
    open_: np.ndarray | None = None,
    amount: np.ndarray | None = None,
    *,
    limit_up_mask: np.ndarray | None = None,
    limit_down_mask: np.ndarray | None = None,
    is_st: bool = False,
    ts_code: str = "",
    rps_mask: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """每根日线当天是否触发各技术与量价形态信号（布尔数组）。输入为同一只标的升序的 numpy 数组。

    含 NaN 的比较一律视为不成立，所以均线、60 日区间还没算出来的前几根 K 线不会触发任何信号。
    """
    close, high, low, vol = (np.asarray(x, dtype=np.float64) for x in (close, high, low, vol))
    n = len(close)
    op = np.asarray(open_, dtype=np.float64) if open_ is not None else np.full(n, np.nan)
    amt = np.asarray(amount, dtype=np.float64) if amount is not None else np.full(n, np.nan)

    ma5, ma20, ma60 = talib.MA(close, timeperiod=5), talib.MA(close, timeperiod=20), talib.MA(close, timeperiod=60)
    dif, dea, _ = talib.MACD(close, fastperiod=12, slowperiod=26, signalperiod=9)
    upper, _, lower = talib.BBANDS(close, timeperiod=20, nbdevup=2, nbdevdn=2)

    vol_ma5 = np.full(n, np.nan)                       # 前 5 日均量，不含当日
    vol_ma20 = np.full(n, np.nan)                      # 前 20 日均量，不含当日
    if n > 5:
        cum = np.concatenate([[0.0], np.cumsum(vol)])
        vol_ma5[5:] = (cum[5:n] - cum[:n - 5]) / 5
    if n > 20:
        cum20 = np.concatenate([[0.0], np.cumsum(vol)])
        vol_ma20[20:] = (cum20[20:n] - cum20[:n - 20]) / 20

    high_60, low_60 = np.full(n, np.nan), np.full(n, np.nan)
    if n >= POSITION_WINDOW:
        high_60[POSITION_WINDOW - 1:] = sliding_window_view(high, POSITION_WINDOW).max(axis=1)
        low_60[POSITION_WINDOW - 1:] = sliding_window_view(low, POSITION_WINDOW).min(axis=1)

    prev_close_high_20 = np.full(n, np.nan)
    if n > 20:
        prev_close_high_20[20:] = sliding_window_view(close[:-1], 20).max(axis=1)

    high_40, low_40 = np.full(n, np.nan), np.full(n, np.nan)
    if n >= 40:
        high_40[39:] = sliding_window_view(high, 40).max(axis=1)
        low_40[39:] = sliding_window_view(low, 40).min(axis=1)

    high_10, low_10 = np.full(n, np.nan), np.full(n, np.nan)
    if n >= 10:
        high_10[9:] = sliding_window_view(high, 10).max(axis=1)
        low_10[9:] = sliding_window_view(low, 10).min(axis=1)

    high_120 = np.full(n, np.nan)
    if n >= 120:
        high_120[119:] = sliding_window_view(high, 120).max(axis=1)

    prev_close = np.r_[np.nan, close[:-1]] if n > 0 else np.zeros(0, dtype=np.float64)
    prev_vol = np.r_[np.nan, vol[:-1]] if n > 0 else np.zeros(0, dtype=np.float64)
    prev_ma20 = np.r_[np.nan, ma20[:-1]] if n > 0 else np.zeros(0, dtype=np.float64)
    prev_ma60 = np.r_[np.nan, ma60[:-1]] if n > 0 else np.zeros(0, dtype=np.float64)

    with np.errstate(invalid="ignore", divide="ignore"):
        has_range = high_60 > low_60                  # 区间没有高低差（长期停牌等）时，新高与新低都不成立
        lim_r = _board_limit_ratio(ts_code, is_st)
        inferred_lu = close >= prev_close * (1 + lim_r)
        inferred_ld = close <= prev_close * (1 - lim_r)
        lu_mask = limit_up_mask if limit_up_mask is not None else inferred_lu
        ld_mask = limit_down_mask if limit_down_mask is not None else inferred_ld
        prev_lu = np.r_[False, lu_mask[:-1]] if n > 1 else np.zeros(n, bool)

        # 阳线/阴线判断：未传入 open 时退化为与昨收比较
        is_bull = (close > op) if open_ is not None else (close > prev_close)
        is_bear = (close < op) if open_ is not None else (close < prev_close)
        # 成交额门槛 >= 1 亿元（Tushare StockDaily amount 单位为千元）
        amt_ok = (amt >= 100_000.0) if amount is not None else np.ones(n, dtype=bool)

        ma5_up_20 = _cross_up(ma5, ma20)
        turtle = (close > prev_close_high_20) & is_bull & (close > prev_close) & amt_ok
        ma_vol = ma5_up_20 & (vol >= 1.5 * vol_ma20)
        htf = (
            (high_40 > low_40 * 1.6)
            & (high_10 < low_10 * 1.15)
            & (low_10 >= high_40 * 0.8)
            & (vol <= 0.6 * vol_ma20)
            & (vol > 0)
        )
        lu_washout = prev_lu & is_bear & (vol >= 2.0 * prev_vol) & (prev_vol > 0) & (low >= prev_close)
        up_ld = (prev_ma20 > prev_ma60) & ld_mask & (vol >= 2.0 * vol_ma20)
        if rps_mask is not None:
            rps_hit = np.asarray(rps_mask, dtype=bool) & (close >= 0.9 * high_120)
        else:
            rps_hit = np.zeros(n, dtype=bool)

        # 因果价格结构 6 项演化信号（仅在有足够日线且存在真实日内波幅时计算，保证平稳/停牌序列零误触）
        box_breakout = np.zeros(n, dtype=bool)
        second_buy = np.zeros(n, dtype=bool)
        false_break = np.zeros(n, dtype=bool)
        reclaim_sup = np.zeros(n, dtype=bool)
        high_vol_stall = np.zeros(n, dtype=bool)
        weak_relay = np.zeros(n, dtype=bool)

        if n >= 20:
            from app.services.structure_engine import compute_structure_series

            struct_df = compute_structure_series(pd.DataFrame({
                "open": op if np.isfinite(op).all() else close,
                "high": high,
                "low": low,
                "close": close,
                "vol": vol,
            }))
            ru = struct_df["struct_r_upper"].to_numpy(dtype=np.float64)
            rl = struct_df["struct_r_lower"].to_numpy(dtype=np.float64)
            su = struct_df["struct_s_upper"].to_numpy(dtype=np.float64)
            sl = struct_df["struct_s_lower"].to_numpy(dtype=np.float64)
            rh_imp = struct_df["last_rebound_high"].to_numpy(dtype=np.float64)
            cir = struct_df["close_in_range"].to_numpy(dtype=np.float64)
            gap_fade = struct_df["gap_open_fade"].to_numpy(dtype=np.float64)

            has_hl = np.isfinite(high) & np.isfinite(low) & (high > low + 1e-9)
            pos60 = np.where(has_range, (close - low_60) / (high_60 - low_60) * 100.0, np.nan)
            prev_ru = np.r_[np.nan, ru[:-1]]
            prev_rl = np.r_[np.nan, rl[:-1]]

            box_breakout = (
                has_hl & np.isfinite(ru) & np.isfinite(prev_ru)
                & (prev_close <= prev_ru) & (close > ru)
                & np.isfinite(cir) & (cir >= 70.0)
                & (vol_ma5 > 0) & (vol >= 1.5 * vol_ma5)
            )
            false_break = (
                has_hl & np.isfinite(rl) & np.isfinite(prev_rl)
                & (prev_close >= prev_rl) & (close < rl)
                & (close < prev_close)
            )
            high_vol_stall = (
                has_hl & (vol_ma5 > 0) & (vol >= 1.8 * vol_ma5)
                & np.isfinite(pos60) & (pos60 >= 65.0)
                & ((np.isfinite(cir) & (cir <= 35.0)) | (gap_fade > 0.5))
            )

            # 第 2 买点与破位收复、弱反抽：按前 1..10 根因果窗口检查
            for t in range(10, n):
                if not has_hl[t]:
                    continue
                if np.isfinite(ru[t]) and np.isfinite(rl[t]) and (vol_ma5[t] > 0):
                    prior_c = close[t - 10 : t]
                    prior_ru = ru[t - 10 : t]
                    broke_idx = [k for k in range(len(prior_c) - 1) if np.isfinite(prior_ru[k]) and prior_c[k] > prior_ru[k]]
                    if broke_idx:
                        first_b = broke_idx[0]
                        post_c = prior_c[first_b + 1 :]
                        post_h = high[t - 10 + first_b : t]
                        if len(post_c) >= 1 and np.min(post_c) >= rl[t] and close[t] > np.max(post_h):
                            if np.isfinite(cir[t]) and cir[t] >= 60.0 and vol[t] >= 1.2 * vol_ma5[t]:
                                second_buy[t] = True

                if np.isfinite(su[t]) and np.isfinite(sl[t]) and (vol_ma5[t] > 0):
                    had_break_dn = bool(np.any(close[t - 5 : t] < sl[t]))
                    if had_break_dn and prev_close[t] <= su[t] and close[t] > su[t]:
                        if np.isfinite(cir[t]) and cir[t] >= 65.0 and vol[t] >= 1.2 * vol_ma5[t]:
                            reclaim_sup[t] = True

                if np.isfinite(rh_imp[t]) and (vol_ma5[t] > 0):
                    if close[t] < rh_imp[t] and close[t] < prev_close[t] * 0.99:
                        if prev_close[t] > close[t - 2] and prev_vol[t] < vol_ma5[t]:
                            weak_relay[t] = True

        return {
            "ma5_cross_up_ma20": ma5_up_20,
            "ma5_cross_down_ma20": _cross_down(ma5, ma20),
            "ma20_cross_up_ma60": _cross_up(ma20, ma60),
            "ma20_cross_down_ma60": _cross_down(ma20, ma60),
            "macd_golden": _cross_up(dif, dea),
            "macd_dead": _cross_down(dif, dea),
            "boll_break_upper": np.r_[False, (close[:-1] <= upper[:-1]) & (close[1:] > upper[1:])] if n > 1 else np.zeros(n, bool),
            "boll_break_lower": np.r_[False, (close[:-1] >= lower[:-1]) & (close[1:] < lower[1:])] if n > 1 else np.zeros(n, bool),
            "vol_double": vol >= 2 * vol_ma5,
            "vol_shrink": vol <= 0.5 * vol_ma5,
            "new_high_60": has_range & (close >= high_60 - 1e-9),
            "new_low_60": has_range & (close <= low_60 + 1e-9),
            "turtle_breakout": turtle,
            "ma_vol_surge": ma_vol,
            "high_tight_flag": htf,
            "limit_up_washout": lu_washout,
            "uptrend_limit_down": up_ld,
            "rps_breakout": rps_hit,
            "box_breakout_confirmed": box_breakout,
            "second_buy_rebreak": second_buy,
            "false_breakout_pullback": false_break,
            "reclaim_support_strong": reclaim_sup,
            "high_vol_upper_stall": high_vol_stall,
            "weak_rebound_relay": weak_relay,
        }


def frame_signals(frame: pd.DataFrame, *, rps_mask: np.ndarray | None = None, is_st: bool = False) -> dict[str, np.ndarray]:
    """bar_signals 的 DataFrame 入口；frame 需含 close / high / low / vol 列（升序），可选 open / amount / ts_code。"""
    ts_code = str(frame["ts_code"].iloc[-1]) if "ts_code" in frame.columns and len(frame) else ""
    return bar_signals(
        frame["close"],
        frame["high"],
        frame["low"],
        frame["vol"],
        frame["open"] if "open" in frame.columns else None,
        frame["amount"] if "amount" in frame.columns else None,
        is_st=is_st,
        ts_code=ts_code,
        rps_mask=rps_mask,
    )


def fired_on_last_bar(
    frame: pd.DataFrame,
    *,
    rps_hit_last: bool = False,
    is_st: bool = False,
) -> set[str]:
    """最后一天触发了哪些技术与量价形态信号。"""
    if len(frame) < MIN_BARS:
        return set()
    rps_arr = None
    if rps_hit_last:
        rps_arr = np.zeros(len(frame), dtype=bool)
        rps_arr[-1] = True
    return {key for key, hit in frame_signals(frame, rps_mask=rps_arr, is_st=is_st).items() if bool(hit[-1])}


def _f(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def position_60(frame: pd.DataFrame) -> float | None:
    """最后一天收盘价在近 60 日（含当日）高低区间中的位置，0~100。日线不足或区间没有高低差时返回 None。"""
    if len(frame) < POSITION_WINDOW:
        return None
    high, low, close = (float(x) for x in (frame["high"].tail(POSITION_WINDOW).max(), frame["low"].tail(POSITION_WINDOW).min(), frame["close"].iloc[-1]))
    if not all(math.isfinite(x) for x in (high, low, close)) or high <= low:
        return None
    return round((close - low) / (high - low) * 100, 1)


def plan_signals(close: float | None, plan: dict | None) -> list[str]:
    """把收盘价与近期 AI 分析方案的参考价比对。方案不是有条件方案时不下结论。"""
    if close is None or not plan or not plan.get("has_plan") or plan.get("status") != "conditional":
        return []
    hit = []
    if close < plan["stop"]:
        hit.append("plan_stop_break")
    else:
        if close >= plan["target"]:
            hit.append("plan_target_hit")
        if plan["stop"] < close and abs(close / plan["entry"] - 1) * 100 <= ENTRY_NEAR_PCT:
            hit.append("plan_entry_near")
    return hit


def event_signals(
    ts_code: str, close: float | None, pool_row: tuple | None, on_top_list: bool, analysis: dict | None, trade_date: date,
) -> tuple[dict[str, str], dict | None]:
    """pool_row 是 (limit_type, limit_times)。"""
    """涨跌停、龙虎榜与 AI 分析方案比对这类来自榜单和方案的信号。

    analysis 是 latest_analyses 的一项；第二个返回值是当天仍可用的价格方案（太旧或没有方案时为 None）。
    """
    signals: dict[str, str] = {}
    if pool_row:
        kind, times = pool_row[0], int(pool_row[1] or 1)
        if kind == "U":
            signals["limit_up"] = f"{times} 板"
            if times >= 2:
                signals["lianban"] = f"{times} 连板"
        elif kind == "D":
            signals["limit_down"] = f"{times} 天"
        elif kind == "Z":
            signals["limit_broken"] = "触及涨停后回落"
    if on_top_list:
        signals["top_list"] = "当日上榜"
    usable = bool(analysis) and analysis.get("has_plan") and analysis.get("date") \
        and (trade_date - analysis["date"]).days <= PLAN_MAX_AGE_DAYS
    plan = analysis if usable else None
    for key in plan_signals(close, plan):
        price = {"plan_stop_break": plan["stop"], "plan_target_hit": plan["target"], "plan_entry_near": plan["entry"]}[key]
        signals[key] = f"{PLAN_LABELS[key]} {price:.2f}"
    return signals, plan


def direction_of(key: str, pct_chg: float | None, extra_meta: dict[str, dict[str, Any]] | None = None) -> int:
    """量能信号的方向随当日涨跌；跌停日放量的「放量」不算偏多。"""
    meta = SIGNALS.get(key) or (extra_meta or {}).get(key)
    if not meta:
        return 0
    if key == "vol_double":
        return 0 if not pct_chg else (1 if pct_chg > 0 else -1)
    return int(meta.get("direction", 0))


# 放量上涨与放量下跌在统计里分开看：同是放量，方向相反
VIRTUAL_SIGNALS: dict[str, dict[str, Any]] = {
    "vol_double_up": {"name": "放量上涨", "group": "量能", "direction": 1, "weight": 0.5},
    "vol_double_down": {"name": "放量下跌", "group": "量能", "direction": -1, "weight": 0.5},
}
SUPPORT_MIN_SAMPLES = 100       # 样本达到这个数，才用本地统计判断信号的方向
SUPPORT_MIN_EXCESS = 2.0        # 上涨占比相对基准至少偏离这么多（百分点）才算有倾向
SUPPORT_HORIZON, SUPPORT_DAYS = 5, 250     # 分级时参考的统计口径：出现后 5 个交易日、回看 250 个交易日
CACHE_PREFIX = "monitor:reliability:v1"
CACHE_TTL = 2 * 24 * 3600


def support_key(key: str, pct_chg: float | None) -> str:
    return "vol_double_up" if key == "vol_double" and (pct_chg or 0) > 0 else "vol_double_down" if key == "vol_double" else key


def support_of(stats: dict) -> str:
    """本地统计是否支持一个信号的方向：support / contradict / none（证据不足，或信号本身不带方向）。"""
    if not stats.get("direction") or (stats.get("samples") or 0) < SUPPORT_MIN_SAMPLES or stats.get("excess_win") is None:
        return "none"
    excess = stats["excess_win"]
    if abs(excess) < SUPPORT_MIN_EXCESS:
        return "none"
    return "support" if (excess > 0) == (stats["direction"] > 0) else "contradict"


def support_map(stats: list[dict]) -> dict[str, str]:
    return {item["key"]: support_of(item) for item in stats}


def excluded_signals(signals: dict[str, Any], pct_chg: float | None, support: dict[str, str] | None) -> list[str]:
    """本地历史不支持其方向、因此不计入分级的信号。没有统计数据时为空（全部按通用权重）。"""
    if not support:
        return []
    return [key for key in signals if support.get(support_key(key, pct_chg)) == "contradict"]


def grade(
    signals: dict[str, Any],
    pct_chg: float | None,
    support: dict[str, str] | None = None,
    extra_meta: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, float]:
    """按信号的权重与方向汇总净分：≥ +RADAR_MIN 为机会，≤ -RADAR_MIN 为风险，其余有信号的为观察。

    support 是本地历史对各个信号方向的支持情况；方向被本地统计否定的信号不计分（仍会列在触发的信号里）。
    """
    excluded = set(excluded_signals(signals, pct_chg, support))
    net = sum(
        (SIGNALS.get(key) or (extra_meta or {}).get(key) or {}).get("weight", 1.0)
        * direction_of(key, pct_chg, extra_meta=extra_meta)
        for key in signals if key not in excluded
    )
    net = round(net, 2)
    if not signals:
        return "无信号", net
    if net >= RADAR_MIN:
        return "机会", net
    if net <= -RADAR_MIN:
        return "风险", net
    return "观察", net


def apply_veto_gates(
    verdict: str,
    signals: dict[str, Any],
    *,
    high: float | None = None,
    low: float | None = None,
    space_risk_ratio: float | None = None,
    index_breakdown: bool = False,
) -> tuple[str, list[str]]:
    """一票否决硬闸门：防止加权分凑够即放行低盈亏比、不可成交或大盘破位标的。"""
    if verdict != "机会":
        return verdict, []

    vetoes: list[str] = []
    if space_risk_ratio is not None and space_risk_ratio < 1.2:
        vetoes.append(f"Space/Risk = {space_risk_ratio:.2f} < 1.2（距近道阻力过近）")
    if "limit_up" in signals and high is not None and low is not None and abs(high - low) <= 1e-6:
        vetoes.append("一字涨停且无换手成交机会")
    if index_breakdown and "reclaim_support_strong" not in signals:
        vetoes.append("基准指数失守近 10 日低点，大盘环境暂不支持追多")

    if vetoes:
        return "观察", vetoes
    return verdict, []


def rule_hit(
    signal: str,
    params: dict | None,
    facts: dict[str, Any],
    signals: dict[str, Any],
    extra_meta: dict[str, dict[str, Any]] | None = None,
) -> dict | None:
    """一条规则在某只标的的当日事实上是否命中。数据缺失时不触发。"""
    params = params or {}
    if signal in SIGNALS or (extra_meta and signal in extra_meta):
        if signal not in signals:
            return None
        meta = SIGNALS.get(signal) or (extra_meta or {}).get(signal) or {}
        return {"title": meta.get("name", signal), "value": signals[signal]}
    spec = THRESHOLD_RULES.get(signal)
    if not spec:
        return None
    value = _f(facts.get(spec["field"]))
    threshold = _f(params.get("value"))
    if value is None or threshold is None:
        return None
    hit = value >= threshold if spec["op"] == "gte" else value <= threshold
    if not hit:
        return None
    return {"title": spec["name"].replace("x", f"{threshold:g}"), "value": f"实际 {value:.2f}{spec['unit']}"}


def within_cooldown(last_fired: date | None, trade_date: date, cooldown_days: int | None) -> bool:
    """上一次触发之后是否还在冷却期内（冷却期内同一规则不重复提醒）。

    当日已经触发过的不算冷却：同一天再次评估只是把已有命中再列一遍，落库按「规则 + 交易日 + 标的」去重，不会重复。
    查询更早的交易日时，之后才发生的触发也不影响当时的判断。
    """
    if last_fired is None or last_fired >= trade_date:
        return False
    return (trade_date - last_fired).days < (cooldown_days or 0)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:+.2f}%"


def finding_reasons(finding: dict) -> list[str]:
    """把一只标的的结论拆成几句可读的理由。"""
    names = [(SIGNALS.get(s) or {}).get("name", s) for s in finding["signals"]]
    parts = []
    if names:
        parts.append("触发：" + "、".join(names) + "。")
    if finding.get("structure_state_label"):
        sr_txt = (
            f"，Space/Risk={finding['space_risk_ratio']:.2f}"
            if finding.get("space_risk_ratio") is not None
            else ""
        )
        parts.append(f"走势形态：{finding['structure_state_label']}{sr_txt}。")
    if finding.get("veto_reasons"):
        parts.append("一票否决降级（不凑分）：" + "；".join(finding["veto_reasons"]) + "。")
    if finding.get("excluded"):
        parts.append("其中方向与本地历史不一致、未计入分级：" + "、".join(SIGNALS[s]["name"] for s in finding["excluded"]) + "。")
    parts.append(
        f"收盘 {finding['close']:.2f}（{_pct(finding['pct_chg'])}）"
        + (f"，处于近 60 日区间的 {finding['position_60']:.0f}% 位置" if finding.get("position_60") is not None else "")
        + "。"
    )
    if finding.get("pnl_pct") is not None:
        parts.append(f"持仓浮动盈亏 {_pct(finding['pnl_pct'])}。")
    abn = finding.get("abnormal_info")
    if isinstance(abn, dict) and abn.get("near_trigger"):
        parts.append(
            f"异动接近度 {abn['proximity_pct']:.0f}%（近 3 日累计 {abn['ret_3d_pct']:+.2f}% / 阈值 ±{abn['threshold_pct']:g}%），注意披露异动风险。"
        )
    plan = finding.get("plan")
    if plan:
        parts.append(
            f"{plan['date']} 的 AI 分析方案（{plan.get('rating') or '—'}）：入场参考 {plan['entry']:.2f}，"
            f"止损参考 {plan['stop']:.2f}，目标参考 {plan['target']:.2f}。"
        )
    if finding.get("stale"):
        parts.append(f"最新日线是 {finding['stale']}，评估日没有行情（停牌或数据未同步），结论可能已经过时。")
    return parts


# ──────────────────────────────────────────────
# 读库与当日评估
# ──────────────────────────────────────────────

async def latest_analyses(db: AsyncSession, codes: list[str]) -> dict[str, dict]:
    """每只标的最近一次成功的 AI 分析：评级、结论日期，以及价格方案（没有方案时 has_plan=False）。"""
    from app.models.analysis import AnalysisTask

    rows = (await db.execute(
        select(AnalysisTask).where(
            AnalysisTask.ts_code.in_(codes), AnalysisTask.status == "success", AnalysisTask.result.isnot(None),
        ).order_by(AnalysisTask.id.desc())
    )).scalars().all()
    plans: dict[str, dict] = {}
    for task in rows:
        if task.ts_code in plans:
            continue
        structured = (task.result or {}).get("structured") or {}
        raw = structured.get("price_plan")
        record: dict[str, Any] = {}
        if isinstance(raw, dict):
            try:
                record = {"stop": float(raw["stop"]["price"]), "entry": float(raw["entry"]["price"]),
                          "target": float(raw["target"]["price"]), "reward_risk": raw.get("reward_risk")}
            except (KeyError, TypeError, ValueError):
                record = {}
        finished = task.finished_at or task.created_at
        decision = structured.get("decision") or {}
        plans[task.ts_code] = {
            **record, "has_plan": bool(record), "status": decision.get("status"),
            "rating": decision.get("rating"), "date": finished.date() if finished else None, "task_id": task.id,
        }
    return plans


async def _load_bars(db: AsyncSession, codes: list[str], day: date, lookback: int = 150) -> dict[str, pd.DataFrame]:
    from app.models.market import StockDaily

    rows = (await db.execute(
        select(
            StockDaily.ts_code, StockDaily.trade_date, StockDaily.open, StockDaily.high, StockDaily.low, StockDaily.close,
            StockDaily.vol, StockDaily.amount, StockDaily.pct_chg,
        )
        .where(StockDaily.ts_code.in_(codes), StockDaily.trade_date <= day, StockDaily.trade_date >= day - timedelta(days=500))
        .order_by(StockDaily.ts_code, StockDaily.trade_date)
    )).all()
    frame = pd.DataFrame(rows, columns=["ts_code", "trade_date", "open", "high", "low", "close", "vol", "amount", "pct_chg"])
    out: dict[str, pd.DataFrame] = {}
    if frame.empty:
        return out
    for col in ("open", "high", "low", "close", "vol", "amount", "pct_chg"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    for code, group in frame.groupby("ts_code", sort=False):
        out[code] = group.tail(lookback).reset_index(drop=True)
    return out


async def _market_rps120_cutoff(db: AsyncSession, trade_date: date) -> float | None:
    """计算全市场在 trade_date 当日 120 日涨幅第 90 百分位阈值（不足 50 只返回 None）。"""
    from sqlalchemy import text as sa_text
    from app.models.market import StockDaily

    base_date = (await db.execute(
        select(StockDaily.trade_date)
        .where(StockDaily.trade_date <= trade_date)
        .distinct()
        .order_by(desc(StockDaily.trade_date))
        .offset(120)
        .limit(1)
    )).scalar_one_or_none()
    if base_date is None:
        return None
    row = (await db.execute(sa_text("""
        SELECT COUNT(*) AS cnt,
               PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY (t.close / b.close - 1)) AS cutoff
        FROM stock_daily t
        JOIN stock_daily b ON t.ts_code = b.ts_code
        WHERE t.trade_date = :td AND b.trade_date = :bd AND b.close > 0 AND t.close > 0
    """), {"td": trade_date, "bd": base_date})).mappings().first()
    if not row or (row["cnt"] or 0) < 50 or row["cutoff"] is None:
        return None
    return float(row["cutoff"])


async def evaluate_day(
    db: AsyncSession, trade_date: date, *, items: list | None = None, rules: list | None = None, save: bool = False,
    support: dict[str, str] | None = None,
) -> dict:
    """评估监控池在某一个交易日的情况。save=True 时把规则命中写成事件并更新规则的最近触发日。

    support 为空时从缓存读取本地历史对各信号方向的支持情况（只读缓存，不在这里做统计）。
    """
    from sqlalchemy.dialects.postgresql import insert

    from app.models.market import StockBasic, StockDailyBasic
    from app.models.monitor import MonitorEvent, MonitorItem, MonitorRule
    from app.models.short_term import StockLimitPool, StockTopList
    from app.models.strategy import CustomSignal
    from app.services.custom_signal_service import enrich_bars_dataframe, evaluate_signal_series

    if items is None:
        items = list((await db.execute(
            select(MonitorItem).where(MonitorItem.enabled.is_(True)).order_by(MonitorItem.sort_order, MonitorItem.id)
        )).scalars().all())
    if not items:
        return {"trade_date": trade_date, "findings": [], "events": [], "skipped": "监控池为空"}
    if rules is None:
        rules = list((await db.execute(
            select(MonitorRule).where(MonitorRule.enabled.is_(True)).order_by(MonitorRule.id)
        )).scalars().all())
    custom_sigs = list((await db.execute(
        select(CustomSignal).where(CustomSignal.enabled.is_(True)).order_by(CustomSignal.id)
    )).scalars().all())
    custom_meta = {
        cs.signal_key: {"name": cs.name, "group": "自定义信号", "direction": int(cs.direction or 0), "weight": 1.0}
        for cs in custom_sigs
    }

    codes = [item.ts_code for item in items]
    support = support if support is not None else await load_support(db)
    bars = await _load_bars(db, codes, trade_date)
    basics = {r[0]: r for r in (await db.execute(select(
        StockDailyBasic.ts_code, StockDailyBasic.turnover_rate, StockDailyBasic.volume_ratio, StockDailyBasic.total_mv,
    ).where(StockDailyBasic.ts_code.in_(codes), StockDailyBasic.trade_date == trade_date))).all()}
    pools = {r[0]: (r[1], r[2]) for r in (await db.execute(select(
        StockLimitPool.ts_code, StockLimitPool.limit_type, StockLimitPool.limit_times,
    ).where(StockLimitPool.ts_code.in_(codes), StockLimitPool.trade_date == trade_date))).all()}
    top_codes = set((await db.execute(select(StockTopList.ts_code).where(
        StockTopList.ts_code.in_(codes), StockTopList.trade_date == trade_date
    ))).scalars().all())
    plans = await latest_analyses(db, codes)
    names = dict((await db.execute(select(StockBasic.ts_code, StockBasic.name).where(StockBasic.ts_code.in_(codes)))).all())
    rps_cutoff = await _market_rps120_cutoff(db, trade_date)

    # 检测基准指数（000001.SH / 000300.SH）当日是否失守近 10 个交易日低点
    index_breakdown = False
    try:
        from app.models.market import IndexDaily
        idx_closes = list(reversed((await db.execute(
            select(IndexDaily.close)
            .where(IndexDaily.ts_code == "000001.SH", IndexDaily.trade_date <= trade_date)
            .order_by(desc(IndexDaily.trade_date))
            .limit(11)
        )).scalars().all()))
        if len(idx_closes) >= 11:
            nums = [float(x) for x in idx_closes if x is not None]
            if len(nums) >= 11 and nums[-1] < min(nums[:-1]):
                index_breakdown = True
    except Exception:
        index_breakdown = False

    from app.services.structure_engine import analyze_stock_structure

    findings, events = [], []
    for item in items:
        frame = bars.get(item.ts_code)
        name = item.name or names.get(item.ts_code) or item.ts_code
        if frame is None or len(frame) < 2:
            # 没有行情也要给出形状一致的结论，前端与接口不用区分两种结构
            finding = {
                "ts_code": item.ts_code, "name": name, "kind": item.kind, "grade": "无信号", "net": 0.0, "signals": {},
                "close": None, "pct_chg": None, "position_60": None, "pnl_pct": None, "facts": {}, "plan": None,
                "rule_hits": [], "stale": "无日线数据", "excluded": [],
                "structure_state": None, "structure_state_label": None, "space_risk_ratio": None,
                "max_entry_price": None, "veto_reasons": [],
                "reasons": [f"本地没有 {item.ts_code} 的日线数据，无法评估。"],
            }
            findings.append(finding)
            continue
        last = frame.iloc[-1]
        close = _f(last["close"])
        pct_chg = _f(last.get("pct_chg"))
        facts: dict[str, Any] = {"close": close, "pct_chg": pct_chg}
        basic = basics.get(item.ts_code)
        if basic:
            facts["turnover"], facts["volume_ratio"] = _f(basic[1]), _f(basic[2])
        if _f(last.get("amount")) is not None:
            facts["amount_yi"] = round(_f(last["amount"]) / 1e5, 2)        # 日线成交额单位是千元
        facts["position_60"] = position_60(frame)
        abn_info = abnormal_fluctuation_proximity(
            frame["close"].to_numpy(dtype=np.float64),
            ts_code=item.ts_code,
            is_st=("ST" in str(name).upper()),
        )
        if abn_info:
            facts["abnormal_proximity"] = abn_info["proximity_pct"]

        struct_snap = analyze_stock_structure(frame) if len(frame) >= 15 else {}
        space_risk_val = struct_snap.get("space_risk_ratio") if struct_snap.get("available") else None
        if space_risk_val is not None:
            facts["space_risk_ratio"] = space_risk_val

        signals: dict[str, Any] = {}
        stale = last["trade_date"] != trade_date
        if not stale:
            rps_hit_last = False
            if rps_cutoff is not None and len(frame) >= 121:
                c_base = _f(frame["close"].iloc[-121])
                if close and c_base and c_base > 0:
                    rps_hit_last = (close / c_base - 1.0) >= rps_cutoff
            signals.update({
                key: "触发"
                for key in fired_on_last_bar(
                    frame,
                    rps_hit_last=rps_hit_last,
                    is_st=("ST" in str(name).upper()),
                )
            })
            plan = None
            found, plan = event_signals(item.ts_code, close, pools.get(item.ts_code), item.ts_code in top_codes,
                                        plans.get(item.ts_code), trade_date)
            signals.update(found)
            if item.kind == "position" and index_breakdown and "plan_target_hit" not in signals:
                signals["index_regime_exit"] = "大盘跌破近10日低点"
            if custom_sigs:
                enriched_frame = enrich_bars_dataframe(frame)
                for cs in custom_sigs:
                    if cs.conditions:
                        series_hit = evaluate_signal_series(enriched_frame, cs.conditions, cs.logic or "AND", enriched=True)
                        if len(series_hit) and bool(series_hit.iloc[-1]):
                            signals[cs.signal_key] = "触发"
        else:
            plan = None

        verdict, net = grade(signals, pct_chg, support, extra_meta=custom_meta)
        verdict, veto_reasons = apply_veto_gates(
            verdict,
            signals,
            high=_f(last.get("high")),
            low=_f(last.get("low")),
            space_risk_ratio=space_risk_val,
            index_breakdown=index_breakdown,
        )
        excluded = excluded_signals(signals, pct_chg, support)
        pnl = None
        if item.kind == "position" and _f(item.cost_price) and close:
            pnl = round((close / _f(item.cost_price) - 1) * 100, 2)
        hits = []
        for rule in rules:
            if rule.ts_code and rule.ts_code != item.ts_code:
                continue
            if stale:
                continue
            hit = rule_hit(rule.signal, rule.params, facts, signals, extra_meta=custom_meta)
            if hit and not within_cooldown(rule.last_fired_date, trade_date, rule.cooldown_days):
                hits.append({"rule_id": rule.id, "rule_name": rule.name, "signal": rule.signal, "level": rule.level,
                             "notify": bool(rule.notify), "title": f"{name}：{hit['title']}（{hit['value']}）"})
        finding = {
            "ts_code": item.ts_code, "name": name, "kind": item.kind, "grade": verdict, "net": net, "signals": signals,
            "close": close, "pct_chg": pct_chg, "position_60": facts.get("position_60"), "pnl_pct": pnl,
            "facts": facts, "abnormal_info": abn_info, "plan": plan, "rule_hits": hits,
            "stale": None if not stale else str(last["trade_date"]), "excluded": excluded,
            "structure_state": struct_snap.get("structure_state") if struct_snap.get("available") else None,
            "structure_state_label": struct_snap.get("structure_state_label") if struct_snap.get("available") else None,
            "space_risk_ratio": space_risk_val,
            "max_entry_price": struct_snap.get("max_entry_price") if struct_snap.get("available") else None,
            "veto_reasons": veto_reasons,
        }
        finding["reasons"] = finding_reasons(finding)
        findings.append(finding)
        events.extend({**h, "ts_code": item.ts_code, "name": name} for h in hits)

    if save and events:
        stmt = insert(MonitorEvent).values([
            {"rule_id": e["rule_id"], "trade_date": trade_date, "ts_code": e["ts_code"], "name": e["name"],
             "signal": e["signal"], "level": e["level"], "title": e["title"],
             "detail": {"rule_name": e["rule_name"], "signals": next(f["signals"] for f in findings if f["ts_code"] == e["ts_code"])}}
            for e in events
        ]).on_conflict_do_nothing(index_elements=["rule_id", "trade_date", "ts_code"])
        await db.execute(stmt)
        by_id = {rule.id: rule for rule in rules}
        for e in events:
            rule = by_id.get(e["rule_id"])
            if rule and (not rule.last_fired_date or rule.last_fired_date < trade_date):
                rule.last_fired_date = trade_date
        await db.commit()
    return {"trade_date": trade_date, "findings": findings, "events": events, "skipped": None}


# ──────────────────────────────────────────────
# 通知摘要
# ──────────────────────────────────────────────

def digest_reasons(finding: dict, limit: int = 3) -> str:
    """通知摘要里一只标的的理由：取前 limit 句；持仓的浮动盈亏和“行情过时”的提醒不因截断而丢掉。"""
    reasons = finding["reasons"]
    kept = list(reasons[:limit])
    kept += [part for part in reasons[limit:] if part.startswith(("持仓浮动盈亏", "最新日线是"))]
    return "".join(kept)


def digest_text(trade_date: date, findings: list[dict], events: list[dict], context: str = "") -> str:
    """把评估结果拼成通知正文：风险 → 机会 → 观察 → 规则命中。没有值得说的就不发。"""
    ordered = [f for f in findings if f["grade"] in ("风险", "机会")]
    watched = [f for f in findings if f["grade"] == "观察" and (abs(f["net"]) >= 1 or f["rule_hits"])]
    notable = [h for h in events if h["notify"] and h["level"] in ("warning", "critical")]
    if not ordered and not watched and not notable:
        return ""
    lines = [f"【收盘评估 {trade_date}】"]
    if context:
        lines.append(context)
    for verdict in ("风险", "机会"):
        group = [f for f in ordered if f["grade"] == verdict]
        if group:
            lines.append(f"■ {verdict}（{len(group)}）")
            for f in group:
                lines.append(f"- {f['name']} {f['ts_code']}：净分 {f['net']:+.1f}；" + digest_reasons(f))
    if watched:
        lines.append(f"■ 观察（{len(watched)}）")
        for f in watched:
            lines.append(f"- {f['name']}：净分 {f['net']:+.1f}；" + f["reasons"][0])
    if notable:
        lines.append(f"■ 规则触发（{len(notable)}）")
        for h in notable:
            lines.append(f"- [{LEVEL_LABELS.get(h['level'], h['level'])}] {h['title']}")
    lines.append("分级结论由程序按信号权重汇总，权重是经验值；不构成投资建议。")
    return "\n".join(lines)


async def emotion_context(db: AsyncSession, trade_date: date) -> tuple[str, dict | None]:
    """当日情绪快照的一句话描述，以及相对上一交易日的阶段变化。"""
    from app.models.short_term import MarketEmotionSnapshot

    rows = (await db.execute(
        select(MarketEmotionSnapshot).where(MarketEmotionSnapshot.trade_date <= trade_date)
        .order_by(desc(MarketEmotionSnapshot.trade_date)).limit(2)
    )).scalars().all()
    if not rows:
        return "", None
    row = rows[0]
    context = "" if row.trade_date != trade_date else (
        f"市场环境：情绪 {float(row.emotion_score):.1f}（{row.phase}，置信度 {row.confidence}）。"
    )
    change = None
    if len(rows) == 2 and row.trade_date == trade_date and row.phase != rows[1].phase:
        change = {
            "trade_date": trade_date, "from": rows[1].phase, "to": row.phase,
            "score": float(row.emotion_score), "prev_score": float(rows[1].emotion_score),
            "confidence": row.confidence,
        }
    return context, change


async def run_daily(db: AsyncSession, trade_date: date) -> dict:
    """收盘后的完整流程：评估 → 落事件 → 发监控摘要 → 情绪阶段切换提醒。"""
    from app.services import notify_service

    await ensure_reliability(db)            # 先刷新分级要用的全市场统计（读缓存，没有才计算）
    result = await evaluate_day(db, trade_date, save=True)
    context, change = await emotion_context(db, trade_date)
    notifications: list[dict] = []
    if not result.get("skipped"):
        text = digest_text(trade_date, result["findings"], result["events"], context)
        if text:
            has_urgent = any(
                (f.get("kind") == "position" and f.get("grade") == "风险") for f in result["findings"]
            ) or any(e.get("level") == "critical" for e in result["events"])
            notifications += await notify_service.dispatch(
                db,
                "monitor_digest",
                f"收盘评估 {trade_date}",
                text,
                event_key=f"monitor_digest:{trade_date}",
                urgency="urgent" if has_urgent else "normal",
            )
    if change:
        title = f"市场情绪阶段切换：{change['from']} → {change['to']}"
        text = (f"{trade_date} 情绪总分 {change['score']:.1f}（前一交易日 {change['prev_score']:.1f}），"
                f"阶段由「{change['from']}」变为「{change['to']}」，置信度 {change['confidence']}。\n"
                "阶段由规则模型按当日分数与近几日变化划分，描述的是市场状态，不是对后续走势的预测。")
        notifications += await notify_service.dispatch(
            db, "emotion_phase", title, text, event_key=f"emotion_phase:{trade_date}",
        )
    return {**result, "phase_change": change, "notifications": notifications}


# ──────────────────────────────────────────────
# 信号可靠性（本地历史统计）
# ──────────────────────────────────────────────

MIN_SAMPLES = 30


def _stats(values: pd.Series) -> dict:
    n = int(values.count())
    if n == 0:
        return {"samples": 0, "win_rate": None, "median": None, "mean": None}
    return {"samples": n, "win_rate": round(float((values > 0).mean() * 100), 1),
            "median": round(float(values.median() * 100), 2), "mean": round(float(values.mean() * 100), 2)}


async def signal_reliability(db: AsyncSession, horizon: int = 5, days: int = 120, ts_code: str | None = None) -> dict:
    """统计各信号出现后 h 个交易日的表现，并与同期全部样本对比。

    收益按收盘价计算；本地日线不复权，分红送转附近会有误差。只统计「之后还有 h 个交易日」的那部分日子。
    """
    from app.models.market import StockDaily
    from app.models.short_term import StockLimitPool

    empty = {"horizon": horizon, "days": 0, "stocks": 0, "signals": [], "baseline": None}
    columns = [StockDaily.ts_code, StockDaily.trade_date, StockDaily.open, StockDaily.high, StockDaily.low, StockDaily.close,
               StockDaily.vol, StockDaily.amount, StockDaily.pct_chg]
    # 多取 120 根做均线/RPS120 预热，统计时只看回看窗口内的日子
    span = days + max(MIN_BARS, 121) + horizon
    if ts_code:
        rows = list(reversed((await db.execute(
            select(*columns).where(StockDaily.ts_code == ts_code)
            .order_by(desc(StockDaily.trade_date)).limit(span)
        )).all()))
        dates = sorted({r[1] for r in rows})
    else:
        dates = list(reversed((await db.execute(
            select(StockDaily.trade_date).distinct().order_by(desc(StockDaily.trade_date)).limit(span)
        )).scalars().all()))
        rows = (await db.execute(select(*columns).where(
            StockDaily.trade_date >= dates[0], StockDaily.trade_date <= dates[-1]
        ).order_by(StockDaily.ts_code, StockDaily.trade_date))).all() if dates else []
    if not dates:
        return empty
    window_start = dates[max(0, len(dates) - days)]

    frame = pd.DataFrame(rows, columns=["ts_code", "trade_date", "open", "high", "low", "close", "vol", "amount", "pct_chg"])
    if frame.empty:
        return empty
    arrays = {name: pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype=np.float64)
              for name in ("open", "close", "high", "low", "vol", "amount", "pct_chg")}
    codes, dates = frame["ts_code"].to_numpy(), frame["trade_date"].to_numpy()

    # 按标的切成连续的段逐段计算（SQL 已按 ts_code、trade_date 排序），避免逐只构造 DataFrame 的开销
    bounds = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1], True])
    chunks: list[dict[str, np.ndarray]] = []
    for index in range(len(bounds) - 1):
        start, end = bounds[index], bounds[index + 1]
        seg_len = end - start
        if seg_len < MIN_BARS + horizon:
            continue
        c_seg = arrays["close"][start:end]
        ret120 = np.full(seg_len, np.nan)
        if seg_len > 120:
            with np.errstate(invalid="ignore", divide="ignore"):
                ret120[120:] = c_seg[120:] / c_seg[:-120] - 1.0
        signals = bar_signals(
            c_seg,
            arrays["high"][start:end],
            arrays["low"][start:end],
            arrays["vol"][start:end],
            arrays["open"][start:end],
            arrays["amount"][start:end],
            ts_code=str(codes[start]),
        )
        pct = arrays["pct_chg"][start:end]
        with np.errstate(invalid="ignore"):
            signals["vol_double_up"] = signals["vol_double"] & (pct > 0)
            signals["vol_double_down"] = signals["vol_double"] & (pct < 0)
        fwd = np.full(seg_len, np.nan)
        fwd[:-horizon] = c_seg[horizon:] / c_seg[:-horizon] - 1
        high_120 = np.full(seg_len, np.nan)
        if seg_len >= 120:
            high_120[119:] = sliding_window_view(arrays["high"][start:end], 120).max(axis=1)
        chunks.append({
            "ts_code": codes[start:end],
            "trade_date": dates[start:end],
            "fwd": fwd,
            "ret120": ret120,
            "near_high_120": np.where(np.isfinite(high_120), c_seg >= 0.9 * high_120, False),
            **signals,
        })
    if not chunks:
        return {**empty, "note": f"本地日线不足 {MIN_BARS + horizon} 根，无法统计"}
    table = pd.DataFrame({key: np.concatenate([chunk[key] for chunk in chunks]) for key in chunks[0]})
    table = table[table["trade_date"] >= window_start].copy()
    if not ts_code and len(table):
        rps_rank = table.groupby("trade_date")["ret120"].rank(pct=True)
        table["rps_breakout"] = (rps_rank >= 0.90) & table["near_high_120"]
    table.drop(columns=["ret120", "near_high_120"], inplace=True, errors="ignore")

    pool_rows = (await db.execute(select(
        StockLimitPool.ts_code, StockLimitPool.trade_date, StockLimitPool.limit_type, StockLimitPool.limit_times,
    ).where(StockLimitPool.trade_date >= table["trade_date"].min(), StockLimitPool.trade_date <= table["trade_date"].max(),
            (StockLimitPool.ts_code == ts_code) if ts_code else StockLimitPool.ts_code.isnot(None)))).all()
    if pool_rows:
        pool = pd.DataFrame([{
            "ts_code": r[0], "trade_date": r[1], "limit_up": r[2] == "U", "limit_down": r[2] == "D",
            "limit_broken": r[2] == "Z", "lianban": r[2] == "U" and int(r[3] or 1) >= 2,
        } for r in pool_rows])
        table = table.merge(pool, how="left", on=["ts_code", "trade_date"])
    for key in POOL_SIGNALS:
        table[key] = table[key].eq(True).to_numpy() if key in table.columns else False   # 没上榜的日子为 NaN，按 False 处理

    fwd = table["fwd"]
    baseline = _stats(fwd)
    signals = []
    catalog = {**SIGNALS, **VIRTUAL_SIGNALS}
    for key in (*BAR_SIGNALS, *VIRTUAL_SIGNALS, "limit_up", "limit_down", "limit_broken", "lianban"):
        stats = _stats(fwd[table[key]])
        if stats["samples"] == 0:
            continue
        signals.append({
            "key": key, "name": catalog[key]["name"], "group": catalog[key]["group"],
            "direction": catalog[key]["direction"], "weight": catalog[key]["weight"],
            **stats,
            "excess_win": round(stats["win_rate"] - baseline["win_rate"], 1),
            "excess_median": round(stats["median"] - baseline["median"], 2),
            "enough_samples": stats["samples"] >= MIN_SAMPLES,
        })
    for item in signals:
        item["support"] = support_of(item)
    signals.sort(key=lambda s: -s["samples"])
    evaluable = table.loc[fwd.notna(), "trade_date"].nunique()
    return {
        "horizon": horizon, "start_date": str(table["trade_date"].min()), "end_date": str(table["trade_date"].max()),
        "days": int(evaluable), "stocks": int(table["ts_code"].nunique()), "baseline": baseline, "signals": signals,
        "note": (f"每个信号只统计出现后还有 {horizon} 个交易日可验证的日子，共 {int(evaluable)} 个交易日；"
                 f"样本少于 {MIN_SAMPLES} 的命中率波动很大，仅供参考。收益按收盘价计算，日线不复权。"
                 f"样本不少于 {SUPPORT_MIN_SAMPLES} 且上涨占比偏离基准超过 {SUPPORT_MIN_EXCESS:g} 个百分点时，"
                 "认为本地历史支持或否定该信号的方向；被否定的信号不计入收盘评估的分级结论。"),
    }


# ──────────────────────────────────────────────
# 统计结果的缓存
# ──────────────────────────────────────────────

def _cache_key(horizon: int, days: int, latest: date) -> str:
    """缓存按「统计截止的交易日 + 口径」区分，新交易日的数据入库后自然换成另一份。"""
    return f"{CACHE_PREFIX}:{horizon}:{days}:{latest}"


@asynccontextmanager
async def _redis():
    """一次性的 Redis 连接，用完即关。

    不复用项目里的全局连接池：Celery 任务每次执行都会新建事件循环，池里的连接还绑在上一个（已关闭的）循环上，
    再用就会报 attached to a different loop。这份缓存一天只读写几次，单独建连的代价可以忽略。
    """
    import redis.asyncio as aioredis

    from app.core.config import settings

    client = aioredis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


async def _latest_trade_date(db: AsyncSession) -> date | None:
    from app.models.market import StockDaily

    return (await db.execute(select(StockDaily.trade_date).order_by(desc(StockDaily.trade_date)).limit(1))).scalar()


async def cached_reliability(db: AsyncSession, horizon: int, days: int, latest: date | None = None) -> dict | None:
    """读取缓存的全市场统计；缓存不存在或 Redis 不可用时返回 None，调用方退回自己计算。"""
    latest = latest or await _latest_trade_date(db)
    if latest is None:
        return None
    try:
        async with _redis() as redis:
            raw = await redis.get(_cache_key(horizon, days, latest))
    except Exception as exc:          # Redis 不可用不应影响评估
        logger.warning("[monitor] 读取统计缓存失败：%s", exc)
        return None
    return json.loads(raw) if raw else None


async def remember_reliability(db: AsyncSession, horizon: int, days: int, result: dict) -> None:
    """把一份全市场统计写进缓存（按它统计截止的交易日）。只用于接口里用户自己选的口径。"""
    if not result.get("stocks"):
        return
    try:
        async with _redis() as redis:
            await redis.set(_cache_key(horizon, days, date.fromisoformat(result["end_date"])),
                            json.dumps(result, ensure_ascii=False), ex=CACHE_TTL)
    except Exception as exc:
        logger.warning("[monitor] 写入统计缓存失败：%s", exc)


async def ensure_reliability(db: AsyncSession) -> dict | None:
    """确保分级要用的那份全市场统计在缓存里，没有就算一次。算不出来时返回 None，分级退回通用权重。"""
    try:
        cached = await cached_reliability(db, SUPPORT_HORIZON, SUPPORT_DAYS)
        if cached is not None:
            return cached
        result = await signal_reliability(db, horizon=SUPPORT_HORIZON, days=SUPPORT_DAYS)
        await remember_reliability(db, SUPPORT_HORIZON, SUPPORT_DAYS, result)
        return result
    except Exception as exc:
        logger.warning("[monitor] 全市场信号统计失败，分级退回通用权重：%s", exc)
        return None


async def load_support(db: AsyncSession) -> dict[str, str]:
    """分级时用的「信号 → 本地历史是否支持其方向」映射。只读缓存；读不到时为空，按通用权重分级。"""
    result = await cached_reliability(db, SUPPORT_HORIZON, SUPPORT_DAYS)
    return support_map(result["signals"]) if result else {}
