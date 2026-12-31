"""
技术指标计算服务（TA-Lib + Pandas，兼容 A 股通达信/同花顺标准口径）
支持指标：MA / EMA / MACD / RSI / BOLL / KDJ(1/3 EMA 递推校准) / ATR / OBV /
         CCI14 / WR14 / DMI(+DI/-DI/ADX14) / BIAS(6/12/24) / PSY12 / SuperTrend
计算结果可写入 stock_indicator 超表，也可直接返回 DataFrame。
"""
import logging
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
import talib
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.market import StockDaily, StockIndicator

logger = logging.getLogger(__name__)


def compute_a_share_kdj(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    *,
    n: int = 9,
    m1: int = 3,
    m2: int = 3,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """通达信/同花顺标准口径 KDJ（SMA(RSV, 3, 1) 即 1/3 EMA 递推，初值 50）。"""
    length = len(close)
    k_arr = np.full(length, np.nan, dtype=np.float64)
    d_arr = np.full(length, np.nan, dtype=np.float64)
    j_arr = np.full(length, np.nan, dtype=np.float64)
    if length < n:
        return k_arr, d_arr, j_arr

    prev_k = 50.0
    prev_d = 50.0
    alpha_k = 1.0 / max(1, m1)
    alpha_d = 1.0 / max(1, m2)

    for i in range(n - 1, length):
        win_h = high[i - n + 1 : i + 1]
        win_l = low[i - n + 1 : i + 1]
        c = close[i]
        if not (np.isfinite(c) and np.isfinite(win_h).any() and np.isfinite(win_l).any()):
            continue
        hhv = float(np.nanmax(win_h))
        llv = float(np.nanmin(win_l))
        rsv = 50.0 if hhv <= llv else (float(c) - llv) / (hhv - llv) * 100.0
        rsv = float(np.clip(rsv, 0.0, 100.0))
        prev_k = (1.0 - alpha_k) * prev_k + alpha_k * rsv
        prev_d = (1.0 - alpha_d) * prev_d + alpha_d * prev_k
        k_arr[i] = prev_k
        d_arr[i] = prev_d
        j_arr[i] = 3.0 * prev_k - 2.0 * prev_d

    return k_arr, d_arr, j_arr


def compute_supertrend(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    *,
    period: int = 10,
    multiplier: float = 3.0,
) -> tuple[np.ndarray, np.ndarray]:
    """逐日因果 SuperTrend（period=10, mult=3），返回 (轨线, 方向 +1多/-1空)。"""
    length = len(close)
    st_line = np.full(length, np.nan, dtype=np.float64)
    st_dir = np.full(length, np.nan, dtype=np.float64)
    if length < period + 2:
        return st_line, st_dir

    atr = talib.ATR(high, low, close, timeperiod=period)
    hl2 = (high + low) / 2.0
    final_ub = np.full(length, np.nan, dtype=np.float64)
    final_lb = np.full(length, np.nan, dtype=np.float64)

    started = False
    cur_dir = 1.0
    for i in range(length):
        a = atr[i]
        m = hl2[i]
        c = close[i]
        if not (np.isfinite(a) and np.isfinite(m) and np.isfinite(c)):
            continue
        b_ub = float(m) + multiplier * float(a)
        b_lb = float(m) - multiplier * float(a)

        if not started:
            final_ub[i] = b_ub
            final_lb[i] = b_lb
            cur_dir = 1.0 if float(c) >= float(m) else -1.0
            started = True
        else:
            prev_ub = final_ub[i - 1]
            prev_lb = final_lb[i - 1]
            prev_c = float(close[i - 1]) if np.isfinite(close[i - 1]) else float(c)
            final_ub[i] = b_ub if (not np.isfinite(prev_ub) or b_ub < prev_ub or prev_c > prev_ub) else prev_ub
            final_lb[i] = b_lb if (not np.isfinite(prev_lb) or b_lb > prev_lb or prev_c < prev_lb) else prev_lb

            if cur_dir > 0 and float(c) < final_lb[i]:
                cur_dir = -1.0
            elif cur_dir < 0 and float(c) > final_ub[i]:
                cur_dir = 1.0

        st_dir[i] = cur_dir
        st_line[i] = final_lb[i] if cur_dir > 0 else final_ub[i]

    return st_line, st_dir


def compute_extended_indicators(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
) -> dict[str, np.ndarray]:
    """统一计算校准版 KDJ 及 CCI / WR / DMI / BIAS / PSY / SuperTrend（供落库与自定义信号共用）。"""
    del open_, vol  # 预留签名一致
    k_arr, d_arr, j_arr = compute_a_share_kdj(high, low, close)
    cci14 = talib.CCI(high, low, close, timeperiod=14)
    # 东方财富/通达信 WR 惯例为 0~100 正值（(HHV-C)/(HHV-LLV)*100），TA-Lib WILLR 为 -100~0
    wr14 = -talib.WILLR(high, low, close, timeperiod=14)
    dmi_pdi = talib.PLUS_DI(high, low, close, timeperiod=14)
    dmi_mdi = talib.MINUS_DI(high, low, close, timeperiod=14)
    adx14 = talib.ADX(high, low, close, timeperiod=14)

    close_s = pd.Series(close, dtype=np.float64)
    bias: dict[str, np.ndarray] = {}
    for p in (6, 12, 24):
        ma_p = talib.MA(close, timeperiod=p)
        with np.errstate(divide="ignore", invalid="ignore"):
            b_arr = np.where(np.isfinite(ma_p) & (ma_p != 0), (close - ma_p) / ma_p * 100.0, np.nan)
        bias[f"bias{p}"] = b_arr

    up_days = (close_s > close_s.shift(1)).astype(np.float64)
    psy12 = (up_days.rolling(12, min_periods=12).mean() * 100.0).to_numpy(dtype=np.float64)
    if len(psy12) > 0:
        psy12[:12] = np.nan

    supertrend, supertrend_dir = compute_supertrend(high, low, close)

    return {
        "kdj_k": k_arr,
        "kdj_d": d_arr,
        "kdj_j": j_arr,
        "cci14": cci14,
        "wr14": wr14,
        "dmi_pdi": dmi_pdi,
        "dmi_mdi": dmi_mdi,
        "adx14": adx14,
        "bias6": bias["bias6"],
        "bias12": bias["bias12"],
        "bias24": bias["bias24"],
        "psy12": psy12,
        "supertrend": supertrend,
        "supertrend_dir": supertrend_dir,
    }


class IndicatorService:
    """技术指标计算与持久化"""

    # ------------------------------------------------------------------ #
    # 数据读取
    # ------------------------------------------------------------------ #

    async def load_daily(
        self,
        db: AsyncSession,
        ts_code: str,
        start_date: date | None = None,
        limit: int = 500,
    ) -> pd.DataFrame:
        """从 TimescaleDB 读取日线数据，返回按日期升序的 DataFrame"""
        stmt = select(StockDaily).where(StockDaily.ts_code == ts_code)
        if start_date:
            stmt = stmt.where(StockDaily.trade_date >= start_date).order_by(StockDaily.trade_date.asc()).limit(limit)
            rows = list((await db.execute(stmt)).scalars().all())
        else:
            stmt = stmt.order_by(StockDaily.trade_date.desc()).limit(limit)
            rows = list(reversed((await db.execute(stmt)).scalars().all()))
        if not rows:
            return pd.DataFrame()

        records = [
            {
                "ts_code": r.ts_code,
                "trade_date": r.trade_date,
                "open": float(r.open) if r.open else None,
                "high": float(r.high) if r.high else None,
                "low": float(r.low) if r.low else None,
                "close": float(r.close) if r.close else None,
                "vol": float(r.vol) if r.vol else None,
                "amount": float(r.amount) if r.amount else None,
            }
            for r in rows
        ]
        df = pd.DataFrame(records)
        for col in ["open", "high", "low", "close", "vol"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df

    # ------------------------------------------------------------------ #
    # 指标计算（返回 DataFrame，包含所有指标列）
    # ------------------------------------------------------------------ #

    def compute(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        输入：含 open/high/low/close/vol 的 DataFrame（升序）
        输出：追加指标列后的 DataFrame
        """
        if df.empty or len(df) < 2:
            return df

        df = df.copy()
        close = df["close"].values.astype(np.float64)
        high = df["high"].values.astype(np.float64)
        low = df["low"].values.astype(np.float64)
        open_ = df["open"].values.astype(np.float64)
        vol = df["vol"].values.astype(np.float64)

        # MA
        df["ma5"] = talib.MA(close, timeperiod=5)
        df["ma10"] = talib.MA(close, timeperiod=10)
        df["ma20"] = talib.MA(close, timeperiod=20)
        df["ma60"] = talib.MA(close, timeperiod=60)

        # EMA
        df["ema12"] = talib.EMA(close, timeperiod=12)
        df["ema26"] = talib.EMA(close, timeperiod=26)

        # MACD (dif, dea, macd_bar)
        macd, macdsignal, macdhist = talib.MACD(close, fastperiod=12, slowperiod=26, signalperiod=9)
        df["macd_dif"] = macd
        df["macd_dea"] = macdsignal
        df["macd_bar"] = macdhist

        # RSI
        df["rsi6"] = talib.RSI(close, timeperiod=6)
        df["rsi14"] = talib.RSI(close, timeperiod=14)

        # BOLL
        upper, middle, lower = talib.BBANDS(close, timeperiod=20, nbdevup=2, nbdevdn=2)
        df["boll_upper"] = upper
        df["boll_mid"] = middle
        df["boll_lower"] = lower

        # 校准后的 A 股通用指标（KDJ 1/3 EMA 递推 + CCI/WR/DMI/BIAS/PSY/SuperTrend）
        ext = compute_extended_indicators(open_, high, low, close, vol)
        for col, arr in ext.items():
            df[col] = arr

        # ATR
        df["atr14"] = talib.ATR(high, low, close, timeperiod=14)

        # OBV
        df["obv"] = talib.OBV(close, vol)

        return df

    # ------------------------------------------------------------------ #
    # 持久化到 stock_indicator
    # ------------------------------------------------------------------ #

    INDICATOR_COLS = [
        "ma5", "ma10", "ma20", "ma60", "ema12", "ema26",
        "macd_dif", "macd_dea", "macd_bar",
        "rsi6", "rsi14",
        "boll_upper", "boll_mid", "boll_lower",
        "kdj_k", "kdj_d", "kdj_j",
        "atr14", "obv",
        "cci14", "wr14", "dmi_pdi", "dmi_mdi", "adx14",
        "bias6", "bias12", "bias24", "psy12",
        "supertrend", "supertrend_dir",
    ]

    async def compute_and_save(
        self, db: AsyncSession, ts_code: str, limit: int = 500
    ) -> int:
        df = await self.load_daily(db, ts_code, limit=limit)
        if df.empty:
            logger.warning("[indicator] %s 无日线数据，跳过", ts_code)
            return 0

        df = self.compute(df)
        df = df.dropna(subset=["ma5"])

        records = []
        for _, row in df.iterrows():
            rec: dict[str, Any] = {
                "ts_code": row["ts_code"],
                "trade_date": row["trade_date"],
            }
            for col in self.INDICATOR_COLS:
                v = row.get(col)
                rec[col] = None if (v is None or (isinstance(v, float) and np.isnan(v))) else round(float(v), 6)
            records.append(rec)

        if not records:
            return 0

        stmt = insert(StockIndicator).values(records)
        stmt = stmt.on_conflict_do_update(
            index_elements=["ts_code", "trade_date"],
            set_={col: stmt.excluded.__getattr__(col) for col in self.INDICATOR_COLS},
        )
        await db.execute(stmt)
        await db.commit()
        logger.info("[indicator] %s 写入 %d 条指标", ts_code, len(records))
        return len(records)

    # ------------------------------------------------------------------ #
    # 查询最新指标
    # ------------------------------------------------------------------ #

    async def get_latest(
        self, db: AsyncSession, ts_code: str, limit: int = 60
    ) -> list[StockIndicator]:
        stmt = (
            select(StockIndicator)
            .where(StockIndicator.ts_code == ts_code)
            .order_by(StockIndicator.trade_date.desc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())
