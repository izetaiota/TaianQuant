"""短线情绪相关数据模型 — 涨跌停池、开盘啦榜单与题材、龙虎榜、游资名录、情绪快照"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Date, DateTime, Index, Integer, Numeric, PrimaryKeyConstraint, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StockLimitPool(Base):
    """涨跌停池 — 对应 Tushare limit_list_d 接口（TimescaleDB 超表，按 trade_date 分区）

    该接口一次返回当日三类股票，用 limit_type 区分：
    U=涨停、Z=炸板（盘中触及涨停价但收盘未封住）、D=跌停。
    limit_times 为连续板数（涨停为连板数，跌停为连续跌停天数），部分行为空，按 1 处理。
    复合主键 (trade_date, ts_code) 满足 TimescaleDB 分区列必须在主键中的要求。
    """

    __tablename__ = "stock_limit_pool"
    __table_args__ = (
        PrimaryKeyConstraint("trade_date", "ts_code", name="pk_stock_limit_pool"),
    )

    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="股票名称")
    industry: Mapped[str | None] = mapped_column(String(32), comment="所属行业")
    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="收盘价")
    pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="涨跌幅%")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="成交额")
    limit_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="涨跌停价")
    float_mv: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="流通市值(万元)")
    total_mv: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="总市值(万元)")
    turnover_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="换手率%")
    fd_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="封单金额")
    first_time: Mapped[str | None] = mapped_column(String(8), comment="首次涨跌停时间 HH:MM:SS")
    last_time: Mapped[str | None] = mapped_column(String(8), comment="最后涨跌停时间 HH:MM:SS")
    open_times: Mapped[int | None] = mapped_column(Integer, comment="打开次数")
    up_stat: Mapped[str | None] = mapped_column(String(16), comment="N天M板")
    limit_times: Mapped[int | None] = mapped_column(Integer, comment="连续板数")
    limit_type: Mapped[str] = mapped_column(String(1), nullable=False, comment="U涨停/Z炸板/D跌停")


class StockKplLimit(Base):
    """开盘啦榜单 — 对应 Tushare kpl_list 接口（TimescaleDB 超表，按 trade_date 分区）

    相比 limit_list_d 多出「涨停原因 lu_desc」与「炒作题材 theme」，是逐股题材归因的权威来源。
    复合主键 (trade_date, ts_code, tag) 满足 TimescaleDB 分区列必须在主键中的要求。
    """

    __tablename__ = "stock_kpl_limit"
    __table_args__ = (
        PrimaryKeyConstraint("trade_date", "ts_code", "tag", name="pk_stock_kpl_limit"),
    )

    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="股票名称")

    lu_time: Mapped[str | None] = mapped_column(String(8), comment="涨停时间")
    ld_time: Mapped[str | None] = mapped_column(String(8), comment="跌停时间")
    open_time: Mapped[str | None] = mapped_column(String(8), comment="开板时间")
    last_time: Mapped[str | None] = mapped_column(String(8), comment="最后封板时间")

    lu_desc: Mapped[str | None] = mapped_column(String(64), comment="涨停原因")
    tag: Mapped[str] = mapped_column(String(8), nullable=False, comment="榜单类型 涨停/炸板/跌停")
    theme: Mapped[str | None] = mapped_column(String(255), comment="炒作题材（顿号分隔）")
    status: Mapped[str | None] = mapped_column(String(16), comment="板型 首板/N连板/N天M板")

    net_change: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="净额")
    bid_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="竞价金额")
    limit_order: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="涨停委买额")
    lu_limit_order: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="涨停锁仓额")
    lu_bid_vol: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="涨停竞价成交量")
    bid_change: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="竞价金额变化")
    bid_turnover: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="竞价换手率%")
    bid_pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="竞价涨幅%")
    rt_pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="实时涨幅%")

    pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="涨跌幅%")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="成交额")
    turnover_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="换手率%")
    free_float: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="实际流通股(股)")


class ThemeKpl(Base):
    """开盘啦题材库（每日快照）— 对应 Tushare kpl_concept 接口"""

    __tablename__ = "theme_kpl"
    __table_args__ = (
        UniqueConstraint("trade_date", "ts_code", name="uq_theme_kpl"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="题材代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="题材名称")
    z_t_num: Mapped[int | None] = mapped_column(Integer, comment="涨停家数")
    up_num: Mapped[int | None] = mapped_column(Integer, comment="上涨家数")


class ThemeKplCons(Base):
    """开盘啦题材成分 — 对应 Tushare kpl_concept_cons 接口

    每日只同步当日热度前 N 的题材（见 short_term_tasks.task_sync_theme_daily），
    desc 说明该股属于此题材的原因，hot_num 为题材热度。
    """

    __tablename__ = "theme_kpl_cons"
    __table_args__ = (
        UniqueConstraint("ts_code", "con_code", "trade_date", name="uq_theme_kpl_cons"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="题材代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="题材名称")
    con_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="成分股代码")
    con_name: Mapped[str | None] = mapped_column(String(64), comment="成分股名称")
    desc: Mapped[str | None] = mapped_column(Text, comment="入选原因")
    hot_num: Mapped[int | None] = mapped_column(Integer, comment="题材热度")


class StockTopList(Base):
    """龙虎榜每日明细 — 对应 Tushare top_list 接口"""

    __tablename__ = "stock_top_list"
    __table_args__ = (
        UniqueConstraint("trade_date", "ts_code", name="uq_stock_top_list"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="股票名称")

    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="收盘价")
    pct_change: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="涨跌幅%")
    turnover_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="换手率%")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="总成交额")
    l_sell: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="龙虎榜卖出额")
    l_buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="龙虎榜买入额")
    l_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="龙虎榜成交额")
    net_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="龙虎榜净买入额")
    net_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="龙虎榜净买入额占比%")
    amount_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="龙虎榜成交额占比%")
    reason: Mapped[str | None] = mapped_column(String(255), comment="上榜原因")


class StockTopInst(Base):
    """龙虎榜营业部明细 — 对应 Tushare top_inst 接口

    exalter 为营业部全称；同一股票可因多个上榜原因出现多条，没有业务唯一键，
    同步时按交易日整体替换。体量不大（每日几百行），不做超表。
    """

    __tablename__ = "stock_top_inst"
    __table_args__ = (
        Index("ix_stock_top_inst_code", "ts_code", "trade_date"),
        Index("ix_stock_top_inst_exalter", "exalter"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    exalter: Mapped[str | None] = mapped_column(String(128), comment="营业部名称")
    buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="买入额")
    buy_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="买入占比%")
    sell: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="卖出额")
    sell_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="卖出占比%")
    net_buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="净买入额")
    side: Mapped[str | None] = mapped_column(String(1), comment="0买方/1卖方")
    reason: Mapped[str | None] = mapped_column(String(255), comment="上榜原因")


class TraderDirectory(Base):
    """游资名录 — 对应 Tushare hm_list 接口

    由数据方维护「游资 → 常用营业部」的对应关系，比静态席位映射表更不容易因券商更名而失效。
    """

    __tablename__ = "trader_directory"

    name: Mapped[str] = mapped_column(String(64), primary_key=True, comment="游资名称")
    desc: Mapped[str | None] = mapped_column(Text, comment="风格简介")
    orgs: Mapped[list | None] = mapped_column(JSONB, comment="常用营业部简称列表")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class MarketEmotionSnapshot(Base):
    """市场情绪快照（每日一行，由 market_emotion 服务计算）

    raw 保存全部原始指标，便于日后调整权重时无需重新取数即可重算。
    """

    __tablename__ = "market_emotion_snapshot"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True, comment="交易日期")
    model_version: Mapped[str] = mapped_column(String(16), nullable=False, comment="模型版本")
    emotion_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="情绪总分 0-100")
    heat: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="热度分")
    profit: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="赚钱效应分")
    structure: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="结构分")
    phase: Mapped[str | None] = mapped_column(String(16), comment="周期阶段")
    confidence: Mapped[str | None] = mapped_column(String(16), comment="置信度 正式/中等/较低/试运行")
    history_samples: Mapped[int] = mapped_column(Integer, default=0, comment="参与分位计算的历史样本数")
    raw: Mapped[dict | None] = mapped_column(JSONB, comment="原始指标与分项")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
