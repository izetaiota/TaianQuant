from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Date, DateTime, Integer, Numeric, PrimaryKeyConstraint, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StockBasic(Base):
    """股票基本信息"""

    __tablename__ = "stock_basic"

    ts_code: Mapped[str] = mapped_column(String(16), primary_key=True, comment="TS代码")
    symbol: Mapped[str] = mapped_column(String(16), nullable=False, comment="股票代码")
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="股票名称")
    area: Mapped[str | None] = mapped_column(String(32), comment="地域")
    industry: Mapped[str | None] = mapped_column(String(64), comment="所属行业")
    market: Mapped[str | None] = mapped_column(String(16), comment="市场类型")
    list_date: Mapped[str | None] = mapped_column(String(8), comment="上市日期")
    list_status: Mapped[str | None] = mapped_column(String(4), comment="上市状态 L/D/P")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class StockDaily(Base):
    """日线行情（TimescaleDB 超表，按 trade_date 分区）
    复合主键 (ts_code, trade_date) 满足 TimescaleDB 分区列必须在主键中的要求。
    """

    __tablename__ = "stock_daily"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_daily"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    open: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="开盘价")
    high: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="最高价")
    low: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="最低价")
    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="收盘价")
    pre_close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="昨收价")
    change: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="涨跌额")
    pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="涨跌幅%")
    vol: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="成交量(手)")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="成交额(千元)")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class IndexDaily(Base):
    """指数日线行情（每日收盘后同步）"""

    __tablename__ = "index_daily"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_index_daily"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="指数代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="收盘点位")
    pre_close: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="昨收点位")
    change: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), comment="涨跌额")
    pct_chg: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="涨跌幅%")
    vol: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), comment="成交量(手)")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), comment="成交额(千元)")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class StockMinute(Base):
    """分钟线行情（TimescaleDB 超表，按 trade_time 分区）
    复合主键 (ts_code, trade_time) 满足 TimescaleDB 分区列必须在主键中的要求。
    """

    __tablename__ = "stock_minute"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_time", name="pk_stock_minute"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="交易时间")
    open: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    high: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    low: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    vol: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class StockIndicator(Base):
    """技术指标（TimescaleDB 超表，按 trade_date 分区）
    复合主键 (ts_code, trade_date) 满足 TimescaleDB 分区列约束。
    """

    __tablename__ = "stock_indicator"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_indicator"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")

    ma5: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    ma10: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    ma20: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    ma60: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    ema12: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    ema26: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))

    macd_dif: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    macd_dea: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    macd_bar: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))

    rsi6: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    rsi14: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    boll_upper: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    boll_mid: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    boll_lower: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))

    kdj_k: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    kdj_d: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    kdj_j: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    atr14: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    obv: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))

    # A 股扩展技术指标（CCI / WR / DMI / BIAS / PSY / SuperTrend）
    cci14: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    wr14: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    dmi_pdi: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    dmi_mdi: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    adx14: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    bias6: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    bias12: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    bias24: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    psy12: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    supertrend: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    supertrend_dir: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SyncLog(Base):
    """数据拉取日志"""

    __tablename__ = "sync_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="任务名称")
    status: Mapped[str] = mapped_column(String(16), nullable=False, comment="success/failed/running")
    records: Mapped[int | None] = mapped_column(BigInteger, comment="同步记录数")
    message: Mapped[str | None] = mapped_column(Text, comment="简短错误描述")
    error_detail: Mapped[str | None] = mapped_column(Text, comment="完整 traceback")
    retry_count: Mapped[int] = mapped_column(default=0, comment="第几次重试")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class StockDailyBasic(Base):
    """每日指标（PE/PB/市值等）— 对应 Tushare daily_basic 接口"""

    __tablename__ = "stock_daily_basic"
    __table_args__ = (
        UniqueConstraint("ts_code", "trade_date", name="uq_stock_daily_basic"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="当日收盘价")
    turnover_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="换手率%")
    turnover_rate_f: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="自由流通换手率%")
    volume_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="量比")
    pe: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="市盈率（总市值/净利润）")
    pe_ttm: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="市盈率TTM")
    pb: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="市净率")
    ps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="市销率")
    ps_ttm: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="市销率TTM")
    dv_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="股息率%")
    dv_ttm: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="股息率TTM%")
    total_share: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="总股本（万股）")
    float_share: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="流通股本（万股）")
    free_share: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="自由流通股本（万股）")
    total_mv: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="总市值（万元）")
    circ_mv: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="流通市值（万元）")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class IncomeStatement(Base):
    """利润表 — 对应 Tushare income 接口"""

    __tablename__ = "income_statement"
    __table_args__ = (
        UniqueConstraint("ts_code", "end_date", "report_type", name="uq_income_statement"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    f_ann_date: Mapped[date | None] = mapped_column(Date, comment="实际公告日期")
    end_date: Mapped[date] = mapped_column(Date, nullable=False, comment="报告期")
    report_type: Mapped[str | None] = mapped_column(String(4), comment="报告类型 1合并/11单季合并")
    comp_type: Mapped[str | None] = mapped_column(String(4), comment="公司类型")
    total_revenue: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业总收入")
    revenue: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业收入")
    total_cogs: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业总成本")
    operate_profit: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="营业利润")
    n_income: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="净利润")
    n_income_attr_p: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="归母净利润")
    basic_eps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="基本每股收益")
    diluted_eps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="稀释每股收益")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BalanceSheet(Base):
    """资产负债表 — 对应 Tushare balancesheet 接口"""

    __tablename__ = "balance_sheet"
    __table_args__ = (
        UniqueConstraint("ts_code", "end_date", "report_type", name="uq_balance_sheet"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    f_ann_date: Mapped[date | None] = mapped_column(Date, comment="实际公告日期")
    end_date: Mapped[date] = mapped_column(Date, nullable=False, comment="报告期")
    report_type: Mapped[str | None] = mapped_column(String(4), comment="报告类型")
    total_assets: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="资产总计")
    total_liab: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="负债合计")
    total_hldr_eqy_exc_min_int: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="归母股东权益")
    money_cap: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="货币资金")
    accounts_receiv: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="应收账款")
    inventories: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="存货")
    total_cur_assets: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="流动资产合计")
    total_nca: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="非流动资产合计")
    total_cur_liab: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="流动负债合计")
    total_ncl: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="非流动负债合计")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class TradeCalendar(Base):
    """交易日历 — 对应 Tushare trade_cal 接口（上交所口径，沪深京一致）

    定时任务据此判断是否开市，而不是按「星期几」粗略规避节假日。
    """

    __tablename__ = "trade_calendar"

    cal_date: Mapped[date] = mapped_column(Date, primary_key=True, comment="自然日")
    is_open: Mapped[int] = mapped_column(Integer, nullable=False, comment="是否交易日 1开市/0休市")
    pretrade_date: Mapped[date | None] = mapped_column(Date, comment="上一交易日")


