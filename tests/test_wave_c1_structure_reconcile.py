"""Wave C1 单元测试：停牌/除权断点隔离聚类、已确认/暂定末段分级、日/周四态时间对账协议。"""
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.services.structure_engine import (
    _detect_breakpoints,
    _reconcile_daily_weekly_time,
    analyze_stock_structure,
    compute_structure_series,
    format_structure_summary,
)


def _trading_dates(start: date, count: int, *, halt_at: int | None = None, halt_days: int = 25) -> list[date]:
    out: list[date] = []
    cur = start
    while len(out) < count:
        if halt_at is not None and len(out) == halt_at:
            cur = cur + timedelta(days=halt_days)
        if cur.weekday() < 5:
            out.append(cur)
        cur = cur + timedelta(days=1)
    return out


class WaveC1BreakpointsAndConfirmTest(unittest.TestCase):
    def test_halt_and_dividend_breakpoints_isolate_clustering(self):
        # 前段 25 根在 20.0 附近构筑枢轴，第 25 根停牌 25 天复牌，复牌后价位仍在 20.0 附近
        # 断点隔离要求：复牌后簇绝不能把停牌前枢轴合并进去
        n = 55
        dates = _trading_dates(date(2026, 3, 2), n, halt_at=25, halt_days=25)
        base = 20.0 + 0.15 * np.sin(np.arange(n) * 0.6)
        close = base.copy()
        high = base + 0.25
        low = base - 0.25
        for idx in (8, 16, 35):
            high[idx] = 22.0
            close[idx] = 21.8
        for idx in (12, 20, 40):
            low[idx] = 18.0
            close[idx] = 18.2
        open_ = close.copy()
        vol = np.full(n, 100_000.0)
        adj = np.ones(n)
        # 并在 idx=45 叠加一个 20% 分红送转除权因子跃变
        adj[45:] = 1.25

        df = pd.DataFrame({
            "date": dates,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "vol": vol,
            "adj_factor": adj,
        })
        df.attrs["adjusted_mode"] = "qfq"

        seg_ids, bps = _detect_breakpoints(dates, adj, open_, close, vol, adjusted_mode="qfq")
        kinds = [b["kind"] for b in bps]
        self.assertEqual(kinds, ["halt", "dividend"])
        self.assertEqual(bps[0]["index"], 25)
        self.assertEqual(bps[1]["index"], 45)
        self.assertEqual(int(seg_ids[24]), 0)
        self.assertEqual(int(seg_ids[25]), 1)
        self.assertEqual(int(seg_ids[45]), 2)

        snap = analyze_stock_structure(df)
        self.assertTrue(snap["available"])
        self.assertEqual(len(snap["breakpoints"]), 2)
        self.assertEqual(snap["latest_segment_start_date"], str(dates[45]))
        # 段 2（idx>=45）绝不跨除权断点继承前段的 22.0 阻力与 18.0 支撑
        if snap["resistance_zone"]:
            self.assertLess(snap["resistance_zone"]["upper"], 21.0)
        if snap["support_zone"]:
            self.assertGreater(snap["support_zone"]["lower"], 19.0)

        # 验证停牌段（去掉 idx>=45 的除权段后截断到 idx=44）亦不会合并停牌前的 2 个峰
        from app.services.structure_engine import _cluster_pivots

        clusters = _cluster_pivots([8, 16, 35], high, 0.8, segment_ids=seg_ids)
        # idx=35 在停牌断点后，绝不与停牌前的 [8, 16] 同价峰合并成一个 3 触碰簇
        self.assertEqual(sorted(clusters), [[8, 16], [35]])

        snap_post_halt = analyze_stock_structure(df.iloc[:45].copy())
        self.assertIsNotNone(snap_post_halt["resistance_zone"])
        self.assertEqual(snap_post_halt["confirm_status"], "provisional")

    def test_confirmed_vs_provisional_and_causal_truncation(self):
        # 构造一个无断点、清晰双触碰震荡平台 -> 末尾平稳收口 => 已确认(confirmed)
        n = 50
        dates = _trading_dates(date(2026, 6, 1), n)
        close = np.full(n, 15.0)
        open_ = np.full(n, 15.0)
        high = np.full(n, 15.3)
        low = np.full(n, 14.7)
        for p in (8, 22):
            high[p] = 16.5
            close[p] = 16.2
        for p in (14, 28):
            low[p] = 13.5
            close[p] = 13.8
        df_stable = pd.DataFrame({"date": dates, "open": open_, "high": high, "low": low, "close": close, "vol": np.full(n, 50_000.0)})
        df_stable.attrs["adjusted_mode"] = "qfq"
        snap_ok = analyze_stock_structure(df_stable)
        self.assertEqual(snap_ok["confirm_status"], "confirmed")
        self.assertEqual(snap_ok["confirm_label"], "已确认")

        # 截断不变性校验（t=38）
        full_s = compute_structure_series(df_stable)
        trunc_s = compute_structure_series(df_stable.iloc[:39].copy())
        self.assertEqual(full_s["confirm_status"].iloc[38], trunc_s["confirm_status"].iloc[38])

        # 若最后 1 根出现尚未完成 right=2 封口窗的新高突破，应降为「暂定」
        df_live = df_stable.copy()
        df_live.loc[df_live.index[-1], "high"] = 17.5
        df_live.loc[df_live.index[-1], "close"] = 17.2
        snap_prov = analyze_stock_structure(df_live)
        self.assertEqual(snap_prov["confirm_status"], "provisional")
        self.assertEqual(snap_prov["confirm_label"], "暂定")


