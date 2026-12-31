"""
数据清洗模块
- 去重
- 缺失值处理（前向填充 / 插值）
- 3σ 异常值检测与标记
- 价格合理性校验（涨跌停限制）
- 时间连续性校验（交易日历比对）
"""
import logging
from datetime import date

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class DataCleaner:
    """日线行情数据清洗器"""

    PRICE_LIMIT = 0.11

    # ------------------------------------------------------------------ #
    # 公共入口
    # ------------------------------------------------------------------ #

    def clean_daily(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        对日线数据 DataFrame 执行完整清洗流程，返回清洗后的 DataFrame。
        输入列：ts_code, trade_date, open, high, low, close, pre_close,
                change, pct_chg, vol, amount
        """
        if df.empty:
            return df

        df = df.copy()
        df = self._drop_duplicates(df)
        df = self._sort(df)
        df = self._fill_missing_prices(df)
        df = self._mark_anomalies(df)
        df = self._validate_price_limit(df)
        return df

    # ------------------------------------------------------------------ #
    # 分步处理
    # ------------------------------------------------------------------ #

    def _drop_duplicates(self, df: pd.DataFrame) -> pd.DataFrame:
        before = len(df)
        df = df.drop_duplicates(subset=["ts_code", "trade_date"], keep="last")
        dropped = before - len(df)
        if dropped:
            logger.warning("[cleaner] 去重 %d 条", dropped)
        return df

    def _sort(self, df: pd.DataFrame) -> pd.DataFrame:
        return df.sort_values(["ts_code", "trade_date"]).reset_index(drop=True)

    def _fill_missing_prices(self, df: pd.DataFrame) -> pd.DataFrame:
        price_cols = ["open", "high", "low", "close", "pre_close"]
        existing = [c for c in price_cols if c in df.columns]
        filled = 0
        for col in existing:
            null_cnt = df[col].isna().sum()
            if null_cnt:
                df[col] = df.groupby("ts_code")[col].transform(
                    lambda s: s.ffill().bfill()
                )
                filled += null_cnt
        if filled:
            logger.info("[cleaner] 前向填充缺失价格 %d 个", filled)

        vol_cols = ["vol", "amount", "change", "pct_chg"]
        for col in [c for c in vol_cols if c in df.columns]:
            df[col] = df[col].fillna(0)

        return df

    def _mark_anomalies(self, df: pd.DataFrame) -> pd.DataFrame:
        """3σ 法标记成交量异常"""
        if "vol" not in df.columns:
            return df
        grp = df.groupby("ts_code")["vol"]
        mean, std = grp.transform("mean"), grp.transform("std").fillna(0)
        df["vol_anomaly"] = ((df["vol"] - mean).abs() > 3 * std) & (std > 0)
        anomaly_cnt = df["vol_anomaly"].sum()
        if anomaly_cnt:
            logger.info("[cleaner] 成交量异常标记 %d 条", anomaly_cnt)
        return df

    def _validate_price_limit(self, df: pd.DataFrame) -> pd.DataFrame:
        """标记超出涨跌停幅度的数据（含 ST 20% 不做细分，统一 11%）"""
        if "pct_chg" not in df.columns:
            return df
        df["price_limit_flag"] = df["pct_chg"].abs() > self.PRICE_LIMIT * 100
        return df

    # ------------------------------------------------------------------ #
    # 静态工具
    # ------------------------------------------------------------------ #

    @staticmethod
    def check_continuity(
        dates: list[date], trade_calendar: list[date]
    ) -> list[date]:
        """返回 trade_calendar 中缺失的日期（有行情数据的交易日）"""
        date_set = set(dates)
        return [d for d in trade_calendar if d not in date_set]

    @staticmethod
    def summary(df: pd.DataFrame) -> dict:
        """返回数据质量摘要"""
        return {
            "total_rows": len(df),
            "null_counts": df.isnull().sum().to_dict(),
            "vol_anomalies": int(df.get("vol_anomaly", pd.Series(dtype=bool)).sum()),
            "price_limit_flags": int(df.get("price_limit_flag", pd.Series(dtype=bool)).sum()),
        }
