"""A 股 10 大因子横截面 Rank IC 检验与离线数据集导出工具（纯 A 股）"""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.alpha_factors import (
    ALPHA_FACTOR_MAP,
    ALPHA_FACTOR_META,
    compute_alpha_panel_dates,
    compute_alpha_panel_snapshot,
    winsorize_mad_zscore,
)

FACTOR_DEFS: list[tuple[str, str, str]] = [
    ("pe_ttm",         "价值",   "PE(TTM)"),
    ("pb",             "价值",   "市净率 PB"),
    ("circ_mv",        "规模",   "流通市值"),
    ("turnover_rate",  "流动性", "换手率"),
    ("volume_ratio",   "流动性", "量比"),
    ("dv_ttm",         "股息",   "股息率(TTM)"),
    ("rsi14",          "动量",   "RSI14"),
    ("atr14",          "波动率", "ATR14"),
    ("roe_waa",        "质量",   "加权 ROE"),
    ("netprofit_yoy",  "成长",   "净利润同比"),
    ("or_yoy",         "成长",   "营收同比"),
    ("debt_to_assets", "杠杆",   "资产负债率"),
]


def _eval_period_ic_and_spread(df_period: pd.DataFrame, key: str) -> tuple[float | None, float | None, int]:
    """计算单期横截面 Spearman Rank IC 与 五分位多空收益差 (Q5 - Q1, %)。"""
    if key not in df_period.columns:
        return None, None, 0
    sub = df_period[[key, "fwd_ret"]].dropna()
    cnt = len(sub)
    if cnt < 30 or sub[key].nunique() < 5:
        return None, None, cnt
    ic = float(sub[key].rank().corr(sub["fwd_ret"].rank()))
    try:
        bins = pd.qcut(sub[key].rank(method="first"), 5, labels=False)
        q1 = float(sub.loc[bins == 0, "fwd_ret"].mean())
        q5 = float(sub.loc[bins == 4, "fwd_ret"].mean())
        spread = q5 - q1
    except Exception:
        spread = None
    return ic, spread, cnt


