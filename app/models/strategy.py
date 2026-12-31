from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Index, Integer, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Strategy(Base):
    """策略定义"""

    __tablename__ = "trading_strategy"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, comment="策略名称")
    strategy_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="策略类型: ma_cross/rsi/macd/custom")
    description: Mapped[str | None] = mapped_column(Text, comment="策略描述")
    params: Mapped[dict | None] = mapped_column(JSON, comment="策略参数（JSON）")
    status: Mapped[str] = mapped_column(String(16), default="active", comment="active/paused/archived/disabled")
    health_state: Mapped[str] = mapped_column(String(16), default="active", comment="active/monitoring/decayed/disabled")
    decay_streak: Mapped[int] = mapped_column(Integer, default=0, comment="连续触发衰减次数")
    recovery_streak: Mapped[int] = mapped_column(Integer, default=0, comment="连续健康恢复次数")
    decay_metrics: Mapped[dict | None] = mapped_column(JSON, comment="最近衰减状态机指标快照")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class BacktestTask(Base):
    """回测任务"""

    __tablename__ = "backtest_task"
    __table_args__ = (
        Index("ix_backtest_task_strategy", "strategy_id"),
        Index("ix_backtest_task_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    strategy_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="关联策略 ID")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="回测标的")
    start_date: Mapped[date] = mapped_column(Date, nullable=False, comment="回测开始日期")
    end_date: Mapped[date] = mapped_column(Date, nullable=False, comment="回测结束日期")
    initial_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=1000000, comment="初始资金")
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="pending/running/done/failed")
    error_msg: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class BacktestResult(Base):
    """回测结果"""

    __tablename__ = "backtest_result"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True, comment="关联回测任务 ID")

    total_return: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="总收益率%")
    annual_return: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="年化收益率%")
    sharpe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="夏普比率")
    max_drawdown: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="最大回撤%")
    win_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="胜率%")
    trade_count: Mapped[int | None] = mapped_column(Integer, comment="交易次数")
    profit_factor: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="盈亏比")
    calmar_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="Calmar 比率")
    t_stat: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="收益 t 统计量")
    max_underwater_days: Mapped[int | None] = mapped_column(Integer, comment="最长水下天数")

    equity_curve: Mapped[list | None] = mapped_column(JSON, comment="资金曲线 [{date, equity}]")
    trades: Mapped[list | None] = mapped_column(JSON, comment="交易记录列表")
    config_snapshot: Mapped[dict | None] = mapped_column(JSON, comment="费率/滑点/撮合口径快照")
    quality_report: Mapped[dict | None] = mapped_column(JSON, comment="样本外与过拟合质量检查结论")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ResearchLog(Base):
    """回测研究日志（记录每次变体参数、样本区间与样本外检查，防数据窥探）"""

    __tablename__ = "research_log"
    __table_args__ = (
        Index("ix_research_log_strategy_variant", "strategy_id", "variant_index"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    strategy_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="策略 ID")
    task_id: Mapped[int | None] = mapped_column(BigInteger, comment="关联回测任务 ID")
    strategy_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False)
    variant_index: Mapped[int] = mapped_column(Integer, default=1, comment="该策略第几次试验变体")
    params: Mapped[dict | None] = mapped_column(JSON, comment="参数快照")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_return: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    sharpe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    t_stat: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    oos_sharpe: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="样本外夏普比率")
    passed_quality: Mapped[bool] = mapped_column(default=False, comment="是否通过过拟合与质量门槛")
    conclusion: Mapped[str | None] = mapped_column(Text, comment="质量检查诊断摘要")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AlertRule(Base):
    """监控告警规则"""

    __tablename__ = "alert_rule"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="告警名称")
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="price_change/vol_anomaly/system_health/data_gap")
    target: Mapped[str | None] = mapped_column(String(64), comment="监控对象（ts_code 或 system）")
    threshold: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="阈值")
    status: Mapped[str] = mapped_column(String(16), default="active", comment="active/paused")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AlertEvent(Base):
    """告警事件记录"""

    __tablename__ = "alert_event"
    __table_args__ = (
        Index("ix_alert_event_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[int | None] = mapped_column(BigInteger, comment="关联规则 ID")
    level: Mapped[str] = mapped_column(String(16), nullable=False, comment="info/warning/critical")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    is_resolved: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CustomSignal(Base):
    """统一自定义信号（字段 + 运算符 + 阈值/参照字段，选股器/回测/监控三处共用）"""

    __tablename__ = "custom_signal"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    signal_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="唯一标识")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="信号名称")
    description: Mapped[str | None] = mapped_column(Text, comment="规则说明")
    direction: Mapped[int] = mapped_column(Integer, default=1, comment="1偏多 / -1偏空 / 0中性")
    logic: Mapped[str] = mapped_column(String(8), default="AND", comment="条件组合 AND/OR")
    conditions: Mapped[list] = mapped_column(JSON, nullable=False, comment="触发条件列表")
    sell_conditions: Mapped[list | None] = mapped_column(JSON, comment="可选回测出场条件列表")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class StockTradePlan(Base):
    """盘前冻结的个股 7 要素交易计划（与策略级 ResearchLog 隔离）"""

    __tablename__ = "stock_trade_plan"
    __table_args__ = (
        Index("ix_stock_trade_plan_code_date", "ts_code", "plan_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="股票名称")
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, comment="计划日期")
    adjust_mode: Mapped[str] = mapped_column(String(16), default="qfq", comment="复权口径 qfq/raw")

    market_and_sector: Mapped[str | None] = mapped_column(Text, comment="1.大盘与板块背景")
    entry_rationale: Mapped[str | None] = mapped_column(Text, comment="2.结构段落与入场理由")
    entry_trigger: Mapped[str | None] = mapped_column(Text, comment="3.触发条件(盘中/收盘)")
    entry_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="拟入场参考价")
    max_entry_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="3b.追高上限P_max")
    invalidation_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="4.逻辑失效止损价")
    first_resistance: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="5.第一观察阻力下沿(新高可空)")
    early_exit_rule: Mapped[str | None] = mapped_column(Text, comment="6.双独立提前离场条件")
    trailing_stop_rule: Mapped[str | None] = mapped_column(Text, comment="7.浮盈保护上移条件")

    skip_conditions: Mapped[str | None] = mapped_column(Text, comment="不参与/放弃条件")
    counter_hypothesis: Mapped[str | None] = mapped_column(Text, comment="相反解释与改判触发价")
    event_check_note: Mapped[str | None] = mapped_column(Text, comment="近7日公告/异动核对")

    space_risk_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="Space/Risk比")
    suggested_shares_100: Mapped[int | None] = mapped_column(Integer, comment="整手建议上限股数")
    benchmark_code: Mapped[str] = mapped_column(String(16), default="000001.SH", comment="对照基准指数")
    benchmark_entry_close: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="基准指数入场日收盘价")
    horizon_reviews: Mapped[dict | None] = mapped_column(JSON, comment="1M/3M/6M 无后见超额兑现不可变快照")
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="pending/executed/skipped/closed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class TradeReviewLedger(Base):
    """盘后复盘「三本账」归因记录（信号账 / 真实成交账 / 执行纪律账）"""

    __tablename__ = "trade_review_ledger"
    __table_args__ = (
        Index("ix_trade_review_ledger_plan", "plan_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    plan_id: Mapped[int | None] = mapped_column(BigInteger, comment="关联 StockTradePlan ID")
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    review_date: Mapped[date] = mapped_column(Date, nullable=False, comment="复盘日期")

    # 1) 信号统计账 + 两个日期分离
    signal_outcome: Mapped[str] = mapped_column(String(32), default="undecided", comment="hit_target_first/hit_invalid_first/undecided")
    first_extreme_date: Mapped[date | None] = mapped_column(Date, comment="极值出现日")
    confirm_judge_date: Mapped[date | None] = mapped_column(Date, comment="证据足以改判日")

    # 2) 实际成交账
    planned_entry_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    actual_fill_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    actual_shares: Mapped[int] = mapped_column(Integer, default=0, comment="实际成交股数(未成交记0)")
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), comment="成交偏差(基点)")
    pnl_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    # 3) 执行纪律账
    rule_adherence: Mapped[str] = mapped_column(String(32), default="rule_win", comment="rule_win/rule_loss/lucky_violation/bad_violation/skipped")
    deviation_note: Mapped[str | None] = mapped_column(Text, comment="偏离计划原因与改进项")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BacktestSnapshot(Base):
    """回测确定性冻结快照（SHA-256 校验，支持零联网离线复跑）"""

    __tablename__ = "backtest_snapshot"
    __table_args__ = (
        Index("ix_backtest_snapshot_hash", "snapshot_hash"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True, comment="关联回测任务 ID")
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False, comment="输入行情/信号/参数 SHA-256")
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="single", comment="single/portfolio/multi_factor")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, comment="确定性冻结输入包（行情帧+信号+配置+基准结果）")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PaperAccount(Base):
    """Paper / Shadow 模拟盘账户（支持 5m StockMinute / 1D StockDaily 推进结算）"""

    __tablename__ = "paper_account"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, comment="模拟盘名称")
    strategy_id: Mapped[int | None] = mapped_column(BigInteger, comment="绑定策略 ID（可选）")
    bar_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="5m", comment="5m 或 1D")
    initial_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=1000000)
    cash: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=1000000)
    total_equity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=1000000)
    nav: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=1)
    shadow_benchmark_code: Mapped[str] = mapped_column(String(16), nullable=False, default="000001.SH", comment="影子对照基准")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", comment="active/paused")
    config: Mapped[dict | None] = mapped_column(JSON, comment="费率/滑点/标的池配置")
    last_step_time: Mapped[datetime | None] = mapped_column(DateTime, comment="最近结算K线时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaperPosition(Base):
    """模拟盘持仓（遵循 A 股 T+1 可用股数约束）"""

    __tablename__ = "paper_position"
    __table_args__ = (
        Index("ix_paper_position_account_code", "account_id", "ts_code", unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False)
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="T+1 可卖股数")
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=0)
    last_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=0)
    last_buy_date: Mapped[date | None] = mapped_column(Date, comment="最近买入交易日（次日解锁 T+1）")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PaperOrder(Base):
    """模拟盘成交委托明细"""

    __tablename__ = "paper_order"
    __table_args__ = (
        Index("ix_paper_order_account_time", "account_id", "bar_time"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False, comment="buy/sell")
    shares: Mapped[int] = mapped_column(Integer, nullable=False)
    fill_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    fee_yuan: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=0)
    bar_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    bar_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="stock_minute_5m")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="filled")
    note: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PaperNavLog(Base):
    """模拟盘 vs 影子基准/实盘净值对照时序日志"""

    __tablename__ = "paper_nav_log"
    __table_args__ = (
        Index("ix_paper_nav_log_account_time", "account_id", "snap_time"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    snap_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    bar_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="stock_minute_5m")
    paper_equity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paper_nav: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    shadow_nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    nav_diff_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    tracking_error_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
