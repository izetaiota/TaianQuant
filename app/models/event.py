"""个股事件与观点类数据模型 — 研报、个股资金流、增减持、限售解禁、业绩预告 / 快报

这些数据在「AI 个股分析」执行前按需拉取目标标的，因此表结构只保留分析用得到的字段。
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Date, DateTime, Integer, Numeric, PrimaryKeyConstraint, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ResearchReport(Base):
    """卖方研报 — 对应 Tushare report_rc 接口

    该接口限频很紧（每分钟 1 次），所以按标的落库并复用：同一标的 24 小时内不重复拉取。
    只代表第三方观点，不能作为事实依据。
    """

    __tablename__ = "stock_research_report"
    __table_args__ = (
        UniqueConstraint("ts_code", "report_date", "report_title", "org_name", name="uq_stock_research_report"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    report_date: Mapped[date | None] = mapped_column(Date, index=True, comment="报告日期")
    report_title: Mapped[str | None] = mapped_column(String(255), comment="报告标题")
    report_type: Mapped[str | None] = mapped_column(String(32), comment="报告类型")
    org_name: Mapped[str | None] = mapped_column(String(64), comment="机构名称")
    author_name: Mapped[str | None] = mapped_column(String(128), comment="作者")
    rating: Mapped[str | None] = mapped_column(String(16), comment="机构评级")
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="预测最高价")
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="预测最低价")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, comment="抓取时间")


class StockMoneyflow(Base):
    """个股资金流向 — 对应 Tushare moneyflow 接口（单位：万元）

    接口只提供四档（小单 / 中单 / 大单 / 超大单）的买入与卖出金额，以及一个独立计算的
    净流入额。实测净流入额无法由四档买卖金额推出（方向甚至可能相反），所以不存派生的
    「大单净额」列，需要时在读取处用买入减卖出计算，并与净流入额分开表述。
    """

    __tablename__ = "stock_moneyflow"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_moneyflow"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    buy_lg_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="大单买入金额")
    sell_lg_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="大单卖出金额")
    buy_elg_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="超大单买入金额")
    sell_elg_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="超大单卖出金额")
    net_mf_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="净流入额（数据方口径）")


class HolderTrade(Base):
    """股东增减持 — 对应 Tushare stk_holdertrade 接口

    不设业务唯一键：同一股东在同一天会有多条记录（实测有数量各不相同的三笔，也有一条带
    均价一条不带的重复披露），这些行各有含义、不能合并，也没有稳定字段可以区分。
    表按标的整体替换，跨次同步不会产生重复。
    """

    __tablename__ = "stock_holder_trade"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    holder_name: Mapped[str | None] = mapped_column(String(128), comment="股东名称")
    holder_type: Mapped[str | None] = mapped_column(String(4), comment="股东类型 G高管 P个人 C公司")
    in_de: Mapped[str | None] = mapped_column(String(4), comment="变动方向 IN增持 DE减持")
    change_vol: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="变动数量(股)")
    change_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), comment="占流通比例%")
    after_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), comment="变动后占流通比例%")
    avg_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="平均价格")


class ShareFloat(Base):
    """限售解禁 — 对应 Tushare share_float 接口

    同理不设业务唯一键：同一股东同一天解禁的股份可能分属不同股份类型。
    """

    __tablename__ = "stock_share_float"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    float_date: Mapped[date | None] = mapped_column(Date, comment="解禁日期")
    float_share: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="解禁股份(股)")
    float_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), comment="占总股本比例%")
    holder_name: Mapped[str | None] = mapped_column(String(128), comment="股东名称")
    share_type: Mapped[str | None] = mapped_column(String(32), comment="股份类型")


class PerformanceForecast(Base):
    """业绩预告 — 对应 Tushare forecast 接口（按标的整体替换，不设业务唯一键）"""

    __tablename__ = "stock_performance_forecast"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    end_date: Mapped[date | None] = mapped_column(Date, comment="报告期")
    type: Mapped[str | None] = mapped_column(String(16), comment="预告类型 预增/预减/扭亏/首亏等")
    p_change_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="净利润变动幅度下限%")
    p_change_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="净利润变动幅度上限%")
    net_profit_min: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="预告净利润下限(元)")
    net_profit_max: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="预告净利润上限(元)")
    summary: Mapped[str | None] = mapped_column(Text, comment="预告内容摘要")
    change_reason: Mapped[str | None] = mapped_column(Text, comment="变动原因")


class PerformanceExpress(Base):
    """业绩快报 — 对应 Tushare express 接口（按标的整体替换，不设业务唯一键）"""

    __tablename__ = "stock_performance_express"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    end_date: Mapped[date | None] = mapped_column(Date, comment="报告期")
    revenue: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业总收入(元)")
    operate_profit: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业利润(元)")
    n_income: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="净利润(元)")
    yoy_net_profit: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="净利润同比增长率%")
    perf_summary: Mapped[str | None] = mapped_column(Text, comment="业绩简要说明")