async def compute_cross_sectional_ic(
    db: AsyncSession,
    *,
    horizon_days: int = 5,
    eval_date: date | None = None,
    rolling_periods: int = 1,
) -> dict[str, Any]:
    """计算 A 股全市场横截面多因子 Spearman Rank IC、多期滚动 ICIR 与五分位多空差。"""
    days_desc = (
        await db.execute(
            text("SELECT DISTINCT trade_date FROM stock_daily ORDER BY trade_date DESC LIMIT 240")
        )
    ).scalars().all()
    if len(days_desc) <= horizon_days:
        return {
            "eval_date": None,
            "fwd_date": None,
            "horizon_days": horizon_days,
            "rolling_periods": rolling_periods,
            "periods_used": 0,
            "sample_count": 0,
            "factors": [],
            "note": "本地日线交易日样本不足以计算未来收益",
        }

    asc_days = list(reversed(days_desc))
    if eval_date is None:
        last_base_idx = len(asc_days) - 1 - horizon_days
    else:
        candidates = [i for i, d in enumerate(asc_days) if d <= eval_date and i + horizon_days < len(asc_days)]
        if not candidates:
            return {
                "eval_date": str(eval_date),
                "fwd_date": None,
                "horizon_days": horizon_days,
                "rolling_periods": rolling_periods,
                "periods_used": 0,
                "sample_count": 0,
                "factors": [],
                "note": "指定日期后续交易日样本不足",
            }
        last_base_idx = candidates[-1]

    n_periods = max(1, min(int(rolling_periods), 12))
    pairs: list[tuple[date, date]] = []
    for p in range(n_periods):
        b_idx = last_base_idx - p * horizon_days
        if b_idx < 0:
            break
        pairs.append((asc_days[b_idx], asc_days[b_idx + horizon_days]))
    pairs.reverse()
    t0_dates = [p[0] for p in pairs]
    t1_dates = [p[1] for p in pairs]
    first_base_idx = asc_days.index(t0_dates[0])
    hist_start = asc_days[max(0, first_base_idx - 85)] if first_base_idx >= 5 else (t0_dates[0] - timedelta(days=140))

    # 一次性拉取全区间日线 + 复权因子，用于同时提取各期 fwd_ret 与全部开源 Alpha 因子面板
    daily_sql = text("""
        SELECT d.ts_code, d.trade_date, d.open, d.high, d.low, d.close, d.vol, d.amount, af.adj_factor
        FROM stock_daily d
        LEFT JOIN stock_adj_factor af ON af.ts_code = d.ts_code AND af.trade_date = d.trade_date
        WHERE d.trade_date BETWEEN :hist_start AND :max_t1
          AND d.vol > 0 AND d.close > 0
        ORDER BY d.ts_code, d.trade_date
    """)
    daily_rows = (
        await db.execute(daily_sql, {"hist_start": hist_start, "max_t1": t1_dates[-1]})
    ).mappings().all()
    if not daily_rows:
        return {
            "eval_date": str(t0_dates[-1]),
            "fwd_date": str(t1_dates[-1]),
            "horizon_days": horizon_days,
            "rolling_periods": n_periods,
            "periods_used": 0,
            "sample_count": 0,
            "factors": [],
            "note": "交叉样本为空",
        }

    daily_df = pd.DataFrame([dict(r) for r in daily_rows])
    daily_df["close"] = pd.to_numeric(daily_df["close"], errors="coerce")

    # 开源 Alpha 面板只计算截至最后一期基准日 max_t0，严格避免未来截断后信息进入 Alpha 计算
    alpha_hist = daily_df[daily_df["trade_date"] <= t0_dates[-1]]
    alpha_panel = compute_alpha_panel_dates(alpha_hist, t0_dates)

    basic_sql = text("""
        SELECT ts_code, trade_date, pe_ttm, pb, circ_mv, turnover_rate, volume_ratio, dv_ttm
        FROM stock_daily_basic
        WHERE trade_date = ANY(:t0_dates)
    """)
    ind_sql = text("""
        SELECT ts_code, trade_date, rsi14, atr14
        FROM stock_indicator
        WHERE trade_date = ANY(:t0_dates)
    """)
    fina_sql = text("""
        SELECT ts_code, ann_date, end_date, roe_waa, netprofit_yoy, or_yoy, debt_to_assets
        FROM stock_fina_indicator
        WHERE ann_date IS NOT NULL AND ann_date <= :max_t0 AND end_date >= :min_end
        ORDER BY ann_date, end_date
    """)
    basic_rows = (await db.execute(basic_sql, {"t0_dates": t0_dates})).mappings().all()
    ind_rows = (await db.execute(ind_sql, {"t0_dates": t0_dates})).mappings().all()
    fina_rows = (
        await db.execute(fina_sql, {"max_t0": t0_dates[-1], "min_end": t0_dates[0] - timedelta(days=550)})
    ).mappings().all()

    basic_df = pd.DataFrame([dict(r) for r in basic_rows]) if basic_rows else pd.DataFrame(columns=["ts_code", "trade_date"])
    ind_df = pd.DataFrame([dict(r) for r in ind_rows]) if ind_rows else pd.DataFrame(columns=["ts_code", "trade_date"])
    fina_df = pd.DataFrame([dict(r) for r in fina_rows]) if fina_rows else pd.DataFrame()
    if not fina_df.empty:
        fina_df["ann_dt"] = pd.to_datetime(fina_df["ann_date"])
        fina_df = fina_df.sort_values(["ann_dt", "end_date"]).reset_index(drop=True)

    all_factor_meta: list[tuple[str, str, str, str]] = [
        (key, cat, label, "基础/财报") for key, cat, label in FACTOR_DEFS
    ] + [
        (af["key"], af["category"], af["label"], af["source"]) for af in ALPHA_FACTOR_META
    ]

    ic_series: dict[str, list[float]] = {m[0]: [] for m in all_factor_meta}
    spread_series: dict[str, list[float]] = {m[0]: [] for m in all_factor_meta}
    latest_cnt: dict[str, int] = {m[0]: 0 for m in all_factor_meta}
    latest_ic: dict[str, float | None] = {m[0]: None for m in all_factor_meta}
    last_sample_count = 0

    for t0, t1 in pairs:
        p0 = daily_df[daily_df["trade_date"] == t0][["ts_code", "close"]].rename(columns={"close": "c0"})
        p1 = daily_df[daily_df["trade_date"] == t1][["ts_code", "close"]].rename(columns={"close": "c1"})
        frame = p0.merge(p1, on="ts_code", how="inner")
        if frame.empty:
            continue
        frame["fwd_ret"] = (frame["c1"] / frame["c0"] - 1.0) * 100.0
        frame["trade_date"] = t0
        if not basic_df.empty:
            frame = frame.merge(basic_df[basic_df["trade_date"] == t0].drop(columns=["trade_date"]), on="ts_code", how="left")
        if not ind_df.empty:
            frame = frame.merge(ind_df[ind_df["trade_date"] == t0].drop(columns=["trade_date"]), on="ts_code", how="left")
        if not alpha_panel.empty:
            frame = frame.merge(alpha_panel[alpha_panel["trade_date"] == t0].drop(columns=["trade_date"]), on="ts_code", how="left")
        if not fina_df.empty:
            frame["t0_dt"] = pd.to_datetime(t0)
            frame = pd.merge_asof(
                frame.sort_values("t0_dt"),
                fina_df[["ts_code", "ann_dt", "roe_waa", "netprofit_yoy", "or_yoy", "debt_to_assets"]],
                left_on="t0_dt",
                right_on="ann_dt",
                by="ts_code",
                direction="backward",
            )

        for col in [f[0] for f in FACTOR_DEFS]:
            if col in frame.columns:
                frame[col] = pd.to_numeric(frame[col], errors="coerce")

        last_sample_count = len(frame)
        for key, _cat, _lbl, _src in all_factor_meta:
            ic, sp, cnt = _eval_period_ic_and_spread(frame, key)
            if t0 == t0_dates[-1]:
                latest_cnt[key] = cnt
                latest_ic[key] = round(ic, 4) if ic is not None else None
            if ic is not None:
                ic_series[key].append(ic)
            if sp is not None:
                spread_series[key].append(sp)

    results: list[dict[str, Any]] = []
    for key, category, label, source in all_factor_meta:
        ics = ic_series[key]
        sps = spread_series[key]
        if ics:
            ic_mean = float(pd.Series(ics).mean())
            ic_std = float(pd.Series(ics).std(ddof=1)) if len(ics) > 1 else 0.0
            icir = (ic_mean / ic_std) if (len(ics) > 1 and ic_std > 1e-9) else None
            same_sign = sum(1 for v in ics if (v > 0 and ic_mean >= 0) or (v < 0 and ic_mean < 0))
            win_rate = round(same_sign / len(ics) * 100.0, 1)
            rank_ic_out = round(ic_mean, 4)
        else:
            ic_mean = 0.0
            ic_std = None
            icir = None
            win_rate = None
            rank_ic_out = None

        sp_mean = round(float(pd.Series(sps).mean()), 3) if sps else None
        sort_score = abs(icir) if icir is not None else (abs(rank_ic_out) if rank_ic_out is not None else -1.0)
        results.append({
            "key": key,
            "category": category,
            "label": label,
            "source": source,
            "sample_count": latest_cnt[key],
            "rank_ic": rank_ic_out,
            "latest_ic": latest_ic[key],
            "ic_std": round(ic_std, 4) if ic_std is not None and len(ics) > 1 else None,
            "icir": round(icir, 3) if icir is not None else None,
            "win_rate_pct": win_rate,
            "q5_minus_q1_pct": sp_mean,
            "periods_used": len(ics),
            "_sort": sort_score,
            "direction": "正向" if (rank_ic_out is not None and rank_ic_out > 0) else ("负向" if (rank_ic_out is not None and rank_ic_out < 0) else "无"),
        })

    results.sort(key=lambda x: x["_sort"], reverse=True)
    for r in results:
        r.pop("_sort", None)

    return {
        "eval_date": str(t0_dates[-1]),
        "fwd_date": str(t1_dates[-1]),
        "start_eval_date": str(t0_dates[0]),
        "horizon_days": horizon_days,
        "rolling_periods": n_periods,
        "periods_used": len(pairs),
        "sample_count": last_sample_count,
        "factors": results,
    }


