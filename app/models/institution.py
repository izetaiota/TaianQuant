"""机构持仓相关数据模型"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class InstitutionHolding(Base):
    """机构持股汇总（来自前十大流通股东季报，Tushare top10_floatholders）"""

    __tablename__ = "institution_holding"
    __table_args__ = (
        UniqueConstraint("ts_code", "period", name="uq_inst_holding_code_period"),
        {"comment": "机构持股汇总（前十大流通股东，按季）"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    period: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="报告期")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="最早公告日")

    # 机构持股家数
    inst_count: Mapped[int] = mapped_column(Integer, default=0, comment="机构持股总家数（前十大中）")
    fund_count: Mapped[int] = mapped_column(Integer, default=0, comment="F=基金")
    social_count: Mapped[int] = mapped_column(Integer, default=0, comment="S=社保")
    qfii_count: Mapped[int] = mapped_column(Integer, default=0, comment="G=QFII")
    broker_count: Mapped[int] = mapped_column(Integer, default=0, comment="U=券商/B=银行")
    national_count: Mapped[int] = mapped_column(Integer, default=0, comment="国家队主体家数（汇金/证金等）")

    # 持股比例（%，前十大机构合计）
    inst_hold_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="机构合计持股比例%")
    fund_hold_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="基金合计持股比例%")
    national_hold_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="国家队合计持股比例%")

    # 持股明细（JSONB：[{holder_name, hold_ratio, holder_type}, ...]）
    holders: Mapped[list | None] = mapped_column(JSONB, comment="机构持股明细")
    data_source: Mapped[str] = mapped_column(String(16), default="tushare", comment="数据来源")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class HsgtMoneyFlow(Base):
    """沪深港通资金流向（Tushare moneyflow_hsgt，日频，每日 1 行）

    A股北向「每日持股明细」已停止披露（northbound_hold 无法继续更新），
    本表是仍在正常披露的替补口径。单位沿用 Tushare 原始口径：**百万元**。
    """

    __tablename__ = "hsgt_money_flow"
    __table_args__ = (
        UniqueConstraint("trade_date", name="uq_hsgt_flow_date"),
        {"comment": "沪深港通资金流向（日频，单位：百万元）"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="交易日")

    hgt: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="沪股通（百万元）")
    sgt: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="深股通（百万元）")
    north_money: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="北向资金合计（百万元）")
    south_money: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="南向资金合计（百万元）")
    ggt_ss: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="港股通（上海，百万元）")
    ggt_sz: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="港股通（深圳，百万元）")

    data_source: Mapped[str] = mapped_column(String(16), default="tushare", comment="数据来源")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class HsgtTop10(Base):
    """沪深股通十大成交股（Tushare hsgt_top10，日频，每日约 20 行）"""

    __tablename__ = "hsgt_top10"
    __table_args__ = (
        UniqueConstraint("trade_date", "ts_code", "market_type", name="uq_hsgt_top10_date_code_mkt"),
        {"comment": "沪深股通十大成交股（日频）"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="交易日")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="TS代码")
    name: Mapped[str] = mapped_column(String(64), comment="股票名称")
    market_type: Mapped[str] = mapped_column(String(4), default="1", comment="1=沪市 3=深市")

    rank: Mapped[int | None] = mapped_column(Integer, comment="成交额排名")
    close: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), comment="收盘价")
    change: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), comment="涨跌额")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="成交金额（元）")
    net_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="净买入额（元）")
    buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="买入金额（元）")
    sell: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="卖出金额（元）")

    data_source: Mapped[str] = mapped_column(String(16), default="tushare", comment="数据来源")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class NorthboundHold(Base):
    """北向资金持股（陆股通，AKShare 东方财富）"""

    __tablename__ = "northbound_hold"
    __table_args__ = (
        UniqueConstraint("ts_code", "trade_date", "market", name="uq_nb_hold_code_date_mkt"),
        {"comment": "北向资金持股（沪/深股通，日频）"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64))
    market: Mapped[str] = mapped_column(String(4), default="SH", comment="SH=沪股通 SZ=深股通")

    hold_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="持股数量（万股）")
    hold_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="持股占流通股比例%")
    hold_change: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="较上日变化（万股）")
    hold_change_5d: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="5日累计变化（万股）")
    hold_market_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="持股市值（万元）")
    data_source: Mapped[str] = mapped_column(String(16), default="akshare")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class EtfPool(Base):
    """重点观测宽基与行业 ETF 池"""

    __tablename__ = "etf_pool"
    __table_args__ = (
        UniqueConstraint("ts_code", name="uq_etf_pool_code"),
        {"comment": "重点观测宽基与行业 ETF 池"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="ETF TS代码")
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="ETF 名称")
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, default="hs300", comment="指数分类：hs300/zz500/zz1000/sz50/cyb/kc50/industry"
    )
    benchmark_index: Mapped[str | None] = mapped_column(String(64), comment="跟踪指数")
    is_core_22: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否属于核心22只宽基样本池")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用同步")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class EtfDailyShare(Base):
    """ETF 每日份额与代理净申赎（Tushare fund_share + fund_daily）"""

    __tablename__ = "etf_daily_share"
    __table_args__ = (
        UniqueConstraint("ts_code", "trade_date", name="uq_etf_share_code_date"),
        {"comment": "ETF 每日份额与估算净申赎（日频）"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="ETF TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="交易日")
    fd_share: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="当日基金份额（万份）")
    pre_share: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="上一交易日份额（万份）")
    share_change: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="当日净申赎份额变化（万份）")
    close: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), comment="当日收盘价（元）")
    net_inflow_amt: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="估算净申赎金额（亿元）")
    data_source: Mapped[str] = mapped_column(String(16), default="tushare", comment="数据来源")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class EtfHolderSnapshot(Base):
    """ETF 定期报告前十大持有人快照（来源：巨潮资讯等公开披露）"""

    __tablename__ = "etf_holder_snapshot"
    __table_args__ = (
        UniqueConstraint("ts_code", "period", "holder_name", name="uq_etf_holder_code_period_name"),
        {"comment": "ETF 定期报告前十大持有人快照"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True, comment="ETF TS代码")
    period: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="报告期")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告披露日")
    rank: Mapped[int | None] = mapped_column(Integer, comment="持有人排名")
    holder_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="持有人名称")
    is_national: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否国家队主体")
    hold_share: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="持有份额（万份）")
    hold_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="占上市/总份额比例（%）")
    share_change: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="较上期变化份额（万份）")
    source_url: Mapped[str | None] = mapped_column(String(512), comment="公告出处链接")
    data_source: Mapped[str] = mapped_column(String(16), default="cninfo", comment="数据来源")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