class WaveC1WeeklyReconciliationTest(unittest.TestCase):
    def _weekly_box_df(self, weeks: int = 24) -> pd.DataFrame:
        # 每日连续交易日（约 5 日/周），价格在 20~24 之间来回摆动以在周线上构成重叠盘整箱体
        n = weeks * 5
        dates = _trading_dates(date(2026, 1, 5), n)
        x = np.linspace(0, 6 * np.pi, n)
        mid = 22.0 + 2.0 * np.sin(x)
        df = pd.DataFrame({
            "date": dates,
            "open": mid - 0.1,
            "high": mid + 0.5,
            "low": mid - 0.5,
            "close": mid,
            "vol": np.full(n, 80_000.0),
        })
        df.attrs["adjusted_mode"] = "qfq"
        return df

    def test_four_state_reconciliation_protocol(self):
        # 1) unmeasured：周线样本不足 (< 12 周) 绝不默认通过
        short_df = self._weekly_box_df(weeks=8)
        r_unm = _reconcile_daily_weekly_time(short_df, (short_df["date"].iloc[0], short_df["date"].iloc[-1]))
        self.assertEqual(r_unm["status"], "unmeasured")

        # 2) match / partial / mismatch：构造两段价位分离的周线箱体（前段 ~12，后段 ~25）
        n = 30 * 5
        dates = _trading_dates(date(2026, 1, 5), n)
        x = np.linspace(0, 8 * np.pi, n)
        base = np.where(np.arange(n) < 70, 12.0, np.where(np.arange(n) < 85, np.linspace(12.0, 25.0, n), 25.0))
        mid = base + 1.2 * np.sin(x)
        two_box_df = pd.DataFrame({
            "date": dates,
            "open": mid - 0.1,
            "high": mid + 0.4,
            "low": mid - 0.4,
            "close": mid,
            "vol": np.full(n, 80_000.0),
        })
        two_box_df.attrs["adjusted_mode"] = "qfq"

        # 局部跨度落入单一周线箱体内部 -> match 或 partial
        r_single = _reconcile_daily_weekly_time(two_box_df, (dates[20], dates[45]))
        self.assertIn(r_single["status"], ("match", "partial"))

        # 跨度同时覆盖前段周箱体与后段周箱体 -> mismatch
        r_cross = _reconcile_daily_weekly_time(two_box_df, (dates[15], dates[-10]))
        self.assertEqual(r_cross["status"], "mismatch")

        # 验证 format_structure_summary 输出包含确认度与周/日对账标签
        snap = analyze_stock_structure(two_box_df)
        summary = format_structure_summary(snap, "600519.SH")
        self.assertIn("结构确认度：", summary)
        self.assertIn("日/周级别时间对账：", summary)


if __name__ == "__main__":
    unittest.main()
