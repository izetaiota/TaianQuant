r"""一次性回补数据脚本（不依赖 Celery worker / Redis）。

用法示例：
    # 回补最近 15 个自然日的 stock_daily_basic（推荐，热力图直接用）
    .\venv\Scripts\python.exe scripts\backfill.py --table daily_basic --days 15

    # 回补指定日期区间
    .\venv\Scripts\python.exe scripts\backfill.py --table daily_basic --start 20260408 --end 20260417

    # 同时回补日线 + 每日指标 + 指数
    .\venv\Scripts\python.exe scripts\backfill.py --table all --days 15

参数：
    --table   daily | daily_basic | index | all
    --days    从今天往前 N 天（与 --start/--end 二选一）
    --start   YYYYMMDD
    --end     YYYYMMDD（不填则为今天）
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

# 保证脚本从仓库根目录运行时可以 import app.*
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.services.tushare_service import TushareService  # noqa: E402
from sqlalchemy import text  # noqa: E402


def daterange(d0: date, d1: date):
    d = d0
    while d <= d1:
        yield d
        d += timedelta(days=1)


async def show_latest():
    async with AsyncSessionLocal() as db:
        for tbl in ("stock_daily", "stock_daily_basic", "index_daily"):
            r = await db.execute(text(f"SELECT MAX(trade_date) FROM {tbl}"))
            print(f"  {tbl:22} latest = {r.scalar()}")


async def backfill_daily_basic(d0: date, d1: date):
    svc = TushareService()
    total = 0
    synced, skipped = [], []
    for d in daterange(d0, d1):
        ds = d.strftime("%Y%m%d")
        async with AsyncSessionLocal() as db:
            try:
                n = await svc.sync_daily_basic(db, trade_date=ds)
            except Exception as exc:
                print(f"  [daily_basic] {ds}  FAILED: {exc}")
                skipped.append(ds)
                continue
        if n:
            total += n
            synced.append(ds)
            print(f"  [daily_basic] {ds}  +{n} rows")
        else:
            skipped.append(ds)
            print(f"  [daily_basic] {ds}  (non-trading, skipped)")
        time.sleep(0.35)  # Tushare QPS 限制
    print(f"\n[daily_basic] DONE. synced={len(synced)} days, {total} rows. skipped={len(skipped)}")


async def backfill_daily(d0: date, d1: date):
    svc = TushareService()
    total = 0
    synced, skipped = [], []
    for d in daterange(d0, d1):
        ds = d.strftime("%Y%m%d")
        async with AsyncSessionLocal() as db:
            try:
                n = await svc.sync_daily(db, trade_date=ds)
            except Exception as exc:
                print(f"  [daily] {ds}  FAILED: {exc}")
                skipped.append(ds)
                continue
        if n:
            total += n
            synced.append(ds)
            print(f"  [daily] {ds}  +{n} rows")
        else:
            skipped.append(ds)
            print(f"  [daily] {ds}  (non-trading, skipped)")
        time.sleep(0.35)
    print(f"\n[daily] DONE. synced={len(synced)} days, {total} rows. skipped={len(skipped)}")


async def backfill_index(d0: date, d1: date):
    svc = TushareService()
    async with AsyncSessionLocal() as db:
        # sync_index_daily 接受单日或不传（不传=近10天），这里逐日调一次更可靠
        total = 0
        for d in daterange(d0, d1):
            ds = d.strftime("%Y%m%d")
            try:
                n = await svc.sync_index_daily(db, trade_date=ds)
                if n:
                    total += n
                    print(f"  [index] {ds}  +{n} rows")
                else:
                    print(f"  [index] {ds}  (non-trading, skipped)")
            except Exception as exc:
                print(f"  [index] {ds}  FAILED: {exc}")
            time.sleep(0.35)
    print(f"\n[index] DONE. {total} rows")


async def main():
    ap = argparse.ArgumentParser(description="一次性回补数据（不依赖 Celery）")
    ap.add_argument("--table", choices=["daily", "daily_basic", "index", "all"],
                    default="daily_basic", help="要回补的表")
    ap.add_argument("--days", type=int, help="从今天往前 N 天")
    ap.add_argument("--start", help="开始日期 YYYYMMDD")
    ap.add_argument("--end",   help="结束日期 YYYYMMDD（默认=今天）")
    args = ap.parse_args()

    if args.days is not None:
        today = datetime.now().date()
        d0, d1 = today - timedelta(days=args.days), today
    elif args.start:
        d0 = datetime.strptime(args.start, "%Y%m%d").date()
        d1 = datetime.strptime(args.end, "%Y%m%d").date() if args.end else datetime.now().date()
    else:
        ap.error("必须指定 --days 或 --start")

    print(f"\n=== Backfill {args.table}  {d0} → {d1} ===")
    print("当前各表最新日期：")
    await show_latest()
    print()

    if args.table in ("daily", "all"):
        await backfill_daily(d0, d1)
    if args.table in ("daily_basic", "all"):
        await backfill_daily_basic(d0, d1)
    if args.table in ("index", "all"):
        await backfill_index(d0, d1)

    print("\n回补后各表最新日期：")
    await show_latest()
    print("\n完成。")


if __name__ == "__main__":
    asyncio.run(main())