class StockPriceLimit(Base):
    """涨跌停价格（Tushare stk_limit，TimescaleDB 超表，按 trade_date 分区）

    用于自行判定某只股票某日是否触及 / 封住 / 跌破涨跌停价。
    """

    __tablename__ = "stock_price_limit"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_price_limit"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    up_limit: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="涨停价")
    down_limit: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="跌停价")


class StockAdjFactor(Base):
    """每日复权因子（Tushare adj_factor，复合主键 ts_code + trade_date）

    与 StockDaily（未复权原始价格）配合使用：实时计算前复权（QFQ）基准序列，
    防止除权除息缺口被误判为跌破支撑或假突破。
    """

    __tablename__ = "stock_adj_factor"
    __table_args__ = (
        PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_adj_factor"),
    )

    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, comment="交易日期")
    adj_factor: Mapped[Decimal | None] = mapped_column(Numeric(16, 6), comment="复权因子")


class StockFinaIndicator(Base):
    """财务指标数据 — 对应 Tushare fina_indicator 接口（每只股票每个报告期一行）

    利润表 / 资产负债表只给原始科目；ROE、毛利率、同比增速、流动比等衍生指标
    由 Tushare 统一计算，直接取用可避免口径不一致。金额单位：元；比率单位：%。
    """

    __tablename__ = "stock_fina_indicator"
    __table_args__ = (
        UniqueConstraint("ts_code", "end_date", name="uq_stock_fina_indicator"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    end_date: Mapped[date] = mapped_column(Date, nullable=False, comment="报告期")

    eps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="基本每股收益")
    bps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="每股净资产")
    roe: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="净资产收益率(平均)")
    roe_waa: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="加权平均净资产收益率")
    roe_dt: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="净资产收益率(扣除非经常损益)")
    roe_yearly: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="年化净资产收益率")

    grossprofit_margin: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="销售毛利率%")
    netprofit_margin: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="销售净利率%")
    debt_to_assets: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="资产负债率%")
    current_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="流动比率")
    quick_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="速动比率")

    netprofit_yoy: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="归母净利润同比增长率%")
    dt_netprofit_yoy: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="扣非归母净利润同比增长率%")
    or_yoy: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="营业总收入同比增长率%")
    tr_yoy: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="营业收入同比增长率%")
    q_sales_yoy: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="单季营业总收入同比增长率%")

    profit_dedt: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="扣除非经常性损益后的净利润")
    ocfps: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), comment="每股经营活动现金流")
    ebit: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), comment="息税前利润")

    arturn: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="应收账款周转率")
    invturn: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="存货周转率")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CashFlowStatement(Base):
    """现金流量表 — 对应 Tushare cashflow 接口（只保留分析用得到的核心科目，单位：元）"""

    __tablename__ = "cash_flow_statement"
    __table_args__ = (
        UniqueConstraint("ts_code", "end_date", "report_type", name="uq_cash_flow_statement"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    ann_date: Mapped[date | None] = mapped_column(Date, comment="公告日期")
    f_ann_date: Mapped[date | None] = mapped_column(Date, comment="实际公告日期")
    end_date: Mapped[date] = mapped_column(Date, nullable=False, comment="报告期")
    report_type: Mapped[str | None] = mapped_column(String(4), comment="报告类型 1合并/11单季合并")

    n_cashflow_act: Mapped[Decimal | None] = mapped_column(Numeric(26, 4), comment="经营活动产生的现金流量净额")
    n_cashflow_inv_act: Mapped[Decimal | None] = mapped_column(Numeric(26, 4), comment="投资活动产生的现金流量净额")
    n_cash_flows_fnc_act: Mapped[Decimal | None] = mapped_column(Numeric(26, 4), comment="筹资活动产生的现金流量净额")
    c_fr_sale_sg: Mapped[Decimal | None] = mapped_column(Numeric(26, 4), comment="销售商品、提供劳务收到的现金")
    c_cash_equ_end_period: Mapped[Decimal | None] = mapped_column(Numeric(26, 4), comment="期末现金及现金等价物余额")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
