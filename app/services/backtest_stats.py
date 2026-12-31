"""回测高级统计检验与未来函数核查（纯 NumPy / math 实现，零额外重依赖）。

核心能力：
1. Newey-West (HAC) 稳健 t 值：修正日收益自相关导致的普通 t 值虚高；
2. Benjamini-Hochberg (BH) 多重检验 FDR 校正：控制多次调参 / 多标的试错假阳性；
3. Deflated Sharpe Ratio (DSR)：按试错次数与收益偏度/峰度校正夏普显著性概率；
4. 未来函数双重核查：每笔交易信号日<=入场日<=出场日硬核查 + 截断未来行情重算抽样比对。
"""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
import pandas as pd


def norm_cdf(z: float) -> float:
    """标准正态分布 CDF。"""
    if not math.isfinite(z):
        return 1.0 if z > 0 else 0.0
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Acklam 近似逆标准正态分位数（p ∈ (0, 1)）。"""
    if p <= 0.0:
        return -8.0
    if p >= 1.0:
        return 8.0
    if abs(p - 0.5) < 1e-15:
        return 0.0

    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)
    p_low = 0.02425
    p_high = 1.0 - p_low

    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def newey_west_t_stat(returns: np.ndarray | pd.Series, *, lags: int | None = None) -> float:
    """计算均值日收益（相对于无风险日利率前需由调用方先扣除）的 Newey-West HAC 稳健 t 值。"""
    arr = np.asarray(returns, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 5:
        return 0.0
    mu = float(np.mean(arr))
    resid = arr - mu
    gamma0 = float(np.dot(resid, resid) / n)
    if gamma0 <= 1e-16:
        return 0.0

    max_lag = int(max(1, min(n // 4, round(4.0 * ((n / 100.0) ** (2.0 / 9.0)))))) if lags is None else max(0, int(lags))
    lrv = gamma0
    for k in range(1, max_lag + 1):
        weight = 1.0 - k / (max_lag + 1.0)
        cov_k = float(np.dot(resid[k:], resid[:-k]) / n)
        lrv += 2.0 * weight * cov_k

    lrv = max(lrv, 1e-16)
    se = math.sqrt(lrv / n)
    return round(float(mu / se), 4) if se > 0 else 0.0


def two_sided_p_from_t(t_stat: float) -> float:
    return float(max(0.0, min(1.0, 2.0 * (1.0 - norm_cdf(abs(t_stat))))))


def benjamini_hochberg(p_values: list[float], alpha: float = 0.05) -> dict[str, Any]:
    """Benjamini-Hochberg (FDR) 多重检验校正，返回校正 q 值和通过索引。"""
    m = len(p_values)
    if m == 0:
        return {"alpha": alpha, "m": 0, "q_values": [], "rejected": [], "passed_count": 0}

    clean = [min(1.0, max(0.0, float(p))) for p in p_values]
    order = sorted(range(m), key=lambda idx: clean[idx])
    q_sorted = [0.0] * m
    running_min = 1.0
    for rank_rev in range(m - 1, -1, -1):
        rank = rank_rev + 1
        raw_q = clean[order[rank_rev]] * m / rank
        running_min = min(running_min, raw_q)
        q_sorted[rank_rev] = min(1.0, running_min)

    q_values = [0.0] * m
    for pos, orig_idx in enumerate(order):
        q_values[orig_idx] = round(q_sorted[pos], 6)

    rejected = [q <= alpha for q in q_values]
    return {
        "alpha": alpha,
        "m": m,
        "q_values": q_values,
        "rejected": rejected,
        "passed_count": sum(1 for r in rejected if r),
    }


def deflated_sharpe_ratio(
    annual_sharpe: float,
    returns: np.ndarray | pd.Series,
    *,
    num_trials: int = 1,
    annual_days: int = 252,
) -> float:
    """Bailey & López de Prado Deflated Sharpe Ratio (DSR ∈ [0, 1])。

    考虑试错次数 num_trials、样本期数以及日收益偏度/超额峰度后的年化夏普真实显著概率。
    """
    arr = np.asarray(returns, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 10:
        return 0.0

    # 使用单期非年化夏普参与方差公式（Bailey & López de Prado 2014）
    sr = float(annual_sharpe) / math.sqrt(float(annual_days))
    mu = float(np.mean(arr))
    std = float(np.std(arr, ddof=1))
    if std <= 1e-12:
        return 0.0

    z = (arr - mu) / std
    skew = float(np.mean(z ** 3))
    kurt = float(np.mean(z ** 4))  # 总峰度（正态=3）

    trials = max(1, int(num_trials))
    if trials == 1:
        sr0 = 0.0
    else:
        euler_gamma = 0.5772156649015329
        # 独立标准正态试错中最大期望值的极值近似，再按年化样本方差缩放
        z1 = norm_ppf(1.0 - 1.0 / trials)
        z2 = norm_ppf(1.0 - 1.0 / (trials * math.e))
        e_max_z = (1.0 - euler_gamma) * z1 + euler_gamma * z2
        sr_var_annual = max(1.0 / float(annual_days), 1.0 / max(n, 2))
        sr0 = e_max_z * math.sqrt(sr_var_annual) / math.sqrt(float(annual_days))

    denom_sq = max(1e-10, 1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr ** 2))
    stat = ((sr - sr0) * math.sqrt(max(n - 1, 1))) / math.sqrt(denom_sq)
    return round(norm_cdf(stat), 4)


def check_truncation_no_lookahead(
    df: pd.DataFrame,
    signal_fn: Callable[[pd.DataFrame], pd.Series],
    *,
    cut_ratios: tuple[float, ...] = (0.5, 0.75),
) -> dict[str, Any]:
    """截断重算未来函数抽样核查：在多个历史截点删除未来行情并重算信号，验证截点前信号完全一致。"""
    if len(df) < 30:
        return {"checked": False, "passed": True, "detail": "样本不足 30 日，跳过截断重算"}

    full_sig = signal_fn(df.copy()).fillna(0).to_numpy()
    mismatches: list[str] = []
    cuts_checked: list[int] = []

    for ratio in cut_ratios:
        cut_len = int(len(df) * ratio)
        if cut_len < 20 or cut_len >= len(df):
            continue
        cuts_checked.append(cut_len)
        sub_sig = signal_fn(df.iloc[:cut_len].copy()).fillna(0).to_numpy()
        if len(sub_sig) != cut_len:
            mismatches.append(f"截点 {cut_len} 长度不一致")
            continue
        diff_idx = np.flatnonzero(sub_sig != full_sig[:cut_len])
        if len(diff_idx) > 0:
            first_bad = df.index[int(diff_idx[0])]
            mismatches.append(f"截点 {cut_len}/{len(df)} 处有 {len(diff_idx)} 日信号变化（首例 {first_bad}）")

    passed = len(mismatches) == 0
    detail = (
        f"抽样截断核查通过（截点 {', '.join(str(c) for c in cuts_checked)}/{len(df)} 无未来函数漂移）"
        if passed
        else "；".join(mismatches)
    )
    return {"checked": bool(cuts_checked), "passed": passed, "cuts": cuts_checked, "detail": detail}


def check_trade_causality(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """硬核查每笔交易时点因果顺序：signal_date <= entry <= exit。"""
    bad: list[str] = []
    for i, t in enumerate(trades):
        sig_d = str(t.get("signal_date") or "")
        ent_d = str(t.get("entry") or "")
        ext_d = str(t.get("exit") or "")
        if ent_d and ext_d and ent_d > ext_d:
            bad.append(f"第{i + 1}笔入场 {ent_d} > 出场 {ext_d}")
        if sig_d and ent_d and sig_d > ent_d:
            bad.append(f"第{i + 1}笔信号日 {sig_d} > 入场 {ent_d}")
    return {
        "passed": len(bad) == 0,
        "checked_trades": len(trades),
        "detail": f"共核查 {len(trades)} 笔成交，时序因果合法" if not bad else "；".join(bad[:3]),
    }


def check_signal_redraw_gone(
    df: pd.DataFrame,
    signal_fn: Callable[[pd.DataFrame], pd.Series],
    *,
    trades: list[dict[str, Any]] | None = None,
    max_checkpoints: int = 24,
) -> dict[str, Any]:
    """逐根因果重放检测结构/信号重绘（gone）：统计截断当根发出的信号在完整序列下被改写撤销的数量及涉成交笔数。"""
    if len(df) < 30:
        return {"checked": False, "passed": True, "gone_count": 0, "gone_traded": 0, "detail": "样本不足 30 日，跳过重绘核查"}

    full_sig = signal_fn(df.copy()).fillna(0).to_numpy()
    idx_list = list(df.index)
    date_to_pos = {str(d): i for i, d in enumerate(idx_list)}

    trade_sig_indices: set[int] = set()
    for t in (trades or []):
        sd = str(t.get("signal_date") or "")
        if sd in date_to_pos and date_to_pos[sd] >= 20:
            trade_sig_indices.add(date_to_pos[sd])

    step = max(1, (len(df) - 20) // max(1, max_checkpoints))
    sample_indices = set(range(20, len(df) - 1, step))
    checkpoints = sorted((trade_sig_indices | sample_indices))[:40]

    gone_dates: list[str] = []
    gone_traded = 0
    for pos in checkpoints:
        if pos < 20 or pos >= len(df):
            continue
        sub_sig = signal_fn(df.iloc[: pos + 1].copy()).fillna(0).to_numpy()
        if len(sub_sig) <= pos:
            continue
        live_v = float(sub_sig[pos])
        final_v = float(full_sig[pos])
        if live_v != 0.0 and final_v != live_v:
            gone_dates.append(str(idx_list[pos]))
            if pos in trade_sig_indices:
                gone_traded += 1

    gone_count = len(gone_dates)
    passed = gone_count == 0 and gone_traded == 0
    detail = (
        f"已核查 {len(checkpoints)} 个因果检查点，信号无重绘改写 (gone=0)"
        if passed
        else f"检出 {gone_count} 处信号重绘 (gone_traded={gone_traded}，首例 {gone_dates[0]})"
    )
    return {
        "checked": bool(checkpoints),
        "passed": passed,
        "gone_count": gone_count,
        "gone_traded": gone_traded,
        "detail": detail,
    }
