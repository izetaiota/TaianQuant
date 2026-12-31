import asyncio
import math
from datetime import date, datetime, timedelta
from typing import Any, Iterable

import numpy as np
import pandas as pd
import tushare as ts
from sqlalchemy import BigInteger, Date, Integer, Numeric, SmallInteger, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.event import (
    HolderTrade, PerformanceExpress, PerformanceForecast, ResearchReport, ShareFloat, StockMoneyflow,
)
from app.models.market import (
    StockAdjFactor, StockBasic, StockDaily, SyncLog,
    StockDailyBasic, IncomeStatement, BalanceSheet, IndexDaily,
    TradeCalendar, StockPriceLimit, StockFinaIndicator, CashFlowStatement,
)


class TushareNonRetriableError(RuntimeError):
    """Tushare 权限、Token 或参数配置等不可通过重试修复的异常。"""


class DataNotReadyError(RuntimeError):
    """交易日尚未出数时抛出，供 Celery 按退避周期延后重试。"""


_AUTH_ERR_KW = ("token", "权限", "积分", "黑名单", "未配置", "无访问权限")
_RATE_ERR_KW = ("每分钟", "每天最多", "频次", "频率", "过于频繁", "too many requests")


def classify_tushare_error(exc: Exception) -> str:
    """将 Tushare 异常分类为 auth（禁止重试）/ rate_limit（退避重试）/ transient（常规重试）。"""
    if isinstance(exc, TushareNonRetriableError):
        return "auth"
    msg = str(exc)
    low = msg.lower()
    if any(k in low or k in msg for k in _RATE_ERR_KW):
        return "rate_limit"
    if any(k in low or k in msg for k in _AUTH_ERR_KW):
        return "auth"
    return "transient"


def _get_pro_api():
    if not settings.TUSHARE_TOKEN:
        raise TushareNonRetriableError("未配置 TUSHARE_TOKEN")
    ts.set_token(settings.TUSHARE_TOKEN)
    return ts.pro_api()


def _norm_clock(value: Any) -> str | None:
    """把 Tushare 的时间字段统一成 HH:MM:SS。

    上游对省略前导零的写法不稳定（'94209' 表示 09:42:09，也可能直接给 '14:21:42'），
    统一格式后才能按字符串正确排序和展示。
    """
    if value is None:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (int, float)):
        digits = str(int(value)).zfill(6)
    else:
        digits = str(value).replace(":", "").zfill(6)
    if len(digits) != 6 or not digits.isdigit():
        return str(value)
    return f"{digits[0:2]}:{digits[2:4]}:{digits[4:6]}"