async def score_latest_alpha_universe(
    db: AsyncSession,
    *,
    factors: list[dict[str, Any]],
    ts_codes: list[str] | None = None,
    top_n: int = 20,
    min_amount_yi: float = 0.5,
    exclude_st: bool = True,
) -> dict[str, Any]:
    """按最新交易日纯本地开源因子横截面 MAD 去极值+Z-Score 打分，输出当前 Top-N 选股排名。"""
    clean_factors = [
        {"factor_key": str(f["factor_key"]), "weight": float(f.get("weight", 1.0))}
        for f in factors
        if str(f.get("factor_key") or "") in ALPHA_FACTOR_MAP and abs(float(f.get("weight", 0.0))) > 1e-9
    ]
    if not clean_factors:
        raise ValueError("请至少选择 1 个有效开源因子且权重不为 0")

    days_desc = (
        await db.execute(text("SELECT DISTINCT trade_date FROM stock_daily ORDER BY trade_date DESC LIMIT 90"))
    ).scalars().all()
    if not days_desc:
        return {"trade_date": None, "universe_count": 0, "items": [], "note": "本地暂无 A 股日线数据"}

    latest_d = days_desc[0]
    hist_start = days_desc[-1]

    where_extra = ""
    params: dict[str, Any] = {
        "latest_d": latest_d,
        "hist_start": hist_start,
        "min_amt": float(max(0.0, min_amount_yi)) * 100000.0,
    }
    if ts_codes:
        from app.services.stock_analysis.research_tools import normalize_ts_code
        codes_in = [c for raw in ts_codes if (c := normalize_ts_code(raw))]
        if not codes_in:
            raise ValueError("未提供合法 A 股代码")
        where_extra += " AND d.ts_code = ANY(:codes_in)"
        params["codes_in"] = codes_in[:200]
    else:
        where_extra += " AND COALESCE(d.amount, 0) >= :min_amt"
        if exclude_st:
            where_extra += " AND COALESCE(sb.name, '') NOT ILIKE '%ST%'"

    latest_sql = text(f"""
        SELECT d.ts_code, sb.name, sb.industry, d.close, d.pct_chg, d.amount
        FROM stock_daily d
        LEFT JOIN stock_basic sb ON sb.ts_code = d.ts_code
        WHERE d.trade_date = :latest_d AND d.vol > 0 AND d.close > 0 {where_extra}
    """)
    latest_rows = (await db.execute(latest_sql, params)).mappings().all()
    if not latest_rows:
        return {"trade_date": str(latest_d), "universe_count": 0, "items": [], "note": "无满足流动性过滤的标的"}

    meta_df = pd.DataFrame([dict(r) for r in latest_rows])
    codes = meta_df["ts_code"].tolist()
    hist_sql = text("""
        SELECT d.ts_code, d.trade_date, d.open, d.high, d.low, d.close, d.vol, d.amount, af.adj_factor
        FROM stock_daily d
        LEFT JOIN stock_adj_factor af ON af.ts_code = d.ts_code AND af.trade_date = d.trade_date
        WHERE d.trade_date BETWEEN :hist_start AND :latest_d
          AND d.ts_code = ANY(:codes)
          AND d.vol > 0 AND d.close > 0
        ORDER BY d.ts_code, d.trade_date
    """)
    hist_rows = (await db.execute(hist_sql, {"hist_start": hist_start, "latest_d": latest_d, "codes": codes})).mappings().all()
    hist_df = pd.DataFrame([dict(r) for r in hist_rows])
    snap = compute_alpha_panel_snapshot(hist_df, latest_d)
    if snap.empty:
        return {"trade_date": str(latest_d), "universe_count": 0, "items": [], "note": "历史K线长度不足"}

    merged = meta_df.merge(snap, on="ts_code", how="inner")
    comp = pd.Series(0.0, index=merged.index, dtype=np.float64)
    w_sum = pd.Series(0.0, index=merged.index, dtype=np.float64)
    z_cols: dict[str, pd.Series] = {}

    for f in clean_factors:
        fk, fw = f["factor_key"], float(f["weight"])
        if fk not in merged.columns:
            continue
        z = winsorize_mad_zscore(merged[fk])
        z_cols[fk] = z
        ok = z.notna()
        if ok.any():
            comp.loc[ok] += fw * z.loc[ok]
            w_sum.loc[ok] += abs(fw)

    merged["score"] = (comp / w_sum.replace(0, np.nan)).round(4)
    scored = merged.dropna(subset=["score"]).sort_values("score", ascending=False).head(max(1, min(int(top_n), 100)))

    items: list[dict[str, Any]] = []
    for rank_idx, (row_idx, r) in enumerate(scored.iterrows(), start=1):
        f_breakdown = {
            fk: round(float(z_cols[fk].loc[row_idx]), 3)
            for fk in z_cols
            if pd.notna(z_cols[fk].loc[row_idx])
        }
        amt_yi = round(float(r["amount"] or 0.0) / 100000.0, 2)
        items.append({
            "rank": rank_idx,
            "ts_code": r["ts_code"],
            "name": r["name"] or r["ts_code"],
            "industry": r["industry"] or "--",
            "close": round(float(r["close"] or 0.0), 2),
            "pct_chg": round(float(r["pct_chg"] or 0.0), 2) if pd.notna(r["pct_chg"]) else None,
            "amount_yi": amt_yi,
            "score": float(r["score"]),
            "factor_z": f_breakdown,
        })

    return {
        "trade_date": str(latest_d),
        "universe_count": int(len(merged)),
        "items": items,
    }


