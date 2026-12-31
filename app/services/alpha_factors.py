"""纯本地开源量化因子引擎（Alpha101 子集 + Qlib/经典风格因子，零未来函数）。

所有因子仅依赖本地前复权日线 OHLCV 与成交额数据，不做外部商业平台调用：
- 单股时序计算：compute_alpha_factors_df(df)
- 横截面去极值与标准化：winsorize_mad_zscore(series)
- 预置多因子组合模板：ALPHA_PORTFOLIO_PRESETS
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

ALPHA_FACTOR_META: list[dict[str, Any]] = [
    {
        "key": "alpha_006",
        "label": "Alpha#006 开盘量价背离",
        "category": "量价反转",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "-corr(open, vol, 10)",
    },
    {
        "key": "alpha_012",
        "label": "Alpha#012 放量缩量反转",
        "category": "量价反转",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "sign(Δvol) * (-Δclose/close)",
    },
    {
        "key": "alpha_024",
        "label": "Alpha#024 长周期低位反转",
        "category": "量价反转",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "均线平缓时取 -(close-low60)/close，否则 -3日涨幅",
    },
    {
        "key": "alpha_033",
        "label": "Alpha#033 日内开收反转",
        "category": "短线反转",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "-(close - open) / close",
    },
    {
        "key": "alpha_041",
        "label": "Alpha#041 几何重心与均价差",
        "category": "日内结构",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "(sqrt(high*low) - vwap) / close",
    },
    {
        "key": "alpha_053",
        "label": "Alpha#053 强弱收盘位置变化",
        "category": "量价反转",
        "source": "Alpha101",
        "default_dir": 1,
        "formula": "-Δ9日(((close-low)-(high-close))/(high-low))",
    },
    {
        "key": "mom_20",
        "label": "20日价格动量(%)",
        "category": "动量",
        "source": "开源风格",
        "default_dir": 1,
        "formula": "(close / close[t-20] - 1) * 100",
    },
    {
        "key": "mom_60_10",
        "label": "60日剔近10日中线动量(%)",
        "category": "动量",
        "source": "开源风格",
        "default_dir": 1,
        "formula": "(close[t-10] / close[t-60] - 1) * 100",
    },
    {
        "key": "rev_5",
        "label": "5日短期超跌反转(%)",
        "category": "短线反转",
        "source": "开源风格",
        "default_dir": 1,
        "formula": "-(close / close[t-5] - 1) * 100",
    },
    {
        "key": "vol_20",
        "label": "20日日收益波动率(%)",
        "category": "波动率",
        "source": "开源风格",
        "default_dir": -1,
        "formula": "std(ret, 20) * 100（低波通常负向加分）",
    },
    {
        "key": "illiq_20",
        "label": "20日Amihud非流动性",
        "category": "流动性",
        "source": "开源风格",
        "default_dir": -1,
        "formula": "mean(|ret| / 成交额亿元, 20)",
    },
    {
        "key": "turn_bias_20",
        "label": "20日放量偏离比",
        "category": "量能",
        "source": "开源风格",
        "default_dir": 1,
        "formula": "vol / mean(vol, 20)",
    },
]

ALPHA_FACTOR_MAP: dict[str, dict[str, Any]] = {f["key"]: f for f in ALPHA_FACTOR_META}

ALPHA_PORTFOLIO_PRESETS: list[dict[str, Any]] = [
    {
        "key": "alpha101_rev_balance",
        "label": "Alpha101 量价反转均衡",
        "rebalance_days": 5,
        "top_n": 3,
        "sizing_mode": "equal",
        "factors": [
            {"factor_key": "alpha_006", "weight": 1.0},
            {"factor_key": "alpha_012", "weight": 1.0},
            {"factor_key": "alpha_041", "weight": 1.0},
            {"factor_key": "alpha_053", "weight": 1.0},
            {"factor_key": "vol_20", "weight": -0.5},
        ],
    },
    {
        "key": "low_vol_momentum",
        "label": "低波+中线动量稳健",
        "rebalance_days": 10,
        "top_n": 3,
        "sizing_mode": "inv_vol",
        "factors": [
            {"factor_key": "mom_60_10", "weight": 1.0},
            {"factor_key": "vol_20", "weight": -1.0},
            {"factor_key": "turn_bias_20", "weight": 0.5},
        ],
    },
    {
        "key": "short_mean_reversion",
        "label": "短周期超跌+流动性过滤",
        "rebalance_days": 5,
        "top_n": 3,
        "sizing_mode": "equal",
        "factors": [
            {"factor_key": "rev_5", "weight": 1.0},
            {"factor_key": "alpha_024", "weight": 0.8},
            {"factor_key": "illiq_20", "weight": -0.5},
        ],
    },
]


def _estimate_vwap(
    open_s: pd.Series,
    high_s: pd.Series,
    low_s: pd.Series,
    close_s: pd.Series,
    vol_s: pd.Series,
    amount_s: pd.Series | None,
) -> pd.Series:
    """估算成交均价 VWAP，自动兼容 Tushare(千元/手) 与标准元口径并在异常时回退典型价。"""
    typical = (high_s + low_s + close_s) / 3.0
    if amount_s is None:
        return typical

    valid_v = (vol_s > 0) & (amount_s > 0) & (close_s > 0)
    if not valid_v.any():
        return typical

    raw_ratio = (amount_s / vol_s.replace(0, np.nan))
    tushare_vwap = raw_ratio * 10.0
    err_tushare = ((tushare_vwap / close_s.replace(0, np.nan)) - 1.0).abs().median()
    err_raw = ((raw_ratio / close_s.replace(0, np.nan)) - 1.0).abs().median()

    if pd.notna(err_tushare) and err_tushare <= 0.35:
        cand = tushare_vwap
    elif pd.notna(err_raw) and err_raw <= 0.35:
        cand = raw_ratio
    else:
        cand = typical
    return cand.where(valid_v & cand.notna(), typical)


def compute_alpha_factors_df(df: pd.DataFrame) -> pd.DataFrame:
    """为单只股票日线 DataFrame 向量化计算 12 个纯本地开源 Alpha/风格因子（严格因果）。"""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else pd.DataFrame(index=df.index)

    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce") if "open" in df.columns else close
    high = pd.to_numeric(df["high"], errors="coerce") if "high" in df.columns else close
    low = pd.to_numeric(df["low"], errors="coerce") if "low" in df.columns else close
    vol = pd.to_numeric(df["vol"], errors="coerce") if "vol" in df.columns else pd.Series(0.0, index=df.index)
    amount = pd.to_numeric(df["amount"], errors="coerce") if "amount" in df.columns else None

    out = pd.DataFrame(index=df.index)
    close_safe = close.replace(0, np.nan)
    vol_pos = vol.where(vol > 0, np.nan)
    vwap = _estimate_vwap(open_, high, low, close, vol, amount)

    # Alpha101 子集（量纲归一化到收益率/比值空间，保证不同股价可横截面直接比较）
    out["alpha_006"] = -1.0 * open_.rolling(10, min_periods=5).corr(vol)
    out["alpha_012"] = np.sign(vol.diff(1)) * (-close.pct_change(1) * 100.0)

    ma60 = close.rolling(60, min_periods=15).mean()
    ma_slope = ma60.diff(20) / ma60.shift(20).replace(0, np.nan)
    low60 = low.rolling(60, min_periods=15).min()
    out["alpha_024"] = np.where(
        ma_slope.fillna(0.0) <= 0.05,
        -(close - low60) / close_safe,
        -close.pct_change(3),
    )

    out["alpha_033"] = -(close - open_) / close_safe
    geom_mid = np.sqrt(np.maximum(high * low, 0.0))
    out["alpha_041"] = (geom_mid - vwap) / close_safe

    span = (high - low).replace(0, np.nan)
    close_loc = ((close - low) - (high - close)) / span
    out["alpha_053"] = -close_loc.diff(9)

    # 开源风格与量价因子
    out["mom_20"] = (close / close.shift(20) - 1.0) * 100.0
    out["mom_60_10"] = (close.shift(10) / close.shift(60) - 1.0) * 100.0
    out["rev_5"] = -(close / close.shift(5) - 1.0) * 100.0

    ret = close.pct_change(1)
    out["vol_20"] = ret.rolling(20, min_periods=10).std(ddof=0) * 100.0

    if amount is not None and (amount > 0).any():
        amt_yi = (amount / 100000.0).clip(lower=1e-4)
    else:
        amt_yi = ((vol.fillna(0.0) * close.fillna(0.0)) / 1e6).clip(lower=1e-4)
    out["illiq_20"] = (ret.abs() / amt_yi).rolling(20, min_periods=10).mean()
    out["turn_bias_20"] = vol_pos / vol_pos.rolling(20, min_periods=10).mean().replace(0, np.nan)

    return out


def compute_alpha_panel_dates(hist_df: pd.DataFrame, eval_dates: list[Any]) -> pd.DataFrame:
    """面向全市场(5000+股票)一次向量化计算多个评估日的 12 个开源因子横截面面板。

    hist_df 需包含列：ts_code, trade_date, open, high, low, close, vol, amount（及可选 adj_factor）。
    严格按 (ts_code, trade_date) 排序且不跨越停牌空缺，零前视偏差。
    """
    cols = ["ts_code", "trade_date", *[f["key"] for f in ALPHA_FACTOR_META]]
    if hist_df is None or hist_df.empty or not eval_dates:
        return pd.DataFrame(columns=cols)

    df = hist_df.copy()
    df = df.sort_values(["ts_code", "trade_date"]).reset_index(drop=True)
    for col in ("open", "high", "low", "close", "vol", "amount"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    if "adj_factor" in df.columns:
        af = pd.to_numeric(df["adj_factor"], errors="coerce")
        last_af = af.groupby(df["ts_code"], sort=False).transform("last").replace(0, np.nan)
        ratio = (af / last_af).fillna(1.0)
        for col in ("open", "high", "low", "close"):
            df[col] = df[col] * ratio

    g = df.groupby("ts_code", sort=False)
    close_safe = df["close"].replace(0, np.nan)
    vol_pos = df["vol"].where(df["vol"] > 0, np.nan)
    df["_vol_pos"] = vol_pos

    # Alpha#006: 去中心化后用 E[XY]-E[X]E[Y] 向量化滚动相关，兼顾数值精度与5000+股票速度
    oc = df["open"] - g["open"].transform("mean")
    vc = df["vol"] - g["vol"].transform("mean")
    df["_oc"] = oc
    df["_vc"] = vc
    df["_oc_vc"] = oc * vc
    df["_oc2"] = oc * oc
    df["_vc2"] = vc * vc
    g = df.groupby("ts_code", sort=False)
    m_x = g["_oc"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    m_y = g["_vc"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    m_xy = g["_oc_vc"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    m_x2 = g["_oc2"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    m_y2 = g["_vc2"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True)
    cov_xy = m_xy - m_x * m_y
    var_x = (m_x2 - m_x * m_x).clip(lower=0.0)
    var_y = (m_y2 - m_y * m_y).clip(lower=0.0)
    denom = np.sqrt(var_x * var_y).replace(0, np.nan)
    df["alpha_006"] = -cov_xy / denom

    ret1 = g["close"].pct_change(1)
    df["_ret1"] = ret1
    df["alpha_012"] = np.sign(g["vol"].diff(1)) * (-ret1 * 100.0)

    ma60 = g["close"].rolling(60, min_periods=15).mean().reset_index(level=0, drop=True)
    df["_ma60"] = ma60
    g = df.groupby("ts_code", sort=False)
    ma_slope = g["_ma60"].diff(20) / g["_ma60"].shift(20).replace(0, np.nan)
    low60 = g["low"].rolling(60, min_periods=15).min().reset_index(level=0, drop=True)
    df["alpha_024"] = np.where(
        ma_slope.fillna(0.0) <= 0.05,
        -(df["close"] - low60) / close_safe,
        -g["close"].pct_change(3),
    )

    df["alpha_033"] = -(df["close"] - df["open"]) / close_safe
    vwap = _estimate_vwap(df["open"], df["high"], df["low"], df["close"], df["vol"], df["amount"])
    geom_mid = np.sqrt(np.maximum(df["high"] * df["low"], 0.0))
    df["alpha_041"] = (geom_mid - vwap) / close_safe

    span = (df["high"] - df["low"]).replace(0, np.nan)
    df["_cloc"] = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / span
    g = df.groupby("ts_code", sort=False)
    df["alpha_053"] = -g["_cloc"].diff(9)

    df["mom_20"] = (df["close"] / g["close"].shift(20) - 1.0) * 100.0
    df["mom_60_10"] = (g["close"].shift(10) / g["close"].shift(60) - 1.0) * 100.0
    df["rev_5"] = -(df["close"] / g["close"].shift(5) - 1.0) * 100.0
    df["vol_20"] = g["_ret1"].rolling(20, min_periods=10).std(ddof=0).reset_index(level=0, drop=True) * 100.0

    if (df["amount"].fillna(0) > 0).any():
        amt_yi = (df["amount"] / 100000.0).clip(lower=1e-4)
    else:
        amt_yi = ((df["vol"].fillna(0.0) * df["close"].fillna(0.0)) / 1e6).clip(lower=1e-4)
    df["_illiq_day"] = ret1.abs() / amt_yi
    g = df.groupby("ts_code", sort=False)
    df["illiq_20"] = g["_illiq_day"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    vol_ma20 = g["_vol_pos"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    df["turn_bias_20"] = vol_pos / vol_ma20.replace(0, np.nan)

    date_set = set(eval_dates)
    snap = df[df["trade_date"].isin(date_set)]
    return snap[cols].drop_duplicates(subset=["ts_code", "trade_date"]).reset_index(drop=True)


def compute_alpha_panel_snapshot(hist_df: pd.DataFrame, eval_date: Any) -> pd.DataFrame:
    """面向全市场(5000+股票)向量化计算截止 eval_date 的 12 个开源因子横截面快照。"""
    panel = compute_alpha_panel_dates(hist_df, [eval_date])
    if "trade_date" in panel.columns:
        panel = panel.drop(columns=["trade_date"])
    return panel


def winsorize_mad_zscore(series: pd.Series, *, n_mad: float = 3.0) -> pd.Series:
    """聚宽同款横截面预处理：MAD 中位数去极值 + Z-Score 标准化。"""
    s = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
    valid = s.dropna()
    if len(valid) < 2:
        return pd.Series(np.nan, index=s.index, dtype=np.float64)

    med = float(valid.median())
    mad = float((valid - med).abs().median())
    if np.isfinite(mad) and mad > 1e-12:
        scale = 1.4826 * mad
        clipped = valid.clip(lower=med - n_mad * scale, upper=med + n_mad * scale)
    else:
        clipped = valid

    mean = float(clipped.mean())
    std = float(clipped.std(ddof=0))
    if not np.isfinite(std) or std <= 1e-12:
        out = pd.Series(np.nan, index=s.index, dtype=np.float64)
        out.loc[valid.index] = 0.0
        return out

    z = (clipped - mean) / std
    out = pd.Series(np.nan, index=s.index, dtype=np.float64)
    out.loc[valid.index] = z
    return out
