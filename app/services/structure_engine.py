"""因果价格结构与支撑阻力引擎（零未来函数），统一提供：
1. 因果转折点确认（分形窗口 left/right，仅在 t + right 收盘后生效，禁止前视泄露）；
2. 支撑/阻力「四边界窄带」（外沿极值 + 内沿实体端点中位数）与算术中线位置；
3. 周线远界（重采样周 K）与日线窄带双层扫描（不合并跨来源相邻阻力）；
4. 近似分价成交密集峰（OHLCV 典型价分桶筹码峰）、未回补跳空缺口、斜颈线动态推算；
5. 推动低点 / 前重要反弹高点、走势五态分类、Space/Risk 与最高可追买价 P_max / 仓位 Q_max；
6. 同板块/大盘「100 基准线（Pivot-100 / Rel-100）」归一化横比。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import talib

STATE_LABELS: dict[str, str] = {
    "breakout_pending_hold": "突破待站稳",
    "pullback_consolidation": "回踩蓄势",
    "uptrend_continuation": "上升延续",
    "broken_undecided_range": "破位转震荡未决",
    "downtrend_relay_risk": "下跌中继风险",
}

CONFIRM_LABELS: dict[str, str] = {
    "confirmed": "已确认",
    "provisional": "暂定",
}

RECONCILE_LABELS: dict[str, str] = {
    "match": "周/日共振",
    "partial": "部分对齐",
    "mismatch": "周/日分歧",
    "unmeasured": "未测算",
}


def _detect_breakpoints(
    dates: list[Any],
    adj_factor: np.ndarray | None,
    open_: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
    *,
    adjusted_mode: str = "qfq",
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """因果识别停牌复牌缺口（halt）与除权除息断点（dividend）；断点两侧绝不跨段合并聚类。"""
    n = len(close)
    seg_ids = np.zeros(n, dtype=np.int64)
    bps: list[dict[str, Any]] = []
    if n <= 1:
        return seg_ids, bps

    cur_seg = 0
    parsed_dates = pd.to_datetime(pd.Series(dates), errors="coerce")

    for i in range(1, n):
        hit_kind: str | None = None
        detail = ""

        d_cur = parsed_dates.iloc[i]
        d_prev = parsed_dates.iloc[i - 1]
        if pd.notna(d_cur) and pd.notna(d_prev):
            gap_days = int((d_cur - d_prev).days)
            if gap_days >= 12:
                hit_kind = "halt"
                detail = f"停牌间隔 {gap_days} 天复牌"

        if hit_kind is None and adj_factor is not None and np.isfinite(adj_factor[i]) and np.isfinite(adj_factor[i - 1]) and adj_factor[i - 1] > 0:
            ratio = float(adj_factor[i]) / float(adj_factor[i - 1])
            if abs(ratio - 1.0) >= 0.015:
                hit_kind = "dividend"
                detail = f"除权因子跃变 {(ratio - 1.0) * 100:+.2f}%"

        if hit_kind is None and adjusted_mode != "qfq":
            if np.isfinite(open_[i]) and np.isfinite(close[i - 1]) and close[i - 1] > 0:
                overnight = abs(float(open_[i]) - float(close[i - 1])) / float(close[i - 1])
                if overnight >= 0.14:
                    hit_kind = "dividend"
                    detail = f"未复权隔夜缺口 {overnight * 100:.1f}%"

        if hit_kind is not None:
            cur_seg += 1
            bps.append({
                "index": i,
                "date": str(dates[i]),
                "kind": hit_kind,
                "detail": detail,
            })
        seg_ids[i] = cur_seg

    return seg_ids, bps


def _extract_pivots(
    high: np.ndarray,
    low: np.ndarray,
    *,
    left: int = 3,
    right: int = 2,
) -> tuple[list[int], list[int]]:
    """提取在任意全序列上满足分形条件的极值索引列表（消费时须按 idx <= i - right 过滤确保因果）。"""
    n = len(high)
    p_highs: list[int] = []
    p_lows: list[int] = []
    if n < left + right + 1:
        return p_highs, p_lows

    min_sep = max(2, right)
    for k in range(left, n - right):
        win_h = high[k - left : k + right + 1]
        win_l = low[k - left : k + right + 1]
        if np.isfinite(high[k]) and np.isfinite(win_h).all() and high[k] >= float(np.max(win_h)):
            # 同一水平连续柱只保留最近一次明确离峰，避免平顶连续全记为独立触碰
            if not p_highs or (k - p_highs[-1]) >= min_sep:
                p_highs.append(k)
        if np.isfinite(low[k]) and np.isfinite(win_l).all() and low[k] <= float(np.min(win_l)):
            if not p_lows or (k - p_lows[-1]) >= min_sep:
                p_lows.append(k)
    return p_highs, p_lows


def _zone_from_cluster(
    indices: list[int],
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    *,
    kind: str,
) -> dict[str, Any]:
    """按实体端点中位数（内沿）与影线极值（外沿）构建窄带区间。"""
    if kind == "resistance":
        upper = float(np.max(high[indices]))
        inners = np.maximum(open_[indices], close[indices])
        lower = float(np.median(inners))
        lower = min(lower, upper)
    else:
        lower = float(np.min(low[indices]))
        inners = np.minimum(open_[indices], close[indices])
        upper = float(np.median(inners))
        upper = max(upper, lower)
    return {
        "kind": kind,
        "lower": round(lower, 4),
        "upper": round(upper, 4),
        "touch_count": len(indices),
        "indices": list(indices),
    }


def _cluster_pivots(
    pivots: list[int],
    prices: np.ndarray,
    tol: float,
    *,
    max_lookback_pivots: int = 12,
    segment_ids: np.ndarray | None = None,
) -> list[list[int]]:
    """把因果转折点按价格相近度分组，且绝不跨停牌/除权断点合并，保留各自独立簇。"""
    recent = pivots[-max_lookback_pivots:]
    clusters: list[list[int]] = []
    # 从较新转折向前聚类
    for idx in reversed(recent):
        px = float(prices[idx])
        seg = int(segment_ids[idx]) if segment_ids is not None else 0
        placed = False
        for cl in clusters:
            cl_seg = int(segment_ids[cl[0]]) if segment_ids is not None else 0
            if cl_seg != seg:
                continue
            anchor_px = float(np.median(prices[cl]))
            if abs(px - anchor_px) <= max(tol, anchor_px * 0.025):
                cl.append(idx)
                placed = True
                break
        if not placed:
            clusters.append([idx])
    for cl in clusters:
        cl.sort()
    return clusters


def compute_structure_series(
    df: pd.DataFrame,
    *,
    left: int = 3,
    right: int = 2,
    min_space_risk: float = 2.0,
) -> pd.DataFrame:
    """为日线行情 DataFrame 逐日因果计算结构字段（严格零未来函数，截断前后历史值一致）。"""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()

    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce").to_numpy(dtype=np.float64)
    open_ = pd.to_numeric(out["open"], errors="coerce").to_numpy(dtype=np.float64) if "open" in out.columns else close.copy()
    high = pd.to_numeric(out["high"], errors="coerce").to_numpy(dtype=np.float64) if "high" in out.columns else close.copy()
    low = pd.to_numeric(out["low"], errors="coerce").to_numpy(dtype=np.float64) if "low" in out.columns else close.copy()
    n = len(close)

    # 1) 基础无状态 K 线结构指标
    span = high - low
    valid_hl = np.isfinite(high) & np.isfinite(low) & (span > 1e-9)
    cir = np.where(valid_hl, (close - low) / np.where(valid_hl, span, 1.0) * 100.0, np.nan)
    body_top = np.maximum(open_, close)
    up_shadow = np.where(valid_hl, (high - body_top) / np.where(valid_hl, span, 1.0) * 100.0, np.nan)
    body_pct = np.where(np.isfinite(open_) & (open_ > 0), (close - open_) / np.where(open_ > 0, open_, 1.0) * 100.0, np.nan)

    prev_close = np.roll(close, 1)
    prev_close[0] = np.nan
    pct_chg = np.where(
        np.isfinite(prev_close) & (prev_close > 0),
        (close - prev_close) / np.where(prev_close > 0, prev_close, 1.0) * 100.0,
        np.nan,
    )
    # 珠城科技假阴线：高开且日涨跌幅仍为正，但收阴且 CIR <= 25%
    gap_open_fade = np.where(
        np.isfinite(prev_close)
        & (prev_close > 0)
        & (open_ > prev_close * 1.005)
        & (pct_chg > 0)
        & (close < open_)
        & np.isfinite(cir)
        & (cir <= 25.0),
        1.0,
        0.0,
    )

    out["close_in_range"] = cir
    out["up_shadow_pct"] = up_shadow
    out["body_pct"] = body_pct
    out["gap_open_fade"] = gap_open_fade

    high_s = pd.Series(high, index=out.index)
    low_s = pd.Series(low, index=out.index)
    out["high_120"] = high_s.rolling(120, min_periods=20).max()
    out["high_250"] = high_s.rolling(250, min_periods=20).max()

    atr14 = talib.ATR(high, low, close, timeperiod=14) if n >= 15 else np.full(n, np.nan)
    dates_col = (
        list(out["date"]) if "date" in out.columns
        else list(out["trade_date"]) if "trade_date" in out.columns
        else list(out.index)
    )
    adj_arr = pd.to_numeric(out["adj_factor"], errors="coerce").to_numpy(dtype=np.float64) if "adj_factor" in out.columns else None
    vol_raw = pd.to_numeric(out["vol"], errors="coerce").to_numpy(dtype=np.float64) if "vol" in out.columns else np.zeros(n, dtype=np.float64)
    segment_ids, _ = _detect_breakpoints(
        dates_col,
        adj_arr,
        open_,
        close,
        vol_raw,
        adjusted_mode=str(out.attrs.get("adjusted_mode") or "qfq"),
    )

    # 2) 提取候选极值；逐 bar i 只消费 idx <= i - right，确保绝对因果无前视
    all_p_highs, all_p_lows = _extract_pivots(high, low, left=left, right=right)
    # 严格校对：第 k 根能否成为分形只取决于 [k-left, k+right]，当截断至 i >= k+right 时该窗口完全一致

    r_upper_arr = np.full(n, np.nan)
    r_lower_arr = np.full(n, np.nan)
    s_upper_arr = np.full(n, np.nan)
    s_lower_arr = np.full(n, np.nan)
    box_mid_arr = np.full(n, np.nan)
    box_pos_arr = np.full(n, np.nan)
    thrust_low_arr = np.full(n, np.nan)
    rebound_high_arr = np.full(n, np.nan)
    next_r_arr = np.full(n, np.nan)
    sr_ratio_arr = np.full(n, np.nan)
    max_entry_arr = np.full(n, np.nan)
    state_list: list[str] = ["broken_undecided_range"] * n
    confirm_list: list[str] = ["provisional"] * n

    ph_cursor = 0
    pl_cursor = 0
    conf_highs: list[int] = []
    conf_lows: list[int] = []
    consec_above = 0

    for i in range(n):
        cutoff = i - right
        while ph_cursor < len(all_p_highs) and all_p_highs[ph_cursor] <= cutoff:
            conf_highs.append(all_p_highs[ph_cursor])
            ph_cursor += 1
        while pl_cursor < len(all_p_lows) and all_p_lows[pl_cursor] <= cutoff:
            conf_lows.append(all_p_lows[pl_cursor])
            pl_cursor += 1

        c_px = close[i]
        if not np.isfinite(c_px) or c_px <= 0:
            continue

        cur_seg = int(segment_ids[i])
        seg_highs = [p for p in conf_highs if int(segment_ids[p]) == cur_seg]
        seg_lows = [p for p in conf_lows if int(segment_ids[p]) == cur_seg]
        # 若刚发生停牌/除权跃变、当前段内尚未累积确认分形，则仅用同段安全锚点不跨越断点聚类
        tol = float(atr14[i]) * 2.0 if np.isfinite(atr14[i]) and atr14[i] > 0 else c_px * 0.03

        r_clusters = _cluster_pivots(seg_highs, high, tol, segment_ids=segment_ids) if seg_highs else []
        s_clusters = _cluster_pivots(seg_lows, low, tol, segment_ids=segment_ids) if seg_lows else []

        # 选择最近且触碰次数 >= 2 的簇作为当前平台阻力/支撑（不足时回退到最近极值簇）
        best_r_cl = next((cl for cl in r_clusters if len(cl) >= 2), r_clusters[0] if r_clusters else None)
        best_s_cl = next((cl for cl in s_clusters if len(cl) >= 2), s_clusters[0] if s_clusters else None)

        rz = _zone_from_cluster(best_r_cl, open_, high, low, close, kind="resistance") if best_r_cl else None
        sz = _zone_from_cluster(best_s_cl, open_, high, low, close, kind="support") if best_s_cl else None

        if rz:
            r_upper_arr[i] = rz["upper"]
            r_lower_arr[i] = rz["lower"]
        if sz:
            s_upper_arr[i] = sz["upper"]
            s_lower_arr[i] = sz["lower"]

        if rz and sz and rz["upper"] > sz["lower"]:
            mid = (rz["upper"] + sz["lower"]) / 2.0
            box_mid_arr[i] = mid
            box_pos_arr[i] = (c_px - sz["lower"]) / (rz["upper"] - sz["lower"]) * 100.0

        # 关键结构锚点：最近推动低点与前重要反弹高点（同段隔离）
        t_low = float(low[seg_lows[-1]]) if seg_lows else (sz["lower"] if sz else np.nan)
        if len(seg_lows) >= 2 and rz and len(seg_highs) >= 2 and float(high[seg_highs[-1]]) > float(high[seg_highs[-2]]):
            pre_lows = [idx for idx in seg_lows if idx < seg_highs[-1]]
            if pre_lows:
                t_low = float(low[pre_lows[-1]])
        thrust_low_arr[i] = t_low

        r_high = float(high[seg_highs[-1]]) if seg_highs else np.nan
        if len(seg_lows) >= 2 and len(seg_highs) >= 1 and float(low[seg_lows[-1]]) < float(low[seg_lows[-2]]):
            pre_highs = [idx for idx in seg_highs if idx < seg_lows[-1]]
            if pre_highs:
                r_high = float(high[pre_highs[-1]])
        rebound_high_arr[i] = r_high

        # 最近上方有效阻力区下沿（不合并不同来源，找离现价最近且严格在现价上方者）
        overhead_candidates: list[float] = []
        for cl in r_clusters:
            z = _zone_from_cluster(cl, open_, high, low, close, kind="resistance")
            if z["lower"] > c_px * 1.002:
                overhead_candidates.append(z["lower"])
            elif z["upper"] > c_px * 1.002:
                overhead_candidates.append(z["upper"])
        next_r = min(overhead_candidates) if overhead_candidates else np.nan
        next_r_arr[i] = next_r

        # 失效基准（排除现价之上无效参考）
        inv_candidates = [v for v in (t_low, sz["lower"] if sz else np.nan, rz["lower"] if rz else np.nan) if np.isfinite(v) and v < c_px * 0.998]
        p_inv = max(inv_candidates) if inv_candidates else np.nan

        if np.isfinite(next_r) and np.isfinite(p_inv) and (c_px - p_inv) > 1e-6:
            sr_ratio_arr[i] = (next_r - c_px) / (c_px - p_inv)
            max_entry_arr[i] = (next_r + min_space_risk * p_inv) / (1.0 + min_space_risk)

        # 五态状态机分类 + 确认度二分（已确认 confirmed / 暂定 provisional）
        ru = rz["upper"] if rz else np.nan
        rl = rz["lower"] if rz else np.nan
        sl = sz["lower"] if sz else np.nan
        if np.isfinite(ru) and c_px > ru:
            consec_above += 1
            state_list[i] = "uptrend_continuation" if consec_above >= 3 else "breakout_pending_hold"
        else:
            if consec_above > 0 and np.isfinite(rl) and c_px >= rl and (not np.isfinite(t_low) or c_px >= t_low):
                state_list[i] = "pullback_consolidation"
            elif np.isfinite(sl) and c_px < sl and np.isfinite(r_high) and c_px < r_high:
                state_list[i] = "downtrend_relay_risk"
            else:
                state_list[i] = "broken_undecided_range"
            consec_above = 0

        # 末段确认度判定：若右窗尚有未封口极值突破当前窄带、或突破未满3日(breakout_pending_hold)、或单侧簇仅1次触碰，则标记为「暂定」
        tail_start = max(0, i - right + 1)
        tail_h = high[tail_start : i + 1]
        tail_l = low[tail_start : i + 1]
        pending_high_break = bool(np.isfinite(ru) and len(tail_h) and float(np.nanmax(tail_h)) > ru * 1.002)
        pending_low_break = bool(np.isfinite(sl) and len(tail_l) and float(np.nanmin(tail_l)) < sl * 0.998)
        unclosed_box_edges = bool((not rz or rz["touch_count"] < 2 or not sz or sz["touch_count"] < 2) and state_list[i] != "uptrend_continuation")
        if state_list[i] == "breakout_pending_hold" or pending_high_break or pending_low_break or unclosed_box_edges:
            confirm_list[i] = "provisional"
        else:
            confirm_list[i] = "confirmed"

    out["struct_r_upper"] = r_upper_arr
    out["struct_r_lower"] = r_lower_arr
    out["struct_s_upper"] = s_upper_arr
    out["struct_s_lower"] = s_lower_arr
    out["struct_box_mid"] = box_mid_arr
    out["struct_box_pos"] = box_pos_arr
    out["thrust_low"] = thrust_low_arr
    out["last_rebound_high"] = rebound_high_arr
    out["next_resistance_lower"] = next_r_arr
    out["space_risk_ratio"] = sr_ratio_arr
    out["max_entry_price"] = max_entry_arr
    out["structure_state"] = state_list
    out["confirm_status"] = confirm_list

    vol_arr = pd.to_numeric(out["vol"], errors="coerce").to_numpy(dtype=np.float64) if "vol" in out.columns else np.zeros(n, dtype=np.float64)
    tr_arr = pd.to_numeric(out["turnover_rate"], errors="coerce").to_numpy(dtype=np.float64) if "turnover_rate" in out.columns else None
    cyq_bp, cyq_c90 = _compute_causal_cyq_series(open_, high, low, close, vol_arr, tr_arr)
    out["cyq_benefit_part"] = cyq_bp
    out["cyq_conc_90"] = cyq_c90
    return out


def _bar_turnover_fractions(vol: np.ndarray, turnover_rate: np.ndarray | None) -> tuple[np.ndarray, bool]:
    """提取逐日因果换手率比例（0~1）；缺失真实换手率时按因果滚动均量估算。"""
    n = len(vol)
    vol_s = pd.Series(np.where(np.isfinite(vol) & (vol > 0), vol, 0.0))
    vol_ma20 = vol_s.rolling(20, min_periods=1).mean().to_numpy(dtype=np.float64)
    fallback = np.where(vol_ma20 > 0, np.clip(0.03 * (vol_s.to_numpy(dtype=np.float64) / vol_ma20), 0.005, 0.25), 0.02)

    if turnover_rate is None:
        return fallback, False
    tr = np.asarray(turnover_rate, dtype=np.float64)
    has_real = bool(np.isfinite(tr).any() and np.nanmax(tr) > 0)
    frac = np.where(np.isfinite(tr) & (tr > 0), np.clip(tr / 100.0, 0.001, 1.0), fallback)
    return frac, has_real


def _compute_causal_cyq_series(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
    turnover_rate: np.ndarray | None = None,
    *,
    log_step: float = 0.005,
) -> tuple[np.ndarray, np.ndarray]:
    """逐日因果计算换手衰减三角筹码获利盘比例(%)与90%筹码集中度(%)（固定对数价位桶，零未来函数）。"""
    n = len(close)
    benefit_arr = np.full(n, np.nan)
    conc90_arr = np.full(n, np.nan)
    if n == 0:
        return benefit_arr, conc90_arr

    decay_frac, _ = _bar_turnover_fractions(vol, turnover_rate)
    chips: dict[int, float] = {}

    for i in range(n):
        c, o, h, l = close[i], open_[i], high[i], low[i]
        if not (np.isfinite(c) and c > 0 and np.isfinite(h) and np.isfinite(l) and l > 0):
            continue
        if not np.isfinite(o) or o <= 0:
            o = c
        d = float(decay_frac[i])

        if chips:
            keep = 1.0 - d
            if keep <= 1e-9:
                chips.clear()
            else:
                for k in list(chips.keys()):
                    chips[k] *= keep

        avg = max((o + c + h + l) / 4.0, 1e-6)
        if h <= l * 1.0002:
            b = int(round(math.log(c) / log_step))
            chips[b] = chips.get(b, 0.0) + d
        else:
            b_lo = int(math.floor(math.log(l) / log_step))
            b_hi = int(math.ceil(math.log(h) / log_step))
            if b_hi - b_lo > 400:
                b_hi = b_lo + 400
            weights: list[tuple[int, float]] = []
            w_sum = 0.0
            left_span = max(avg - l, 1e-9)
            right_span = max(h - avg, 1e-9)
            for b in range(b_lo, b_hi + 1):
                px = math.exp(b * log_step)
                if l <= px <= h:
                    wt = (px - l) / left_span if px <= avg else (h - px) / right_span
                    if wt > 0:
                        weights.append((b, wt))
                        w_sum += wt
            if w_sum > 0:
                for b, wt in weights:
                    chips[b] = chips.get(b, 0.0) + d * (wt / w_sum)
            else:
                b = int(round(math.log(avg) / log_step))
                chips[b] = chips.get(b, 0.0) + d

        total = sum(chips.values())
        if total <= 0:
            continue

        profit_w = 0.0
        sorted_bins = sorted((math.exp(b * log_step), w) for b, w in chips.items() if w > 1e-8)
        for px, w in sorted_bins:
            if px <= c:
                profit_w += w
        benefit_arr[i] = round(profit_w / total * 100.0, 2)

        if len(sorted_bins) >= 2:
            cum = 0.0
            p05 = sorted_bins[0][0]
            p95 = sorted_bins[-1][0]
            got_05 = False
            for px, w in sorted_bins:
                cum += w / total
                if not got_05 and cum >= 0.05:
                    p05 = px
                    got_05 = True
                if cum >= 0.95:
                    p95 = px
                    break
            if p95 + p05 > 0:
                conc90_arr[i] = round((p95 - p05) / (p95 + p05) * 100.0, 2)
        else:
            conc90_arr[i] = 0.0

    return benefit_arr, conc90_arr


def compute_cyq_distribution(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
    turnover_rate: np.ndarray | None = None,
    *,
    lookback: int = 210,
    bins: int = 48,
) -> dict[str, Any] | None:
    """计算近 210 日换手率衰减三角形筹码分布（CYQ）：获利盘、均成本、70%/90%集中度与分布柱。"""
    o = np.asarray(open_, dtype=np.float64)[-lookback:]
    h = np.asarray(high, dtype=np.float64)[-lookback:]
    l = np.asarray(low, dtype=np.float64)[-lookback:]
    c = np.asarray(close, dtype=np.float64)[-lookback:]
    v = np.asarray(vol, dtype=np.float64)[-lookback:]
    tr = np.asarray(turnover_rate, dtype=np.float64)[-lookback:] if turnover_rate is not None else None

    valid = np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (l > 0) & (h >= l)
    if np.sum(valid) < 5:
        return None

    o, h, l, c, v = o[valid], h[valid], l[valid], c[valid], v[valid]
    if tr is not None:
        tr = tr[valid]

    p_min = float(np.min(l))
    p_max = float(np.max(h))
    if p_max <= p_min + 1e-6:
        return None

    edges = np.linspace(p_min, p_max, bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    chips = np.zeros(bins, dtype=np.float64)
    decay_frac, used_real_turnover = _bar_turnover_fractions(v, tr)

    for i in range(len(c)):
        d = float(decay_frac[i])
        chips *= (1.0 - d)
        oi = o[i] if np.isfinite(o[i]) and o[i] > 0 else c[i]
        hi, lo, ci = h[i], l[i], c[i]
        avg = (oi + ci + hi + lo) / 4.0

        if hi <= lo + 1e-6:
            idx = int(np.argmin(np.abs(centers - ci)))
            chips[idx] += d
            continue

        in_range = (centers >= lo) & (centers <= hi)
        if not in_range.any():
            idx = int(np.argmin(np.abs(centers - avg)))
            chips[idx] += d
            continue

        w = np.zeros(bins, dtype=np.float64)
        left_mask = in_range & (centers <= avg)
        right_mask = in_range & (centers > avg)
        w[left_mask] = (centers[left_mask] - lo) / max(avg - lo, 1e-9)
        w[right_mask] = (hi - centers[right_mask]) / max(hi - avg, 1e-9)
        w_sum = float(np.sum(w))
        if w_sum > 0:
            chips += d * (w / w_sum)
        else:
            idx = int(np.argmin(np.abs(centers - avg)))
            chips[idx] += d

    total = float(np.sum(chips))
    if total <= 0:
        return None
    dist = chips / total
    last_close = float(c[-1])

    benefit_part = round(float(np.sum(dist[centers <= last_close])) * 100.0, 2)
    avg_cost = round(float(np.sum(centers * dist)), 4)

    cdf = np.cumsum(dist)
    def _q(prob: float) -> float:
        idx = int(np.searchsorted(cdf, prob, side="left"))
        return float(centers[min(max(idx, 0), bins - 1)])

    c70_lo, c70_hi = _q(0.15), _q(0.85)
    c90_lo, c90_hi = _q(0.05), _q(0.95)
    conc_70 = round((c70_hi - c70_lo) / max(c70_hi + c70_lo, 1e-9) * 100.0, 2)
    conc_90 = round((c90_hi - c90_lo) / max(c90_hi + c90_lo, 1e-9) * 100.0, 2)

    top_idx = np.argsort(dist)[::-1][:2]
    peaks = [
        {
            "lower": round(float(edges[idx]), 4),
            "upper": round(float(edges[idx + 1]), 4),
            "vol_share_pct": round(float(dist[idx]) * 100.0, 1),
        }
        for idx in top_idx
        if dist[idx] > 0
    ]
    profile = [
        {
            "price": round(float(centers[idx]), 2),
            "share_pct": round(float(dist[idx]) * 100.0, 2),
            "is_profit": bool(centers[idx] <= last_close),
        }
        for idx in range(bins)
        if dist[idx] >= 0.001
    ]

    return {
        "benefit_part": benefit_part,
        "avg_cost": avg_cost,
        "cost_70_low": round(c70_lo, 4),
        "cost_70_high": round(c70_hi, 4),
        "conc_70_pct": conc_70,
        "cost_90_low": round(c90_lo, 4),
        "cost_90_high": round(c90_hi, 4),
        "conc_90_pct": conc_90,
        "used_real_turnover": used_real_turnover,
        "peaks": peaks,
        "profile": profile,
    }


def _detect_unfilled_gaps(
    dates: list[Any],
    high: np.ndarray,
    low: np.ndarray,
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """识别截至最后一根 K 线仍未完全回补的向上/向下跳空缺口。"""
    n = len(high)
    gaps: list[dict[str, Any]] = []
    for k in range(1, n):
        if not (np.isfinite(high[k]) and np.isfinite(low[k]) and np.isfinite(high[k - 1]) and np.isfinite(low[k - 1])):
            continue
        if low[k] > high[k - 1]:
            rem_low = float(np.min(low[k:]))
            if rem_low > high[k - 1]:
                gaps.append({
                    "direction": "up",
                    "date": str(dates[k]),
                    "lower": round(float(high[k - 1]), 4),
                    "upper": round(float(min(low[k], rem_low)), 4),
                })
        elif high[k] < low[k - 1]:
            rem_high = float(np.max(high[k:]))
            if rem_high < low[k - 1]:
                gaps.append({
                    "direction": "down",
                    "date": str(dates[k]),
                    "lower": round(float(max(high[k], rem_high)), 4),
                    "upper": round(float(low[k - 1]), 4),
                })
    return gaps[-limit:]


def _approx_volume_profile(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
    *,
    lookback: int = 60,
    bins: int = 12,
    top_k: int = 2,
) -> list[dict[str, Any]]:
    """近似分价成交密集区（以典型价 HLC/3 + 收盘中值按成交量加权分桶，弥补无分时分价数据时盲区）。"""
    h = high[-lookback:]
    l = low[-lookback:]
    c = close[-lookback:]
    v = vol[-lookback:]
    valid = np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & np.isfinite(v) & (v > 0)
    if np.sum(valid) < 5:
        return []

    tp = (h[valid] + l[valid] + c[valid]) / 3.0
    vv = v[valid]
    lo, hi = float(np.min(l[valid])), float(np.max(h[valid]))
    if hi <= lo + 1e-6:
        return []

    hist, edges = np.histogram(tp, bins=bins, range=(lo, hi), weights=vv)
    total_vol = float(np.sum(hist))
    if total_vol <= 0:
        return []

    order = np.argsort(hist)[::-1][:top_k]
    return [
        {
            "lower": round(float(edges[idx]), 4),
            "upper": round(float(edges[idx + 1]), 4),
            "vol_share_pct": round(float(hist[idx]) / total_vol * 100.0, 1),
        }
        for idx in order
        if hist[idx] > 0
    ]


def _weekly_horizon_levels(
    df: pd.DataFrame,
    *,
    left: int = 2,
    right: int = 1,
) -> dict[str, list[dict[str, Any]]]:
    """将日线聚合为周线提取远期支撑/阻力（对应第2册「先看周线远处两道阻力和支撑」）。"""
    if df.empty or len(df) < 25:
        return {"resistances": [], "supports": []}

    work = df.copy()
    if "date" in work.columns:
        idx_dt = pd.to_datetime(work["date"])
    elif "trade_date" in work.columns:
        idx_dt = pd.to_datetime(work["trade_date"])
    else:
        idx_dt = pd.to_datetime(work.index)
    work.index = idx_dt
    weekly = work.resample("W-FRI").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
    }).dropna(subset=["high", "low", "close"])
    if len(weekly) < left + right + 2:
        return {"resistances": [], "supports": []}

    wh = weekly["high"].to_numpy(dtype=np.float64)
    wl = weekly["low"].to_numpy(dtype=np.float64)
    wo = weekly["open"].to_numpy(dtype=np.float64)
    wc = weekly["close"].to_numpy(dtype=np.float64)
    ph, pl = _extract_pivots(wh, wl, left=left, right=right)
    cutoff = len(weekly) - 1 - right
    ph = [p for p in ph if p <= cutoff]
    pl = [p for p in pl if p <= cutoff]

    last_c = float(wc[-1])
    res = [
        {"price": round(float(wh[p]), 4), "date": str(weekly.index[p].date()), "source": "weekly"}
        for p in ph if float(wh[p]) > last_c * 1.005
    ]
    sup = [
        {"price": round(float(wl[p]), 4), "date": str(weekly.index[p].date()), "source": "weekly"}
        for p in pl if float(wl[p]) < last_c * 0.995
    ]
    res.sort(key=lambda x: x["price"])
    sup.sort(key=lambda x: x["price"], reverse=True)
    return {"resistances": res[:2], "supports": sup[:2]}


def _build_weekly_boxes(weekly: pd.DataFrame, *, left: int = 2, right: int = 1) -> list[dict[str, Any]]:
    """从周 K 序列因果构建互不跨框的周线盘整框列表（供日/周四态时间对账）。"""
    wh = weekly["high"].to_numpy(dtype=np.float64)
    wl = weekly["low"].to_numpy(dtype=np.float64)
    ph, pl = _extract_pivots(wh, wl, left=left, right=right)
    cutoff = len(weekly) - 1 - right
    turns: list[tuple[int, str, float]] = []
    for p in ph:
        if p <= cutoff:
            turns.append((p, "H", float(wh[p])))
    for p in pl:
        if p <= cutoff:
            turns.append((p, "L", float(wl[p])))
    turns.sort(key=lambda x: x[0])

    # 归一化为严格高低交替序列
    alt: list[tuple[int, str, float]] = []
    for idx, kind, px in turns:
        if not alt:
            alt.append((idx, kind, px))
        elif alt[-1][1] == kind:
            if (kind == "H" and px >= alt[-1][2]) or (kind == "L" and px <= alt[-1][2]):
                alt[-1] = (idx, kind, px)
        else:
            alt.append((idx, kind, px))

    if len(alt) < 4:
        return []

    strokes: list[dict[str, Any]] = []
    for k in range(len(alt) - 1):
        i0, _, p0 = alt[k]
        i1, _, p1 = alt[k + 1]
        t0 = weekly.index[i0] - pd.Timedelta(days=4)
        t1 = weekly.index[i1]
        strokes.append({
            "t0": t0,
            "t1": t1,
            "low": min(p0, p1),
            "high": max(p0, p1),
        })

    boxes: list[dict[str, Any]] = []
    i = 0
    while i <= len(strokes) - 3:
        s0, s1, s2 = strokes[i], strokes[i + 1], strokes[i + 2]
        zg = min(s0["high"], s1["high"], s2["high"])
        zd = max(s0["low"], s1["low"], s2["low"])
        if zg > zd:
            end_t = s2["t1"]
            j = i + 3
            while j < len(strokes):
                sj = strokes[j]
                if sj["low"] <= zg and sj["high"] >= zd:
                    end_t = sj["t1"]
                    j += 1
                else:
                    break
            boxes.append({
                "t0": s0["t0"],
                "t1": end_t,
                "zd": round(zd, 4),
                "zg": round(zg, 4),
            })
            i = j
        else:
            i += 1
    return boxes


def _reconcile_daily_weekly_time(
    df: pd.DataFrame,
    daily_span_dates: tuple[Any, Any] | None,
) -> dict[str, Any]:
    """多周期级别联动四态时间对账：match / partial / mismatch / unmeasured（周线不足绝不默认通过）。"""
    if df is None or df.empty:
        return {
            "status": "unmeasured",
            "label": RECONCILE_LABELS["unmeasured"],
            "reason": "缺少日线行情样本",
            "overlap_pct": None,
            "weekly_bars": 0,
        }

    work = df.copy()
    if "date" in work.columns:
        idx_dt = pd.to_datetime(work["date"], errors="coerce")
    elif "trade_date" in work.columns:
        idx_dt = pd.to_datetime(work["trade_date"], errors="coerce")
    else:
        idx_dt = pd.to_datetime(work.index, errors="coerce")
    work = work[idx_dt.notna()].copy()
    work.index = idx_dt[idx_dt.notna()]
    weekly = work.resample("W-FRI").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
    }).dropna(subset=["high", "low", "close"])

    w_count = len(weekly)
    if w_count < 12 or daily_span_dates is None:
        reason = f"周线样本仅 {w_count} 周（需 >=12 周）" if w_count < 12 else "日线当前段尚未形成有效支撑/阻力区间"
        return {
            "status": "unmeasured",
            "label": RECONCILE_LABELS["unmeasured"],
            "reason": reason,
            "overlap_pct": None,
            "weekly_bars": w_count,
        }

    d_t0 = pd.to_datetime(daily_span_dates[0], errors="coerce")
    d_t1 = pd.to_datetime(daily_span_dates[1], errors="coerce")
    if pd.isna(d_t0) or pd.isna(d_t1) or d_t1 < d_t0:
        return {
            "status": "unmeasured",
            "label": RECONCILE_LABELS["unmeasured"],
            "reason": "日线箱体时间边界无效",
            "overlap_pct": None,
            "weekly_bars": w_count,
        }

    w_boxes = _build_weekly_boxes(weekly)
    d_days = max(1, int((d_t1 - d_t0).days) + 1)
    if not w_boxes:
        return {
            "status": "mismatch",
            "label": RECONCILE_LABELS["mismatch"],
            "reason": "周线趋势延展中未形成重叠盘整框，与日线震荡区间存在级别差异",
            "overlap_pct": 0.0,
            "weekly_bars": w_count,
            "daily_span": [str(d_t0.date()), str(d_t1.date())],
        }

    touched: list[tuple[dict[str, Any], int]] = []
    cov_days = 0
    for wb in w_boxes:
        s_t = max(d_t0, wb["t0"])
        e_t = min(d_t1, wb["t1"])
        if e_t >= s_t:
            inter = int((e_t - s_t).days) + 1
            touched.append((wb, inter))
            cov_days += inter

    overlap_pct = round(min(cov_days, d_days) / d_days * 100.0, 1)
    if len(touched) >= 2:
        status = "mismatch"
        reason = f"日线箱体跨越 {len(touched)} 个周线结构区间（周线上结构不一致）"
    elif not touched or overlap_pct < 50.0:
        status = "mismatch"
        reason = f"日线箱体落于周线空档（时间重合率仅 {overlap_pct}%）"
    elif overlap_pct >= 95.0:
        status = "match"
        reason = "日线箱体完整落入同一周线结构区间"
    else:
        status = "partial"
        reason = f"仅首尾延伸超出单一周线区间（重合率 {overlap_pct}%），无结构性分歧"

    matched_span = (
        [str(touched[0][0]["t0"].date()), str(touched[0][0]["t1"].date())]
        if len(touched) == 1 else None
    )
    return {
        "status": status,
        "label": RECONCILE_LABELS[status],
        "reason": reason,
        "overlap_pct": overlap_pct,
        "weekly_bars": w_count,
        "daily_span": [str(d_t0.date()), str(d_t1.date())],
        "matched_weekly_span": matched_span,
    }


def analyze_stock_structure(
    df: pd.DataFrame,
    *,
    risk_budget_yuan: float = 10000.0,
    min_space_risk: float = 2.0,
    left: int = 3,
    right: int = 2,
) -> dict[str, Any]:
    """返回截至最新交易日的完整结构分析快照（供 AI 智能体、AI 助手与前端画线消费）。"""
    if df is None or df.empty:
        return {"available": False, "reason": "缺少日线行情数据"}

    work = df.copy()
    dates = (
        list(work["date"]) if "date" in work.columns
        else list(work["trade_date"]) if "trade_date" in work.columns
        else list(work.index)
    )
    enriched = compute_structure_series(work, left=left, right=right, min_space_risk=min_space_risk)

    open_ = pd.to_numeric(work["open"], errors="coerce").to_numpy(dtype=np.float64) if "open" in work.columns else pd.to_numeric(work["close"], errors="coerce").to_numpy(dtype=np.float64)
    high = pd.to_numeric(work["high"], errors="coerce").to_numpy(dtype=np.float64)
    low = pd.to_numeric(work["low"], errors="coerce").to_numpy(dtype=np.float64)
    close = pd.to_numeric(work["close"], errors="coerce").to_numpy(dtype=np.float64)
    vol = pd.to_numeric(work["vol"], errors="coerce").to_numpy(dtype=np.float64) if "vol" in work.columns else np.zeros_like(close)
    turnover_rate = pd.to_numeric(work["turnover_rate"], errors="coerce").to_numpy(dtype=np.float64) if "turnover_rate" in work.columns else None
    cyq = compute_cyq_distribution(open_, high, low, close, vol, turnover_rate)

    last = enriched.iloc[-1]
    last_close = float(close[-1])

    def _clean(v: Any, nd: int = 4) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return round(f, nd) if math.isfinite(f) else None

    r_upper = _clean(last.get("struct_r_upper"))
    r_lower = _clean(last.get("struct_r_lower"))
    s_upper = _clean(last.get("struct_s_upper"))
    s_lower = _clean(last.get("struct_s_lower"))
    thrust_low = _clean(last.get("thrust_low"))
    rebound_high = _clean(last.get("last_rebound_high"))

    weekly = _weekly_horizon_levels(work)
    # 若日线附近没有有效阻力，补查周线远期最近一道阻力（不跨越、不合并）
    next_r = _clean(last.get("next_resistance_lower"))
    if next_r is None and weekly["resistances"]:
        next_r = weekly["resistances"][0]["price"]

    hist_max = float(np.nanmax(high)) if len(high) else last_close
    headroom_status = "unknown_ath" if (next_r is None and last_close >= hist_max * 0.995) else ("known" if next_r is not None else "unknown")

    inv_candidates = [v for v in (thrust_low, s_lower, r_lower) if v is not None and v < last_close * 0.998]
    p_invalid = max(inv_candidates) if inv_candidates else None

    sr_ratio = None
    max_entry = None
    max_shares_100 = 0
    if p_invalid is not None and last_close > p_invalid:
        risk_per_share = last_close - p_invalid
        max_shares_100 = int((risk_budget_yuan / risk_per_share) // 100) * 100
        if next_r is not None and next_r > last_close:
            sr_ratio = round((next_r - last_close) / risk_per_share, 2)
            max_entry = round((next_r + min_space_risk * p_invalid) / (1.0 + min_space_risk), 2)

    state_key = str(last.get("structure_state") or "broken_undecided_range")
    confirm_status = str(last.get("confirm_status") or "provisional")
    confirm_label = CONFIRM_LABELS.get(confirm_status, confirm_status)
    pivot_100 = round((last_close / r_upper) * 100.0, 2) if (r_upper and r_upper > 0) else None

    adj_col = pd.to_numeric(work["adj_factor"], errors="coerce").to_numpy(dtype=np.float64) if "adj_factor" in work.columns else None
    seg_ids, breakpoints = _detect_breakpoints(
        dates,
        adj_col,
        open_,
        close,
        vol,
        adjusted_mode=str(work.attrs.get("adjusted_mode") or "unknown"),
    )
    cur_seg = int(seg_ids[-1]) if len(seg_ids) else 0
    seg_indices = [idx for idx, s in enumerate(seg_ids) if int(s) == cur_seg]
    seg_start_date = str(dates[seg_indices[0]]) if seg_indices else str(dates[0])

    # 计算当前活跃支撑/阻力箱体的实际时间跨度（不拉回整段起点，聚焦当前平台区间供周/日对账）
    all_ph, all_pl = _extract_pivots(high, low, left=left, right=right)
    cutoff = len(work) - 1 - right
    seg_ph = [p for p in all_ph if p <= cutoff and int(seg_ids[p]) == cur_seg]
    seg_pl = [p for p in all_pl if p <= cutoff and int(seg_ids[p]) == cur_seg]
    atr_arr = talib.ATR(high, low, close, timeperiod=14) if len(work) >= 15 else np.full(len(work), np.nan)
    last_atr = float(atr_arr[-1]) if len(atr_arr) and np.isfinite(atr_arr[-1]) and atr_arr[-1] > 0 else last_close * 0.015
    box_tol = last_atr * 2.0
    r_cls = _cluster_pivots(seg_ph, high, box_tol, segment_ids=seg_ids) if seg_ph else []
    s_cls = _cluster_pivots(seg_pl, low, box_tol, segment_ids=seg_ids) if seg_pl else []
    best_r = next((cl for cl in r_cls if len(cl) >= 2), r_cls[0] if r_cls else [])
    best_s = next((cl for cl in s_cls if len(cl) >= 2), s_cls[0] if s_cls else [])
    active_indices = sorted(set(best_r + best_s))

    daily_span_dates = None
    if len(active_indices) >= 2 and r_upper and s_lower:
        daily_span_dates = (dates[active_indices[0]], dates[-1])
    elif r_upper and s_lower and seg_indices:
        daily_span_dates = (dates[seg_indices[0]], dates[-1])
    timeframe_reconciliation = _reconcile_daily_weekly_time(work, daily_span_dates)

    return {
        "available": True,
        "trade_date": str(dates[-1]),
        "last_close": round(last_close, 4),
        "adjusted_mode": str(work.attrs.get("adjusted_mode") or "unknown"),
        "close_in_range_pct": _clean(last.get("close_in_range"), 1),
        "gap_open_fade": bool(float(last.get("gap_open_fade") or 0) > 0.5),
        "resistance_zone": {"lower": r_lower, "upper": r_upper} if (r_lower and r_upper) else None,
        "support_zone": {"lower": s_lower, "upper": s_upper} if (s_lower and s_upper) else None,
        "box_mid": _clean(last.get("struct_box_mid")),
        "box_pos_pct": _clean(last.get("struct_box_pos"), 1),
        "thrust_low": thrust_low,
        "last_rebound_high": rebound_high,
        "weekly_horizon": weekly,
        "timeframe_reconciliation": timeframe_reconciliation,
        "breakpoints": breakpoints,
        "latest_segment_start_date": seg_start_date,
        "confirm_status": confirm_status,
        "confirm_label": confirm_label,
        "volume_profile_peaks": cyq["peaks"] if cyq else _approx_volume_profile(open_, high, low, close, vol),
        "cyq": cyq,
        "unfilled_gaps": _detect_unfilled_gaps(dates, high, low),
        "pivot_100": pivot_100,
        "next_resistance_lower": next_r,
        "headroom_status": headroom_status,
        "invalidation_ref": p_invalid,
        "space_risk_ratio": sr_ratio,
        "max_entry_price": max_entry,
        "max_shares_100": max_shares_100,
        "risk_budget_yuan": risk_budget_yuan,
        "structure_state": state_key,
        "structure_state_label": STATE_LABELS.get(state_key, state_key),
    }


def compute_peer_norm_series(
    price_map: dict[str, pd.Series],
    *,
    pivot_map: dict[str, float] | None = None,
) -> dict[str, dict[str, Any]]:
    """计算同类/大盘「100 基准线」：Pivot-100（相对各自突破位）与 Rel-100（统一起点相对强弱）。"""
    out: dict[str, dict[str, Any]] = {}
    for code, s in price_map.items():
        clean = pd.to_numeric(s, errors="coerce").dropna()
        if clean.empty:
            continue
        first_px = float(clean.iloc[0])
        last_px = float(clean.iloc[-1])
        rel_100 = round((last_px / first_px) * 100.0, 2) if first_px > 0 else None
        piv = pivot_map.get(code) if pivot_map else None
        piv_100 = round((last_px / piv) * 100.0, 2) if (piv and piv > 0) else None
        out[code] = {
            "last_close": round(last_px, 4),
            "rel_100": rel_100,
            "pivot_100": piv_100,
            "above_pivot": bool(piv_100 is not None and piv_100 > 100.0),
        }
    return out


async def load_qfq_daily_frame(db: Any, ts_code: str, *, limit: int = 210) -> pd.DataFrame:
    """从数据库读取日线并按 StockAdjFactor 实时转换为前复权（QFQ）；附带换手率供 CYQ 筹码计算。"""
    from sqlalchemy import desc, select
    from app.models.market import StockAdjFactor, StockDaily, StockDailyBasic

    rows = list(reversed((await db.execute(
        select(StockDaily)
        .where(StockDaily.ts_code == ts_code)
        .order_by(desc(StockDaily.trade_date))
        .limit(limit)
    )).scalars().all()))
    if not rows:
        return pd.DataFrame()

    start_d, end_d = rows[0].trade_date, rows[-1].trade_date
    adj_rows = (await db.execute(
        select(StockAdjFactor.trade_date, StockAdjFactor.adj_factor)
        .where(StockAdjFactor.ts_code == ts_code, StockAdjFactor.trade_date >= start_d, StockAdjFactor.trade_date <= end_d)
    )).all()
    adj_map = {r[0]: float(r[1]) for r in adj_rows if r[1] is not None}

    tr_rows = (await db.execute(
        select(StockDailyBasic.trade_date, StockDailyBasic.turnover_rate)
        .where(StockDailyBasic.ts_code == ts_code, StockDailyBasic.trade_date >= start_d, StockDailyBasic.trade_date <= end_d)
    )).all()
    tr_map = {r[0]: float(r[1]) for r in tr_rows if r[1] is not None}

    records = [
        {
            "date": r.trade_date,
            "open": float(r.open or 0),
            "high": float(r.high or 0),
            "low": float(r.low or 0),
            "close": float(r.close or 0),
            "vol": float(r.vol or 0),
            "amount": float(r.amount or 0),
            "turnover_rate": tr_map.get(r.trade_date, np.nan),
            "adj_factor": adj_map.get(r.trade_date, np.nan),
        }
        for r in rows
    ]
    df = pd.DataFrame(records)
    factors = pd.to_numeric(df["adj_factor"], errors="coerce").dropna()
    if factors.empty or float(factors.iloc[-1]) <= 0:
        df.attrs["adjusted_mode"] = "unadjusted_warning"
        return df

    latest_f = float(factors.iloc[-1])
    ratio = (pd.to_numeric(df["adj_factor"], errors="coerce").ffill().bfill() / latest_f).fillna(1.0)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col] * ratio
    df.attrs["adjusted_mode"] = "qfq"
    return df


def format_structure_summary(snap: dict[str, Any], ts_code: str = "") -> str:
    """将 analyze_stock_structure 结果整理成可读、可逐字引用的结构事实摘要。"""
    if not snap or not snap.get("available"):
        return ""

    adj_label = "前复权(QFQ)" if snap.get("adjusted_mode") == "qfq" else "未复权（缺 adj_factor，注意除权缺口）"
    lines = [f"【因果价格结构与风控基线{' — ' + ts_code if ts_code else ''}】（截至 {snap['trade_date']}；{adj_label}）"]
    lines.append(
        f"- 走势五态：{snap.get('structure_state_label')}（{snap.get('structure_state')}；"
        f"结构确认度：{snap.get('confirm_label') or '暂定'}）；"
        f"最新收盘 {snap['last_close']:.2f}；"
        f"日内收盘强度 CIR={snap['close_in_range_pct']}%"
        + ("【高开假阴线预警】" if snap.get("gap_open_fade") else "")
    )
    bps = snap.get("breakpoints") or []
    if bps:
        bp_txt = "、".join(f"{b['date']}({b['detail']})" for b in bps[-3:])
        lines.append(f"- 停牌/除权断点隔离：检测到 {len(bps)} 处断点（{bp_txt}），断点两侧绝不跨段聚类，当前段起点 {snap.get('latest_segment_start_date')}")
    if snap.get("resistance_zone"):
        rz = snap["resistance_zone"]
        piv_note = f"Pivot-100={snap['pivot_100']}" if snap.get("pivot_100") else "未突破"
        lines.append(f"- 因果阻力窄带：{rz['lower']:.2f} ~ {rz['upper']:.2f}（{piv_note}）")
    if snap.get("support_zone"):
        sz = snap["support_zone"]
        lines.append(f"- 因果支撑窄带：{sz['lower']:.2f} ~ {sz['upper']:.2f}")
    if snap.get("box_mid") is not None and snap.get("box_pos_pct") is not None:
        lines.append(f"- 平台算术中线：{snap['box_mid']:.2f}（当前位于箱体 {snap['box_pos_pct']}% 位置，仅作位置参考）")
    if snap.get("thrust_low") is not None or snap.get("last_rebound_high") is not None:
        lines.append(
            f"- 趋势结构锚点：推动低点 thrust_low={snap.get('thrust_low') or '—'}；"
            f"前重要反弹高点 last_rebound_high={snap.get('last_rebound_high') or '—'}"
        )
    if snap.get("next_resistance_lower") is not None:
        lines.append(
            f"- 上方与空间预算：最近阻力下沿 next_resistance_lower={snap['next_resistance_lower']:.2f}，"
            f"失效基准={snap.get('invalidation_ref') or '—'}，"
            f"Space/Risk={snap.get('space_risk_ratio') or '—'}，"
            f"k=2 追高上限 P_max={snap.get('max_entry_price') or '—'}，"
            f"单笔风险预算 {snap.get('risk_budget_yuan', 10000):.0f} 元整手上限 Q_max={snap.get('max_shares_100', 0)} 股"
        )
    else:
        lines.append(
            f"- 上方与空间预算：最近上方阻力状态={snap.get('headroom_status')}（创区间高点且无历史参照时记未知），"
            f"失效基准={snap.get('invalidation_ref') or '—'}，整手上限={snap.get('max_shares_100', 0)} 股"
        )
    wh = snap.get("weekly_horizon") or {}
    if wh.get("resistances") or wh.get("supports"):
        res_s = "、".join(f"{x['price']:.2f}({x['date']})" for x in wh.get("resistances", [])) or "暂无"
        sup_s = "、".join(f"{x['price']:.2f}({x['date']})" for x in wh.get("supports", [])) or "暂无"
        lines.append(f"- 周线远界（不与日线合并）：阻力 {res_s}；支撑 {sup_s}")
    tr = snap.get("timeframe_reconciliation")
    if tr:
        lines.append(f"- 日/周级别时间对账：{tr.get('label')}（{tr.get('status')}）— {tr.get('reason')}")
    cyq = snap.get("cyq")
    if cyq:
        lines.append(
            f"- CYQ 筹码分布（{'真实换手率' if cyq.get('used_real_turnover') else '量能估算'}衰减）："
            f"获利盘 {cyq['benefit_part']:.1f}%，平均成本 {cyq['avg_cost']:.2f}，"
            f"70%筹码 [{cyq['cost_70_low']:.2f}~{cyq['cost_70_high']:.2f}] (集中度 {cyq['conc_70_pct']:.1f}%)，"
            f"90%集中度 {cyq['conc_90_pct']:.1f}%"
        )
    vp = snap.get("volume_profile_peaks") or []
    if vp:
        lines.append("- 筹码/成交密集峰：" + "、".join(f"{p['lower']:.2f}~{p['upper']:.2f}({p['vol_share_pct']}%)" for p in vp))
    gaps = snap.get("unfilled_gaps") or []
    if gaps:
        lines.append("- 未回补跳空缺口：" + "、".join(f"{g['date']} {'上跳' if g['direction']=='up' else '下跳'}[{g['lower']:.2f}~{g['upper']:.2f}]" for g in gaps))
    return "\n".join(lines)