def to_records(
    df: pd.DataFrame | None,
    columns: Iterable[str] | None = None,
    *,
    date_cols: Iterable[str] = (),
    int_cols: Iterable[str] = (),
    clock_cols: Iterable[str] = (),
    numeric_limits: dict[str, tuple[float, int]] | None = None,
    rename: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """DataFrame → 可直接绑定给 asyncpg 的 record 列表。

    - columns 为目标列清单：多余列丢弃，缺失列补 None（上游偶尔少给字段时不会整批失败）
    - NaN / NaT 统一转 None；日期列由 YYYYMMDD 转 date；时间列统一成 HH:MM:SS
    - 整数列还原成 int（含空值的整数列会被 pandas 变成 1.0 这类浮点数，asyncpg 不接受）
    - numpy 标量转 Python 标量
    """
    if df is None or df.empty:
        return []
    out = df.rename(columns=rename or {})
    if columns is not None:
        out = out.reindex(columns=list(columns))
    for col in date_cols:
        if col in out.columns:
            out[col] = pd.to_datetime(out[col], format="%Y%m%d", errors="coerce").dt.date
    for col in clock_cols:
        if col in out.columns:
            out[col] = out[col].map(_norm_clock)
    out = out.astype(object).where(pd.notna(out), None)
    for col in int_cols:
        if col in out.columns:
            # 不能用 Series.map：它会把「整数与 None 混合」的结果推断成 float64，None 又变回 NaN
            out[col] = pd.Series(
                [None if v is None else int(round(float(v))) for v in out[col]],
                index=out.index, dtype=object,
            )
    if numeric_limits:
        for col, (limit, scale) in numeric_limits.items():
            if col in out.columns:
                out[col] = pd.Series(
                    [
                        None if (v is None or not math.isfinite(float(v)) or abs(round(float(v), scale)) >= limit)
                        else round(float(v), scale)
                        for v in out[col]
                    ],
                    index=out.index, dtype=object,
                )
    return [
        {k: _plain(v) for k, v in row.items()}
        for row in out.to_dict("records")
    ]


def _plain(value: Any) -> Any:
    """numpy 标量转 Python 标量；残留的 NaN 转回 None。"""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def model_columns(model: Any, *, skip: Iterable[str] = ("id", "created_at", "updated_at")) -> list[str]:
    """模型的业务列（去掉自增主键与时间戳列），用于把上游数据对齐到表结构。"""
    skipped = set(skip)
    return [c.name for c in model.__table__.columns if c.name not in skipped]


async def upsert_model(
    db: AsyncSession,
    model: Any,
    df: pd.DataFrame | None,
    conflict_columns: list[str] | None,
    *,
    date_cols: Iterable[str] = (),
    clock_cols: Iterable[str] = (),
    rename: dict[str, str] | None = None,
    update: bool = True,
    replace_date: date | None = None,
    replace_all: bool = False,
    replace_stock: str | None = None,
) -> int:
    """把上游 DataFrame 写进模型对应的表，返回写入行数。

    conflict_columns 为业务唯一键：update=True 时冲突行按新数据覆盖，否则保留旧行。
    没有业务唯一键的明细表传 None，并配合 replace_date / replace_stock / replace_all
    先删旧行再整体写入。
    单条语句的绑定参数不超过 asyncpg 的 32767 上限，按列数自动分批。
    """
    if replace_all:
        await db.execute(delete(model))
    elif replace_date is not None:
        await db.execute(delete(model).where(model.trade_date == replace_date))
    elif replace_stock is not None:
        await db.execute(delete(model).where(model.ts_code == replace_stock))

    records = to_records(
        df, model_columns(model),
        date_cols=set(date_cols) | {c.name for c in model.__table__.columns if isinstance(c.type, Date)},
        int_cols={c.name for c in model.__table__.columns
                  if isinstance(c.type, (Integer, SmallInteger, BigInteger)) and not c.primary_key},
        clock_cols=clock_cols,
        numeric_limits={
            c.name: (10 ** (c.type.precision - (c.type.scale or 0)), c.type.scale or 0)
            for c in model.__table__.columns
            if isinstance(c.type, Numeric) and c.type.precision is not None
        },
        rename=rename,
    )
    if conflict_columns:
        # 同一批次里同一唯一键出现两次会让 PostgreSQL 报 "cannot affect row a second time"，保留最后一条
        unique: dict[tuple, dict[str, Any]] = {}
        for row in records:
            unique[tuple(row[c] for c in conflict_columns)] = row
        records = list(unique.values())
    else:
        # 整体替换的明细表没有业务唯一键：完全相同的行只留一条（上游偶有重复披露）。
        # 不能按「股东 + 日期」这类业务字段去重——同一股东同一天的多条记录各有含义，不能合并。
        distinct: dict[tuple, dict[str, Any]] = {}
        for row in records:
            distinct[tuple(row[c] for c in model_columns(model))] = row
        records = list(distinct.values())
    if not records:
        await db.commit()
        return 0

    # 包含带 Python default 的 created_at/updated_at 在内，SQLAlchemy 会一并绑定参数，按全列数分批严守 32767 上限
    batch = max(1, 25000 // max(1, len(model.__table__.columns)))
    for i in range(0, len(records), batch):
        stmt: Any = insert(model).values(records[i:i + batch])
        if conflict_columns and update:
            stmt = stmt.on_conflict_do_update(
                index_elements=conflict_columns,
                set_={c.name: getattr(stmt.excluded, c.name) for c in model.__table__.columns
                      if c.name not in conflict_columns and c.name not in ("id", "created_at", "updated_at")},
            )
        elif conflict_columns:
            stmt = stmt.on_conflict_do_nothing(index_elements=conflict_columns)
        await db.execute(stmt)
    await db.commit()
    return len(records)


class TushareService:
    """Tushare 数据采集服务"""

    def __init__(self):
        self._pro = None

    @property
    def pro(self):
        if self._pro is None:
            self._pro = _get_pro_api()
        return self._pro

    # ------------------------------------------------------------------ #
    # 股票基本信息
    # ------------------------------------------------------------------ #

    def fetch_stock_basic(self) -> pd.DataFrame:
        df = self.pro.stock_basic(
            exchange="", list_status="L",
            fields="ts_code,symbol,name,area,industry,market,list_date,list_status",
        )
        return df if df is not None else pd.DataFrame()

    # 指数配置
    INDEX_LIST = [
        {"ts_code": "000001.SH", "name": "上证指数"},
        {"ts_code": "399001.SZ", "name": "深证成指"},
        {"ts_code": "399006.SZ", "name": "创业板指"},
        {"ts_code": "000016.SH", "name": "上证50"},
        {"ts_code": "000300.SH", "name": "沪深300"},
        {"ts_code": "000905.SH", "name": "中证500"},
        {"ts_code": "000688.SH", "name": "科创50"},
        {"ts_code": "399330.SZ", "name": "深证100"},
        {"ts_code": "899050.BJ", "name": "北证50"},
    ]

    async def sync_index_daily(self, db: AsyncSession, trade_date: str | None = None) -> int:
        """拉取全部指数最近 N 交易日行情并落库"""
        codes = [i["ts_code"] for i in self.INDEX_LIST]
        end = datetime.today()
        start = end - timedelta(days=10)
        start_str = trade_date or start.strftime("%Y%m%d")
        end_str = trade_date or end.strftime("%Y%m%d")

        def _fetch_all() -> pd.DataFrame:
            frames: list[pd.DataFrame] = []
            for code in codes:
                df = self.pro.index_daily(
                    ts_code=code,
                    start_date=start_str,
                    end_date=end_str,
                    fields="ts_code,trade_date,close,pre_close,change,pct_chg,vol,amount",
                )
                if df is not None and not df.empty:
                    frames.append(df)
            return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

        df = await asyncio.to_thread(_fetch_all)
        return await upsert_model(db, IndexDaily, df, ["ts_code", "trade_date"], update=True)

    async def sync_stock_basic(self, db: AsyncSession) -> int:
        import asyncio
        df = await asyncio.to_thread(self.fetch_stock_basic)
        if df.empty:
            return 0

        records = df.where(pd.notna(df), None).to_dict("records")
        # asyncpg 限制单次最多 32767 个参数；StockBasic 9列，每批最多 3000 行
        BATCH = 3000
        for i in range(0, len(records), BATCH):
            chunk = records[i : i + BATCH]
            stmt = insert(StockBasic).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=["ts_code"],
                set_={
                    "name": stmt.excluded.name,
                    "area": stmt.excluded.area,
                    "industry": stmt.excluded.industry,
                    "market": stmt.excluded.market,
                    "list_status": stmt.excluded.list_status,
                    "updated_at": datetime.utcnow(),
                },
            )
            await db.execute(stmt)
        await db.commit()
        return len(records)

    async def sync_daily_basic_single(self, db: AsyncSession, ts_code: str, trade_date: str) -> int:
        """仅同步指定股票在给定交易日的每日指标（避免全市场全量拉取）。"""
        df = await asyncio.to_thread(self.fetch_daily_basic, trade_date)
        if df.empty:
            return 0
        df = df[df["ts_code"] == ts_code]
        return await upsert_model(db, StockDailyBasic, df, ["ts_code", "trade_date"], update=True)

    async def sync_daily_basic_single_range(
        self, db: AsyncSession, ts_code: str, start_date: str, end_date: str
    ) -> int:
        """按「股票代码 + 日期区间」同步每日指标。"""
        fields = (
            "ts_code,trade_date,close,turnover_rate,turnover_rate_f,"
            "volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,"
            "total_share,float_share,free_share,total_mv,circ_mv"
        )
        df = await asyncio.to_thread(
            self.pro.daily_basic,
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
            fields=fields,
        )
        return await upsert_model(db, StockDailyBasic, df, ["ts_code", "trade_date"], update=True)

    # ------------------------------------------------------------------ #
    # 日线行情
    # ------------------------------------------------------------------ #

    def fetch_daily(
        self,
        ts_code: str | None = None,
        trade_date: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """
        按股票代码或交易日期批量拉取日线数据。
        trade_date 格式: YYYYMMDD
        """
        kwargs: dict[str, Any] = {}
        if ts_code:
            kwargs["ts_code"] = ts_code
        if trade_date:
            kwargs["trade_date"] = trade_date
        if start_date:
            kwargs["start_date"] = start_date
        if end_date:
            kwargs["end_date"] = end_date

        df = self.pro.daily(**kwargs)
        return df if df is not None else pd.DataFrame()

    async def sync_daily(
        self,
        db: AsyncSession,
        ts_code: str | None = None,
        trade_date: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> int:
        df = await asyncio.to_thread(
            self.fetch_daily, ts_code, trade_date, start_date, end_date
        )
        return await upsert_model(db, StockDaily, df, ["ts_code", "trade_date"], update=True)

    # ------------------------------------------------------------------ #
    # 全市场单日同步（收盘后批量）
    # ------------------------------------------------------------------ #

    async def sync_daily_all_stocks(
        self, db: AsyncSession, trade_date: str | None = None
    ) -> int:
        if not trade_date:
            resolved = await self.resolve_trade_date(db, None)
            trade_date = (resolved or date.today()).strftime("%Y%m%d")
        return await self.sync_daily(db, trade_date=trade_date)

    # ------------------------------------------------------------------ #
    # 同步日志
    # ------------------------------------------------------------------ #

    async def write_sync_log(
        self,
        db: AsyncSession,
        task_name: str,
        status: str,
        records: int = 0,
        message: str | None = None,
        error_detail: str | None = None,
        retry_count: int = 0,
        started_at: datetime | None = None,
    ) -> None:
        """写入同步日志；即使原事务曾异常失败，也会先安全回滚再落库，防止 InFailedSQLTransactionError。"""
        def _make_log() -> SyncLog:
            return SyncLog(
                task_name=task_name[:64],
                status=status,
                records=records,
                message=message,
                error_detail=error_detail,
                retry_count=retry_count,
                started_at=started_at or datetime.utcnow(),
                finished_at=datetime.utcnow(),
            )

        if status == "failed":
            try:
                await db.rollback()
            except Exception:
                pass
        try:
            db.add(_make_log())
            await db.commit()
        except Exception:
            await db.rollback()
            db.add(_make_log())
            await db.commit()

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #

    async def get_daily(
        self,
        db: AsyncSession,
        ts_code: str,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int = 200,
    ) -> list[StockDaily]:
        stmt = select(StockDaily).where(StockDaily.ts_code == ts_code)
        if start_date:
            stmt = stmt.where(StockDaily.trade_date >= start_date)
        if end_date:
            stmt = stmt.where(StockDaily.trade_date <= end_date)
        stmt = stmt.order_by(StockDaily.trade_date.desc()).limit(limit)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def get_stock_list(
        self, db: AsyncSession, page: int = 1, page_size: int = 50
    ) -> tuple[int, list[StockBasic]]:
        count_stmt = select(text("count(*)")).select_from(StockBasic)
        total = (await db.execute(count_stmt)).scalar() or 0
        stmt = (
            select(StockBasic)
            .order_by(StockBasic.ts_code)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await db.execute(stmt)
        return int(total), list(result.scalars().all())

    # ------------------------------------------------------------------ #
    # 每日指标（PE/PB/市值）
    # ------------------------------------------------------------------ #

    def fetch_daily_basic(self, trade_date: str) -> pd.DataFrame:
        fields = (
            "ts_code,trade_date,close,turnover_rate,turnover_rate_f,"
            "volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,"
            "total_share,float_share,free_share,total_mv,circ_mv"
        )
        df = self.pro.daily_basic(trade_date=trade_date, fields=fields)
        return df if df is not None else pd.DataFrame()

    async def sync_daily_basic(self, db: AsyncSession, trade_date: str) -> int:
        df = await asyncio.to_thread(self.fetch_daily_basic, trade_date)
        return await upsert_model(db, StockDailyBasic, df, ["ts_code", "trade_date"], update=True)

    # ------------------------------------------------------------------ #
    # 财务数据：利润表
    # ------------------------------------------------------------------ #

    def fetch_income(self, ts_code: str, period: str) -> pd.DataFrame:
        fields = (
            "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
            "total_revenue,revenue,total_cogs,operate_profit,"
            "n_income,n_income_attr_p,basic_eps,diluted_eps"
        )
        df = self.pro.income(ts_code=ts_code, period=period, fields=fields)
        return df if df is not None else pd.DataFrame()

    async def sync_income(self, db: AsyncSession, ts_code: str, period: str) -> int:
        df = await asyncio.to_thread(self.fetch_income, ts_code, period)
        if df.empty:
            return 0
        if "report_type" in df.columns:
            df["report_type"] = df["report_type"].fillna("1")
        return await upsert_model(
            db, IncomeStatement, df, ["ts_code", "end_date", "report_type"],
            date_cols=("ann_date", "f_ann_date", "end_date"), update=True,
        )

    # ------------------------------------------------------------------ #
    # 财务数据：资产负债表
    # ------------------------------------------------------------------ #

    def fetch_balance_sheet(self, ts_code: str, period: str) -> pd.DataFrame:
        fields = (
            "ts_code,ann_date,f_ann_date,end_date,report_type,"
            "total_assets,total_liab,total_hldr_eqy_exc_min_int,"
            "money_cap,accounts_receiv,inventories,"
            "total_cur_assets,total_nca,total_cur_liab,total_ncl"
        )
        df = self.pro.balancesheet(ts_code=ts_code, period=period, fields=fields)
        return df if df is not None else pd.DataFrame()

    async def sync_balance_sheet(self, db: AsyncSession, ts_code: str, period: str) -> int:
        df = await asyncio.to_thread(self.fetch_balance_sheet, ts_code, period)
        if df.empty:
            return 0
        if "report_type" in df.columns:
            df["report_type"] = df["report_type"].fillna("1")
        return await upsert_model(
            db, BalanceSheet, df, ["ts_code", "end_date", "report_type"],
            date_cols=("ann_date", "f_ann_date", "end_date"), update=True,
        )

    async def sync_statements(self, db: AsyncSession, ts_code: str, years: int = 3) -> dict[str, int]:
        """按标的补齐利润表与资产负债表：近若干年全部报告期，每张表一次接口调用。"""
        today = date.today()
        start = today.replace(year=today.year - years).strftime("%Y%m%d")
        end = today.strftime("%Y%m%d")
        result: dict[str, int] = {}
        for key, api, model in (
            ("income", "income", IncomeStatement),
            ("balance_sheet", "balancesheet", BalanceSheet),
        ):
            fields = ",".join(model_columns(model))
            df = await asyncio.to_thread(
                getattr(self.pro, api),
                ts_code=ts_code,
                start_date=start,
                end_date=end,
                fields=fields,
            )
            if df is not None and not df.empty and "report_type" in df.columns:
                df["report_type"] = df["report_type"].fillna("1")
            result[key] = await upsert_model(
                db, model, df, ["ts_code", "end_date", "report_type"],
                date_cols=("ann_date", "f_ann_date", "end_date"),
            )
        return result

    # ------------------------------------------------------------------ #
    # 交易日历
    # ------------------------------------------------------------------ #

    def fetch_trade_calendar(self, start_date: str, end_date: str) -> pd.DataFrame:
        df = self.pro.trade_cal(exchange="SSE", start_date=start_date, end_date=end_date)
        return df if df is not None else pd.DataFrame()

    async def sync_trade_calendar(
        self, db: AsyncSession, start_date: str | None = None, end_date: str | None = None
    ) -> int:
        """同步交易日历，默认覆盖今年初到明年底。重复执行只刷新休市标记，不产生重复行。"""
        today = date.today()
        start = start_date or today.replace(month=1, day=1).strftime("%Y%m%d")
        end = end_date or today.replace(year=today.year + 1, month=12, day=31).strftime("%Y%m%d")
        df = await asyncio.to_thread(self.fetch_trade_calendar, start, end)
        return await upsert_model(
            db, TradeCalendar, df, ["cal_date"],
            date_cols=("cal_date", "pretrade_date"),
        )

    async def is_trading_day(self, db: AsyncSession, day: date) -> bool | None:
        """某日是否开市。日历表未覆盖该日期时返回 None（调用方不要当成休市）。"""
        row = (
            await db.execute(select(TradeCalendar.is_open).where(TradeCalendar.cal_date == day))
        ).scalar_one_or_none()
        return None if row is None else bool(row)

    async def trading_days(self, db: AsyncSession, start_date: date, end_date: date) -> list[date]:
        stmt = (
            select(TradeCalendar.cal_date)
            .where(
                TradeCalendar.cal_date >= start_date,
                TradeCalendar.cal_date <= end_date,
                TradeCalendar.is_open == 1,
            )
            .order_by(TradeCalendar.cal_date)
        )
        return [r[0] for r in (await db.execute(stmt)).all()]

    async def trading_days_or_weekdays(
        self, db: AsyncSession, start_date: date, end_date: date
    ) -> list[date]:
        """返回区间内开市日列表：已覆盖日历按开市标记筛选，未覆盖区间按周一至周五兜底。"""
        stmt = select(TradeCalendar.cal_date, TradeCalendar.is_open).where(
            TradeCalendar.cal_date >= start_date,
            TradeCalendar.cal_date <= end_date,
        )
        cal_map = {r[0]: r[1] for r in (await db.execute(stmt)).all()}
        days: list[date] = []
        cur = start_date
        while cur <= end_date:
            if cur in cal_map:
                if cal_map[cur] == 1:
                    days.append(cur)
            elif cur.weekday() < 5:
                days.append(cur)
            cur += timedelta(days=1)
        return days

    async def latest_trading_day(self, db: AsyncSession, on_or_before: date) -> date | None:
        stmt = (
            select(TradeCalendar.cal_date)
            .where(TradeCalendar.cal_date <= on_or_before, TradeCalendar.is_open == 1)
            .order_by(TradeCalendar.cal_date.desc())
            .limit(1)
        )
        return (await db.execute(stmt)).scalar_one_or_none()

    async def resolve_trade_date(self, db: AsyncSession, trade_date: str | None) -> date | None:
        """把任务入参解析成一个具体交易日。

        入参为空时取「最近一个已收盘的交易日」：当天 15:30（北京时间）之后取当天，
        否则取上一交易日。日历表查不到时先补一次日历再试，仍查不到则返回 None。
        """
        from datetime import datetime as _dt, timedelta, timezone as _tz

        target: date | None
        if trade_date:
            target = _dt.strptime(trade_date, "%Y%m%d").date()
        else:
            now = _dt.now(_tz(timedelta(hours=8)))
            today = now.date()
            cutoff = today if (now.hour, now.minute) >= (15, 30) else today - timedelta(days=1)
            target = await self.latest_trading_day(db, cutoff)
            if target is None:
                await self.sync_trade_calendar(db)
                target = await self.latest_trading_day(db, cutoff)
            return target
        is_open = await self.is_trading_day(db, target)
        if is_open is None:
            await self.sync_trade_calendar(db, f"{target.year}0101", f"{target.year}1231")
        return target

    # ------------------------------------------------------------------ #
    # 涨跌停价格
    # ------------------------------------------------------------------ #

    async def sync_price_limit(self, db: AsyncSession, trade_date: str) -> int:
        """同步全市场当日涨跌停价格（Tushare stk_limit）。"""
        df = await asyncio.to_thread(self.pro.stk_limit, trade_date=trade_date)
        return await upsert_model(
            db, StockPriceLimit, df, ["ts_code", "trade_date"], date_cols=("trade_date",),
        )

    async def sync_adj_factor(
        self,
        db: AsyncSession,
        ts_code: str | None = None,
        trade_date: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> int:
        """同步股票复权因子（Tushare adj_factor）。"""
        kwargs: dict[str, Any] = {}
        if ts_code:
            kwargs["ts_code"] = ts_code
        if trade_date:
            kwargs["trade_date"] = trade_date
        if start_date:
            kwargs["start_date"] = start_date
        if end_date:
            kwargs["end_date"] = end_date
        df = await asyncio.to_thread(self.pro.adj_factor, **kwargs)
        return await upsert_model(
            db, StockAdjFactor, df, ["ts_code", "trade_date"], date_cols=("trade_date",),
        )

    # ------------------------------------------------------------------ #
    # 财务指标 / 现金流量表
    # ------------------------------------------------------------------ #

    INCOME_FIELDS = (
        "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,"
        "total_revenue,revenue,total_cogs,operate_profit,"
        "n_income,n_income_attr_p,basic_eps,diluted_eps"
    )
    BALANCE_FIELDS = (
        "ts_code,ann_date,f_ann_date,end_date,report_type,"
        "total_assets,total_liab,total_hldr_eqy_exc_min_int,"
        "money_cap,accounts_receiv,inventories,"
        "total_cur_assets,total_nca,total_cur_liab,total_ncl"
    )
    FINA_FIELDS = (
        "ts_code,ann_date,end_date,eps,bps,roe,roe_waa,roe_dt,roe_yearly,"
        "grossprofit_margin,netprofit_margin,debt_to_assets,current_ratio,quick_ratio,"
        "netprofit_yoy,dt_netprofit_yoy,or_yoy,tr_yoy,q_sales_yoy,"
        "profit_dedt,ocfps,ebit,arturn,invturn"
    )
    CASHFLOW_FIELDS = (
        "ts_code,ann_date,f_ann_date,end_date,report_type,"
        "n_cashflow_act,n_cashflow_inv_act,n_cash_flows_fnc_act,"
        "c_fr_sale_sg,c_cash_equ_end_period"
    )

    async def _fetch_vip_period_all(
        self, api_name: str, period: str, fields: str, *, page_size: int = 5000
    ) -> pd.DataFrame:
        """分页拉取 Tushare *_vip 全市场单报告期财报数据。"""
        fn = getattr(self.pro, api_name)
        chunks: list[pd.DataFrame] = []
        offset = 0
        while offset <= 50000:
            df = await asyncio.to_thread(
                fn, period=period, fields=fields, offset=offset, limit=page_size
            )
            if df is None or df.empty:
                break
            chunks.append(df)
            if len(df) < page_size:
                break
            offset += page_size
            await asyncio.sleep(0.2)
        if not chunks:
            return pd.DataFrame()
        return pd.concat(chunks, ignore_index=True)

    async def sync_financial_period_vip(self, db: AsyncSession, period: str) -> dict[str, int]:
        """用 Tushare *_vip 接口按报告期批量同步全市场四张财务表（数秒完成，替代逐股数千次串行请求）。"""
        specs = [
            ("income_records", "income_vip", self.INCOME_FIELDS, IncomeStatement,
             ["ts_code", "end_date", "report_type"], ("ann_date", "f_ann_date", "end_date")),
            ("balance_records", "balancesheet_vip", self.BALANCE_FIELDS, BalanceSheet,
             ["ts_code", "end_date", "report_type"], ("ann_date", "f_ann_date", "end_date")),
            ("fina_indicator_records", "fina_indicator_vip", self.FINA_FIELDS, StockFinaIndicator,
             ["ts_code", "end_date"], ("ann_date", "end_date")),
            ("cashflow_records", "cashflow_vip", self.CASHFLOW_FIELDS, CashFlowStatement,
             ["ts_code", "end_date", "report_type"], ("ann_date", "f_ann_date", "end_date")),
        ]
        counts: dict[str, int] = {}
        for key, api_name, fields, model, conflict_cols, dcols in specs:
            df = await self._fetch_vip_period_all(api_name, period, fields)
            if df.empty:
                counts[key] = 0
                continue
            if "report_type" in df.columns and "report_type" in conflict_cols:
                df["report_type"] = df["report_type"].fillna("1")
            df = df.drop_duplicates(subset=conflict_cols, keep="first")
            counts[key] = await upsert_model(db, model, df, conflict_cols, date_cols=dcols)
        return counts

    @staticmethod
    def _start_years_ago(years: int = 3) -> str:
        today = date.today()
        return today.replace(year=today.year - years).strftime("%Y%m%d")

    async def sync_fina_indicator(
        self,
        db: AsyncSession,
        ts_code: str,
        period: str | None = None,
        start_date: str | None = None,
    ) -> int:
        """同步单只股票的财务指标。给 period 取单个报告期；否则取近几年已公告的全部报告期。

        同一报告期可能因业绩修正出现多行，保留最新一行。
        """
        kwargs: dict[str, Any] = {"ts_code": ts_code, "fields": self.FINA_FIELDS}
        if period:
            kwargs["period"] = period
        else:
            kwargs["start_date"] = start_date or self._start_years_ago()
            kwargs["end_date"] = date.today().strftime("%Y%m%d")
        df = await asyncio.to_thread(self.pro.fina_indicator, **kwargs)
        if df is None or df.empty:
            return 0
        df = df.drop_duplicates(subset=["ts_code", "end_date"], keep="first")
        return await upsert_model(
            db, StockFinaIndicator, df, ["ts_code", "end_date"],
            date_cols=("ann_date", "end_date"),
        )

    async def sync_cashflow(
        self,
        db: AsyncSession,
        ts_code: str,
        period: str | None = None,
        start_date: str | None = None,
    ) -> int:
        """同步单只股票的现金流量表，取数规则同 sync_fina_indicator。"""
        kwargs: dict[str, Any] = {"ts_code": ts_code, "fields": self.CASHFLOW_FIELDS}
        if period:
            kwargs["period"] = period
        else:
            kwargs["start_date"] = start_date or self._start_years_ago()
            kwargs["end_date"] = date.today().strftime("%Y%m%d")
        df = await asyncio.to_thread(self.pro.cashflow, **kwargs)
        if df is None or df.empty:
            return 0
        # report_type 为空时唯一约束不生效（NULL 互不相等），会导致重复同步时插入重复行
        if "report_type" in df.columns:
            df["report_type"] = df["report_type"].fillna("1")
        df = df.drop_duplicates(subset=["ts_code", "end_date", "report_type"], keep="first")
        return await upsert_model(
            db, CashFlowStatement, df, ["ts_code", "end_date", "report_type"],
            date_cols=("ann_date", "f_ann_date", "end_date"),
        )

    # ------------------------------------------------------------------ #
    # 个股研报 / 资金流 / 股东与业绩事件（AI 分析前按需拉取）
    # ------------------------------------------------------------------ #

    REPORT_TTL_HOURS = 24
    REPORT_LOOKBACK_DAYS = 180

    async def sync_stock_reports(self, db: AsyncSession, ts_code: str, force: bool = False) -> int:
        """拉取个股近半年的卖方研报并落库，返回写入行数；命中缓存时返回 -1。

        report_rc 限频约每分钟 1 次，同一标的在 REPORT_TTL_HOURS 内直接复用库里的数据，
        否则连续提交多个分析任务时必然被限流。
        """
        if not force:
            latest = (
                await db.execute(
                    select(func.max(ResearchReport.fetched_at)).where(ResearchReport.ts_code == ts_code)
                )
            ).scalar()
            if latest and datetime.utcnow() - latest < timedelta(hours=self.REPORT_TTL_HOURS):
                return -1

        today = date.today()
        start = today - timedelta(days=self.REPORT_LOOKBACK_DAYS)
        df = await asyncio.to_thread(
            self.pro.report_rc,
            ts_code=ts_code,
            start_date=start.strftime("%Y%m%d"),
            end_date=today.strftime("%Y%m%d"),
        )
        await db.execute(
            delete(ResearchReport).where(
                ResearchReport.ts_code == ts_code, ResearchReport.report_date < start,
            )
        )
        if df is None or df.empty:
            await db.commit()
            return 0
        df = df.copy()
        df["fetched_at"] = datetime.utcnow()
        return await upsert_model(
            db, ResearchReport, df, ["ts_code", "report_date", "report_title", "org_name"],
        )

    async def sync_moneyflow(
        self, db: AsyncSession, ts_code: str, start_date: str | None = None, end_date: str | None = None,
    ) -> int:
        """个股资金流向，默认近 60 个自然日。"""
        today = date.today()
        end = end_date or today.strftime("%Y%m%d")
        start = start_date or (today - timedelta(days=60)).strftime("%Y%m%d")
        df = await asyncio.to_thread(
            self.pro.moneyflow, ts_code=ts_code, start_date=start, end_date=end
        )
        return await upsert_model(db, StockMoneyflow, df, ["ts_code", "trade_date"])

    async def sync_stock_events(self, db: AsyncSession, ts_code: str, years: float = 2) -> dict:
        """股东增减持、限售解禁、业绩预告 / 快报。表很小，每次按标的整体替换。"""
        today = date.today()
        start = (today - timedelta(days=int(365 * years))).strftime("%Y%m%d")
        end = today.strftime("%Y%m%d")
        result: dict[str, int] = {}
        for key, api, model in (
            ("holder_trade", "stk_holdertrade", HolderTrade),
            ("share_float", "share_float", ShareFloat),
            ("forecast", "forecast", PerformanceForecast),
            ("express", "express", PerformanceExpress),
        ):
            df = await asyncio.to_thread(
                getattr(self.pro, api), ts_code=ts_code, start_date=start, end_date=end
            )
            result[key] = await upsert_model(db, model, df, None, replace_stock=ts_code)
        return result


def latest_disclosed_period(today: date | None = None) -> str:
    """最近一个「法定披露截止日已过」的报告期（YYYYMMDD）。

    一季报 4/30、半年报 8/31、三季报 10/31、年报次年 4/30 截止。按截止日而不是
    「上一季末」取数，才不会在季末刚过、报表尚未披露时拉回一堆空结果。
    """
    today = today or date.today()

    def deadline_of(period: date) -> date:
        # 报告期月份 → (截止月份, 截止日)；年报的截止日在次年
        month, day = {3: (4, 30), 6: (8, 31), 9: (10, 31), 12: (4, 30)}[period.month]
        year = period.year + (1 if period.month == 12 else 0)
        return date(year, month, day)

    year = today.year
    for _ in range(6):  # 最多回看 6 年
        for month, day in ((12, 31), (9, 30), (6, 30), (3, 31)):
            period = date(year, month, day)
            if period <= today and deadline_of(period) <= today:
                return period.strftime("%Y%m%d")
        year -= 1
    return today.strftime("%Y%m%d")