async def export_a_share_dataset(
    db: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    ts_codes: list[str] | None = None,
    adjust_mode: str = "qfq",
    export_dir: str | Path = "data/exports",
) -> dict[str, Any]:
    """导出 A 股日线、技术指标与复权因子为 Parquet（优先）或 gzip CSV 文件。"""
    params: dict[str, Any] = {"start_date": start_date, "end_date": end_date}
    code_filter = ""
    if ts_codes:
        code_filter = "AND d.ts_code = ANY(:codes)"
        params["codes"] = ts_codes[:200]

    sql = text(f"""
        SELECT
            d.ts_code, d.trade_date,
            d.open, d.high, d.low, d.close, d.pct_chg, d.vol, d.amount,
            af.adj_factor,
            ind.ma5, ind.ma10, ind.ma20, ind.ma60, ind.ema12, ind.ema26,
            ind.macd_dif, ind.macd_dea, ind.macd_bar, ind.rsi6, ind.rsi14,
            ind.boll_upper, ind.boll_mid, ind.boll_lower, ind.atr14, ind.obv
        FROM stock_daily d
        LEFT JOIN stock_adj_factor af ON af.ts_code = d.ts_code AND af.trade_date = d.trade_date
        LEFT JOIN stock_indicator ind ON ind.ts_code = d.ts_code AND ind.trade_date = d.trade_date
        WHERE d.trade_date BETWEEN :start_date AND :end_date
        {code_filter}
        ORDER BY d.ts_code, d.trade_date
    """)
    rows = (await db.execute(sql, params)).mappings().all()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty:
        return {"rows": 0, "format": None, "path": None, "note": "指定区间无 A 股日线数据"}

    if adjust_mode == "qfq" and "adj_factor" in df.columns:
        df["adj_factor"] = pd.to_numeric(df["adj_factor"], errors="coerce")
        latest_af = df.groupby("ts_code")["adj_factor"].transform("last").replace(0, pd.NA)
        ratio = (df["adj_factor"] / latest_af).fillna(1.0)
        for col in ("open", "high", "low", "close"):
            df[f"{col}_qfq"] = pd.to_numeric(df[col], errors="coerce") * ratio

    out_dir = Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"a_share_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}"
    try:
        import pyarrow  # noqa: F401
        out_path = out_dir / f"{stem}.parquet"
        df.to_parquet(out_path, index=False)
        fmt = "parquet"
    except Exception:
        out_path = out_dir / f"{stem}.csv.gz"
        df.to_csv(out_path, index=False, compression="gzip")
        fmt = "csv.gz"

    return {
        "rows": int(len(df)),
        "stocks": int(df["ts_code"].nunique()),
        "format": fmt,
        "path": str(out_path),
        "size_bytes": os.path.getsize(out_path),
        "adjust_mode": adjust_mode,
        "columns": list(df.columns),
    }
