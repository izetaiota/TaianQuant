"""统一自定义信号引擎（字段 + 运算符 + 阈值/参照字段）

选股器、回测引擎、收盘监控评估共用一套白名单字段、运算符和求值逻辑：
- 只允许引用白名单字段与白名单运算符，不做任意代码 eval/exec；
- 支持数值阈值（如 close >= 10, rsi14 < 30）与同帧字段对比（如 close > ma20, ma5 cross_up ma20）；
- 支持 N 日偏移（offset_days: 0..20，如 昨日成交量）。
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
import talib

from app.services.alpha_factors import ALPHA_FACTOR_META, compute_alpha_factors_df
from app.services.indicator_service import compute_extended_indicators
from app.services.structure_engine import _extract_pivots, compute_structure_series

# 白名单字段元信息：scopes 表示可用于哪些消费方（bars=回测/监控日线帧，screener=全市场SQL选股）
SIGNAL_FIELDS: dict[str, dict[str, Any]] = {
    "open":         {"label": "开盘价", "group": "行情", "scopes": ("bars", "screener"), "sql": "d.open"},
    "high":         {"label": "最高价", "group": "行情", "scopes": ("bars", "screener"), "sql": "d.high"},
    "low":          {"label": "最低价", "group": "行情", "scopes": ("bars", "screener"), "sql": "d.low"},
    "close":        {"label": "收盘价", "group": "行情", "scopes": ("bars", "screener"), "sql": "d.close"},
    "pct_chg":      {"label": "涨跌幅(%)", "group": "行情", "scopes": ("bars", "screener"), "sql": "d.pct_chg"},
    "vol":          {"label": "成交量(手)", "group": "量能", "scopes": ("bars", "screener"), "sql": "d.vol"},
    "amount":       {"label": "成交额(千元)", "group": "量能", "scopes": ("bars", "screener"), "sql": "d.amount"},
    "amount_yi":    {"label": "成交额(亿元)", "group": "量能", "scopes": ("bars", "screener"), "sql": "(d.amount / 100000.0)"},
    "ma5":          {"label": "MA5", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ma5"},
    "ma10":         {"label": "MA10", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ma10"},
    "ma20":         {"label": "MA20", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ma20"},
    "ma60":         {"label": "MA60", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ma60"},
    "ema12":        {"label": "EMA12", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ema12"},
    "ema26":        {"label": "EMA26", "group": "均线", "scopes": ("bars", "screener"), "sql": "ind.ema26"},
    "ema55":        {"label": "EMA55", "group": "均线", "scopes": ("bars",)},
    "ema144":       {"label": "EMA144", "group": "均线", "scopes": ("bars",)},
    "ma_bull_fan":  {"label": "均线多头排列(5>20>60)", "group": "均线", "scopes": ("bars",)},
    "adx14":        {"label": "ADX14(趋势强度)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.adx14"},
    "dmi_pdi":      {"label": "DMI +DI(14)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.dmi_pdi"},
    "dmi_mdi":      {"label": "DMI -DI(14)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.dmi_mdi"},
    "cci14":        {"label": "CCI14(顺势指标)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.cci14"},
    "wr14":         {"label": "WR14(威廉指标 0~100)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.wr14"},
    "bias6":        {"label": "BIAS6(6日乖离%)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.bias6"},
    "bias12":       {"label": "BIAS12(12日乖离%)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.bias12"},
    "bias24":       {"label": "BIAS24(24日乖离%)", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.bias24"},
    "psy12":        {"label": "PSY12(心理线%)", "group": "情绪", "scopes": ("bars", "screener"), "sql": "ind.psy12"},
    "supertrend":     {"label": "SuperTrend 轨线", "group": "通道", "scopes": ("bars", "screener"), "sql": "ind.supertrend"},
    "supertrend_dir": {"label": "SuperTrend 方向(+1/-1)", "group": "通道", "scopes": ("bars", "screener"), "sql": "ind.supertrend_dir"},
    "macd_dif":     {"label": "MACD DIF", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.macd_dif"},
    "macd_dea":     {"label": "MACD DEA", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.macd_dea"},
    "macd_bar":     {"label": "MACD 柱", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.macd_bar"},
    "rsi6":         {"label": "RSI6", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.rsi6"},
    "rsi14":        {"label": "RSI14", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.rsi14"},
    "boll_upper":   {"label": "布林上轨", "group": "通道", "scopes": ("bars", "screener"), "sql": "ind.boll_upper"},
    "boll_mid":     {"label": "布林中轨", "group": "通道", "scopes": ("bars", "screener"), "sql": "ind.boll_mid"},
    "boll_lower":            {"label": "布林下轨", "group": "通道", "scopes": ("bars", "screener"), "sql": "ind.boll_lower"},
    "boll_width_pct":        {"label": "布林带宽(%)", "group": "通道", "scopes": ("bars",)},
    "boll_width_120_pctile": {"label": "布林带宽120日分位(%)", "group": "通道", "scopes": ("bars",)},
    "donchian_high_20":      {"label": "唐奇安20日上轨", "group": "通道", "scopes": ("bars",)},
    "donchian_low_10":       {"label": "唐奇安10日下轨", "group": "通道", "scopes": ("bars",)},
    "donchian_low_20":       {"label": "唐奇安20日下轨", "group": "通道", "scopes": ("bars",)},
    "atr_expand_pct":        {"label": "ATR较20日均跳升(%)", "group": "波动", "scopes": ("bars",)},
    "kdj_k":        {"label": "KDJ K", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.kdj_k"},
    "kdj_d":        {"label": "KDJ D", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.kdj_d"},
    "kdj_j":        {"label": "KDJ J", "group": "动量", "scopes": ("bars", "screener"), "sql": "ind.kdj_j"},
    "atr14":        {"label": "ATR14", "group": "波动", "scopes": ("bars", "screener"), "sql": "ind.atr14"},
    "obv":          {"label": "OBV", "group": "量能", "scopes": ("bars", "screener"), "sql": "ind.obv"},
    "vol_ma5":      {"label": "5日均量", "group": "量能", "scopes": ("bars",)},
    "vol_ma20":     {"label": "20日均量", "group": "量能", "scopes": ("bars",)},
    "vol_ratio_5":  {"label": "量比(vs前5日均量)", "group": "量能", "scopes": ("bars",)},
    "vol_ratio_20": {"label": "量比(vs前20日均量)", "group": "量能", "scopes": ("bars",)},
    "high_20":      {"label": "近20日最高", "group": "位置", "scopes": ("bars",)},
    "low_20":       {"label": "近20日最低", "group": "位置", "scopes": ("bars",)},
    "high_60":          {"label": "近60日最高", "group": "位置", "scopes": ("bars",)},
    "low_60":           {"label": "近60日最低", "group": "位置", "scopes": ("bars",)},
    "position_60":      {"label": "60日区间位置(%)", "group": "位置", "scopes": ("bars",)},
    "high_120":         {"label": "近120日最高", "group": "位置", "scopes": ("bars",)},
    "high_250":         {"label": "近250日最高", "group": "位置", "scopes": ("bars",)},
    "close_in_range":   {"label": "日内收盘强度(%)", "group": "结构", "scopes": ("bars",)},
    "body_pct":         {"label": "实体涨跌幅(%)", "group": "结构", "scopes": ("bars",)},
    "up_shadow_pct":    {"label": "上影占比(%)", "group": "结构", "scopes": ("bars",)},
    "gap_open_fade":    {"label": "高开假阴线标记", "group": "结构", "scopes": ("bars",)},
    "up_gap_lower":     {"label": "未补向上跳空下沿", "group": "结构", "scopes": ("bars",)},
    "up_gap_hold":      {"label": "向上跳空回踩不破", "group": "结构", "scopes": ("bars",)},
    "macd_bull_div":    {"label": "MACD底背离", "group": "动量", "scopes": ("bars",)},
    "rsi_bull_div":     {"label": "RSI14底背离", "group": "动量", "scopes": ("bars",)},
    "struct_r_upper":   {"label": "因果阻力上沿", "group": "结构", "scopes": ("bars",)},
    "struct_r_lower":   {"label": "因果阻力内沿", "group": "结构", "scopes": ("bars",)},
    "struct_s_upper":   {"label": "因果支撑内沿", "group": "结构", "scopes": ("bars",)},
    "struct_s_lower":   {"label": "因果支撑下沿", "group": "结构", "scopes": ("bars",)},
    "space_risk_ratio": {"label": "空间风险比", "group": "结构", "scopes": ("bars",)},
    "cyq_benefit_part": {"label": "CYQ获利盘比例(%)", "group": "筹码", "scopes": ("bars",)},
    "cyq_conc_90":      {"label": "CYQ 90%集中度(%)", "group": "筹码", "scopes": ("bars",)},
    "pe_ttm":       {"label": "市盈率 TTM", "group": "估值", "scopes": ("screener",), "sql": "b.pe_ttm"},
    "pb":           {"label": "市净率 PB", "group": "估值", "scopes": ("screener",), "sql": "b.pb"},
    "ps_ttm":       {"label": "市销率 PS", "group": "估值", "scopes": ("screener",), "sql": "b.ps_ttm"},
    "turnover_rate": {"label": "换手率(%)", "group": "量能", "scopes": ("screener",), "sql": "b.turnover_rate"},
    "volume_ratio": {"label": "当日量比", "group": "量能", "scopes": ("screener",), "sql": "b.volume_ratio"},
    "total_mv":     {"label": "总市值(万元)", "group": "估值", "scopes": ("screener",), "sql": "b.total_mv"},
    "circ_mv":      {"label": "流通市值(万元)", "group": "估值", "scopes": ("screener",), "sql": "b.circ_mv"},
}

for _af in ALPHA_FACTOR_META:
    SIGNAL_FIELDS[_af["key"]] = {
        "label": _af["label"],
        "group": _af["source"],
        "scopes": ("bars",),
    }

SIGNAL_OPS: dict[str, str] = {
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
    "eq": "=",
    "ne": "!=",
    "cross_up": "上穿",
    "cross_down": "下穿",
}

SQL_BIN_OPS: dict[str, str] = {
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
    "eq": "=",
    "ne": "!=",
}


def slugify_signal_key(name: str) -> str:
    ascii_part = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if ascii_part:
        return f"custom_{ascii_part[:48]}"
    return f"custom_{abs(hash(name)) % 10_000_000}"


def validate_conditions(conditions: list[dict[str, Any]], *, allow_empty: bool = False) -> list[dict[str, Any]]:
    """校验并规范化自定义信号条件列表。"""
    if not isinstance(conditions, list) or (not allow_empty and len(conditions) == 0):
        raise ValueError("conditions 必须为非空条件列表")

    cleaned: list[dict[str, Any]] = []
    for idx, raw in enumerate(conditions):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {idx + 1} 条条件格式无效")
        field = str(raw.get("field") or "").strip()
        op = str(raw.get("op") or "").strip()
        if field not in SIGNAL_FIELDS:
            raise ValueError(f"不支持的字段：{field}")
        if op not in SIGNAL_OPS:
            raise ValueError(f"不支持的运算符：{op}")

        offset_days = int(raw.get("offset_days") or 0)
        if offset_days < 0 or offset_days > 20:
            raise ValueError("offset_days 须在 0~20 之间")

        right_field = str(raw.get("right_field") or "").strip() or None
        value = raw.get("value")
        if right_field:
            if right_field not in SIGNAL_FIELDS:
                raise ValueError(f"不支持的参照字段：{right_field}")
            norm_val = None
        else:
            try:
                norm_val = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"第 {idx + 1} 条条件缺少合法数值阈值或参照字段") from None
            if not math.isfinite(norm_val):
                raise ValueError(f"第 {idx + 1} 条条件阈值须为有限数字")

        cleaned.append({
            "field": field,
            "op": op,
            "value": norm_val,
            "right_field": right_field,
            "offset_days": offset_days,
        })
    return cleaned


def _compute_causal_up_gaps(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """逐日因果跟踪未回补向上跳空缺口支撑下沿与回踩不破标记（零未来函数）。"""
    n = len(close)
    up_gap_lower = np.full(n, np.nan)
    up_gap_hold = np.zeros(n, dtype=np.float64)
    active_gaps: list[dict[str, float | int]] = []

    for i in range(n):
        hi, lo, cl = high[i], low[i], close[i]
        if not (np.isfinite(hi) and np.isfinite(lo) and np.isfinite(cl)):
            continue

        entering_lower = float(active_gaps[-1]["lower"]) if active_gaps else np.nan
        for g in reversed(active_gaps):
            start_idx = int(g["start_idx"])
            if start_idx < i <= start_idx + 30:
                if lo > float(g["lower"]) and cl > float(g["lower"]) and lo <= float(g["upper"]) * 1.02:
                    up_gap_hold[i] = 1.0
                    break

        kept: list[dict[str, float | int]] = []
        for g in active_gaps:
            if lo > float(g["lower"]):
                kept.append({
                    "lower": float(g["lower"]),
                    "upper": min(float(g["upper"]), float(lo)),
                    "start_idx": int(g["start_idx"]),
                })
        active_gaps = kept

        if i >= 1 and np.isfinite(high[i - 1]) and lo > float(high[i - 1]):
            active_gaps.append({
                "lower": float(high[i - 1]),
                "upper": float(lo),
                "start_idx": i,
            })
            if len(active_gaps) > 20:
                active_gaps = active_gaps[-20:]

        if active_gaps:
            up_gap_lower[i] = float(active_gaps[-1]["lower"])
        elif np.isfinite(entering_lower):
            # 当日跌破缺口时仍保留该bar缺口下沿，使 close < up_gap_lower 离场条件可在破位当根触发
            up_gap_lower[i] = entering_lower

    return up_gap_lower, up_gap_hold


def _compute_causal_bull_divergence(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    macd_bar: np.ndarray,
    rsi14: np.ndarray,
    *,
    left: int = 3,
    right: int = 2,
) -> tuple[np.ndarray, np.ndarray]:
    """逐日因果识别 MACD 柱与 RSI14 底背离（确认分形仅消费 idx <= i - right，零未来函数）。"""
    n = len(close)
    macd_div = np.zeros(n, dtype=np.float64)
    rsi_div = np.zeros(n, dtype=np.float64)
    _, all_p_lows = _extract_pivots(high, low, left=left, right=right)
    if len(all_p_lows) < 2:
        return macd_div, rsi_div

    pl_cursor = 0
    conf_lows: list[int] = []
    for i in range(n):
        cutoff = i - right
        while pl_cursor < len(all_p_lows) and all_p_lows[pl_cursor] <= cutoff:
            conf_lows.append(all_p_lows[pl_cursor])
            pl_cursor += 1
        if len(conf_lows) < 2 or not np.isfinite(close[i]):
            continue

        for l2 in reversed(conf_lows):
            if l2 < i - 5:
                break
            if float(np.nanmin(low[l2 : i + 1])) < float(low[l2]) or close[i] <= float(low[l2]):
                continue
            m2_win = macd_bar[max(0, l2 - 1) : l2 + 2]
            r2_win = rsi14[max(0, l2 - 1) : l2 + 2]
            m2 = float(np.nanmin(m2_win)) if np.isfinite(m2_win).any() else np.nan
            r2 = float(np.nanmin(r2_win)) if np.isfinite(r2_win).any() else np.nan

            for l1 in reversed(conf_lows):
                if l1 > l2 - 5:
                    continue
                if l1 < l2 - 60:
                    break
                if float(low[l2]) >= float(low[l1]):
                    continue
                m1_win = macd_bar[max(0, l1 - 1) : l1 + 2]
                r1_win = rsi14[max(0, l1 - 1) : l1 + 2]
                m1 = float(np.nanmin(m1_win)) if np.isfinite(m1_win).any() else np.nan
                r1 = float(np.nanmin(r1_win)) if np.isfinite(r1_win).any() else np.nan

                if (
                    np.isfinite(m1)
                    and np.isfinite(m2)
                    and np.isfinite(macd_bar[i])
                    and m1 < 0.0
                    and m2 > m1
                    and float(macd_bar[i]) > m2
                ):
                    macd_div[i] = 1.0
                if (
                    np.isfinite(r1)
                    and np.isfinite(r2)
                    and np.isfinite(rsi14[i])
                    and r1 < 45.0
                    and r2 > r1 + 1.0
                    and float(rsi14[i]) > r2
                ):
                    rsi_div[i] = 1.0
            if macd_div[i] > 0.5 and rsi_div[i] > 0.5:
                break

    return macd_div, rsi_div


def enrich_bars_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """为日线行情 DataFrame 补齐自定义信号所需全部技术指标与派生列（无前视偏差）。"""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()

    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce").to_numpy(dtype=np.float64)
    high = pd.to_numeric(out["high"], errors="coerce").to_numpy(dtype=np.float64) if "high" in out.columns else close
    low = pd.to_numeric(out["low"], errors="coerce").to_numpy(dtype=np.float64) if "low" in out.columns else close
    vol = pd.to_numeric(out["vol"], errors="coerce").to_numpy(dtype=np.float64) if "vol" in out.columns else np.zeros_like(close)

    if "pct_chg" not in out.columns:
        out["pct_chg"] = pd.Series(close, index=out.index).pct_change() * 100.0
    if "amount" in out.columns and "amount_yi" not in out.columns:
        out["amount_yi"] = pd.to_numeric(out["amount"], errors="coerce") / 100000.0
    elif "amount_yi" not in out.columns:
        out["amount_yi"] = np.nan

    for p in (5, 10, 20, 60):
        col = f"ma{p}"
        if col not in out.columns:
            out[col] = talib.MA(close, timeperiod=p)
    if "ema12" not in out.columns:
        out["ema12"] = talib.EMA(close, timeperiod=12)
    if "ema26" not in out.columns:
        out["ema26"] = talib.EMA(close, timeperiod=26)
    if "ema55" not in out.columns:
        out["ema55"] = talib.EMA(close, timeperiod=55)
    if "ema144" not in out.columns:
        out["ema144"] = talib.EMA(close, timeperiod=144)
    if not {"macd_dif", "macd_dea", "macd_bar"}.issubset(out.columns):
        dif, dea, bar = talib.MACD(close, fastperiod=12, slowperiod=26, signalperiod=9)
        out["macd_dif"], out["macd_dea"], out["macd_bar"] = dif, dea, bar
    if "rsi6" not in out.columns:
        out["rsi6"] = talib.RSI(close, timeperiod=6)
    if "rsi14" not in out.columns:
        out["rsi14"] = talib.RSI(close, timeperiod=14)
    if not {"boll_upper", "boll_mid", "boll_lower"}.issubset(out.columns):
        up, mid, dn = talib.BBANDS(close, timeperiod=20, nbdevup=2, nbdevdn=2)
        out["boll_upper"], out["boll_mid"], out["boll_lower"] = up, mid, dn
    if not {"kdj_k", "kdj_d", "kdj_j", "cci14", "wr14", "dmi_pdi", "dmi_mdi", "adx14", "bias6", "bias12", "bias24", "psy12", "supertrend", "supertrend_dir"}.issubset(out.columns):
        open_arr = pd.to_numeric(out["open"], errors="coerce").to_numpy(dtype=np.float64) if "open" in out.columns else close
        ext = compute_extended_indicators(open_arr, high, low, close, vol)
        for col, arr in ext.items():
            # 始终采用校准口径写入（KDJ 与新增扩展指标同源）
            if col in ("kdj_k", "kdj_d", "kdj_j") or col not in out.columns:
                out[col] = arr
    if "atr14" not in out.columns:
        out["atr14"] = talib.ATR(high, low, close, timeperiod=14)
    if "obv" not in out.columns:
        out["obv"] = talib.OBV(close, vol)

    vol_s = pd.Series(vol, index=out.index)
    out["vol_ma5"] = vol_s.rolling(5).mean()
    out["vol_ma20"] = vol_s.rolling(20).mean()
    prev_v5 = out["vol_ma5"].shift(1).replace(0, np.nan)
    prev_v20 = out["vol_ma20"].shift(1).replace(0, np.nan)
    out["vol_ratio_5"] = vol_s / prev_v5
    out["vol_ratio_20"] = vol_s / prev_v20

    high_s = pd.Series(high, index=out.index)
    low_s = pd.Series(low, index=out.index)
    out["high_20"] = high_s.rolling(20).max()
    out["low_20"] = low_s.rolling(20).min()
    out["donchian_high_20"] = high_s.rolling(20).max().shift(1)
    out["donchian_low_10"] = low_s.rolling(10).min().shift(1)
    out["donchian_low_20"] = low_s.rolling(20).min().shift(1)
    out["high_60"] = high_s.rolling(60).max()
    out["low_60"] = low_s.rolling(60).min()
    span60 = (out["high_60"] - out["low_60"]).replace(0, np.nan)
    out["position_60"] = (pd.Series(close, index=out.index) - out["low_60"]) / span60 * 100.0

    # 趋势跟踪扩展字段（全部因果滞后计算，无未来函数）
    boll_mid_s = pd.to_numeric(out["boll_mid"], errors="coerce").replace(0, np.nan)
    boll_bw = (pd.to_numeric(out["boll_upper"], errors="coerce") - pd.to_numeric(out["boll_lower"], errors="coerce")) / boll_mid_s * 100.0
    out["boll_width_pct"] = boll_bw
    out["boll_width_120_pctile"] = boll_bw.rolling(120, min_periods=20).apply(
        lambda arr: float(np.mean(arr <= arr[-1]) * 100.0), raw=True
    )
    atr_s = pd.to_numeric(out["atr14"], errors="coerce")
    atr_base = atr_s.shift(1).rolling(20, min_periods=10).mean().replace(0, np.nan)
    out["atr_expand_pct"] = (atr_s / atr_base - 1.0) * 100.0
    out["ma_bull_fan"] = (
        (pd.to_numeric(out["ma5"], errors="coerce") > pd.to_numeric(out["ma20"], errors="coerce"))
        & (pd.to_numeric(out["ma20"], errors="coerce") > pd.to_numeric(out["ma60"], errors="coerce"))
    ).astype(np.float64)

    # 因果价格结构与窄带派生字段（零未来函数）
    struct_df = compute_structure_series(out)
    for col in (
        "close_in_range", "gap_open_fade", "body_pct", "up_shadow_pct",
        "high_120", "high_250",
        "struct_r_upper", "struct_r_lower", "struct_s_upper", "struct_s_lower",
        "struct_box_mid", "struct_box_pos", "thrust_low", "last_rebound_high",
        "next_resistance_lower", "space_risk_ratio", "max_entry_price", "structure_state",
        "cyq_benefit_part", "cyq_conc_90",
    ):
        if col in struct_df.columns:
            out[col] = struct_df[col]

    close_s = pd.to_numeric(out["close"], errors="coerce").to_numpy(dtype=np.float64)
    macd_bar_arr = pd.to_numeric(out["macd_bar"], errors="coerce").to_numpy(dtype=np.float64)
    rsi14_arr = pd.to_numeric(out["rsi14"], errors="coerce").to_numpy(dtype=np.float64)
    up_gap_lower, up_gap_hold = _compute_causal_up_gaps(high, low, close_s)
    macd_div, rsi_div = _compute_causal_bull_divergence(high, low, close_s, macd_bar_arr, rsi14_arr)
    out["up_gap_lower"] = up_gap_lower
    out["up_gap_hold"] = up_gap_hold
    out["macd_bull_div"] = macd_div
    out["rsi_bull_div"] = rsi_div
    alpha_df = compute_alpha_factors_df(out)
    for col in alpha_df.columns:
        out[col] = alpha_df[col]
    return out


def _eval_single_condition(df: pd.DataFrame, cond: dict[str, Any]) -> pd.Series:
    field = cond["field"]
    op = cond["op"]
    offset = int(cond.get("offset_days") or 0)
    if field not in df.columns:
        return pd.Series(False, index=df.index)

    lhs = pd.to_numeric(df[field], errors="coerce")
    if offset > 0:
        lhs = lhs.shift(offset)

    right_field = cond.get("right_field")
    if right_field:
        if right_field not in df.columns:
            return pd.Series(False, index=df.index)
        rhs = pd.to_numeric(df[right_field], errors="coerce")
        if offset > 0:
            rhs = rhs.shift(offset)
    else:
        rhs = pd.Series(float(cond["value"]), index=df.index, dtype=np.float64)

    valid = lhs.notna() & rhs.notna()
    if op == "gt":
        hit = lhs > rhs
    elif op == "gte":
        hit = lhs >= rhs
    elif op == "lt":
        hit = lhs < rhs
    elif op == "lte":
        hit = lhs <= rhs
    elif op == "eq":
        hit = (lhs - rhs).abs() <= 1e-9
    elif op == "ne":
        hit = (lhs - rhs).abs() > 1e-9
    elif op == "cross_up":
        lhs_prev = lhs.shift(1)
        rhs_prev = rhs.shift(1)
        valid = valid & lhs_prev.notna() & rhs_prev.notna()
        hit = (lhs_prev <= rhs_prev) & (lhs > rhs)
    elif op == "cross_down":
        lhs_prev = lhs.shift(1)
        rhs_prev = rhs.shift(1)
        valid = valid & lhs_prev.notna() & rhs_prev.notna()
        hit = (lhs_prev >= rhs_prev) & (lhs < rhs)
    else:
        return pd.Series(False, index=df.index)
    return (valid & hit).fillna(False)


def evaluate_signal_series(
    df: pd.DataFrame,
    conditions: list[dict[str, Any]],
    logic: str = "AND",
    *,
    enriched: bool = False,
) -> pd.Series:
    """向量化计算自定义信号在整段日线上的布尔序列。"""
    if df is None or df.empty or not conditions:
        return pd.Series(False, index=df.index if df is not None else [])
    frame = df if enriched else enrich_bars_dataframe(df)
    masks = [_eval_single_condition(frame, c) for c in conditions]
    if str(logic).upper() == "OR":
        combined = masks[0]
        for m in masks[1:]:
            combined = combined | m
        return combined
    combined = masks[0]
    for m in masks[1:]:
        combined = combined & m
    return combined


def evaluate_backtest_custom_signals(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """供回测引擎调用：生成 +1（买入）/ -1（卖出）/ 0（保持）信号序列。"""
    entry_conds = params.get("conditions") or params.get("entry_conditions") or []
    sell_conds = params.get("sell_conditions") or []
    logic = str(params.get("logic") or "AND").upper()
    if not entry_conds:
        return pd.Series(0, index=df.index)

    frame = enrich_bars_dataframe(df)
    entry_hit = evaluate_signal_series(frame, entry_conds, logic=logic, enriched=True)
    sig = pd.Series(0, index=df.index, dtype=np.int64)
    if sell_conds:
        sell_hit = evaluate_signal_series(frame, sell_conds, logic=str(params.get("sell_logic") or logic), enriched=True)
        sig[entry_hit] = 1
        sig[sell_hit & (~entry_hit)] = -1
    else:
        sig[entry_hit] = 1
        sig[~entry_hit] = -1
    return sig


def compile_screener_signal_sql(
    conditions: list[dict[str, Any]],
    logic: str = "AND",
    *,
    param_prefix: str = "csig",
) -> tuple[str | None, dict[str, Any], bool]:
    """将自定义信号条件编成选股器 SQL WHERE 子句与绑定参数。

    返回 (sql_clause, bind_params, needs_indicator_join)；若含 cross_up/bars-only 字段则略过不支持项。
    """
    parts: list[str] = []
    bind_params: dict[str, Any] = {}
    needs_ind = False

    for idx, c in enumerate(conditions):
        field = str(c.get("field") or "")
        op = str(c.get("op") or "")
        if int(c.get("offset_days") or 0) > 0:
            continue
        meta = SIGNAL_FIELDS.get(field)
        sql_op = SQL_BIN_OPS.get(op)
        if not meta or "screener" not in meta["scopes"] or not sql_op:
            continue
        lhs_sql = meta["sql"]
        if lhs_sql.startswith("ind."):
            needs_ind = True

        rf = c.get("right_field")
        if rf:
            rmeta = SIGNAL_FIELDS.get(str(rf))
            if not rmeta or "screener" not in rmeta["scopes"]:
                continue
            rhs_sql = rmeta["sql"]
            if rhs_sql.startswith("ind."):
                needs_ind = True
            parts.append(f"({lhs_sql} IS NOT NULL AND {rhs_sql} IS NOT NULL AND {lhs_sql} {sql_op} {rhs_sql})")
        else:
            try:
                num = float(c.get("value"))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(num):
                continue
            pk = f"{param_prefix}_{idx}"
            bind_params[pk] = num
            parts.append(f"({lhs_sql} IS NOT NULL AND {lhs_sql} {sql_op} :{pk})")

    if not parts:
        return None, {}, False
    joiner = " OR " if str(logic).upper() == "OR" else " AND "
    return f"({joiner.join(parts)})", bind_params, needs_ind
