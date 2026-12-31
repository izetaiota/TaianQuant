"""监控评估 — 监控池、规则、触发事件、通知记录与持仓巡检快照

监控池里的标的分「自选」和「持仓」两类。评估、规则求值、巡检都只读这些表；
这里不碰订单，也不做盘中盯盘。
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MonitorItem(Base):
    """监控池 — 自选或持仓。持仓填了成本价与股数才参与持仓巡检的盈亏与仓位计算"""

    __tablename__ = "monitor_item"
    __table_args__ = (UniqueConstraint("ts_code", name="uq_monitor_item_code"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS代码")
    name: Mapped[str | None] = mapped_column(String(64), comment="股票名称")
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="watch", comment="watch 自选 / position 持仓")
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), comment="持仓成本价")
    shares: Mapped[int | None] = mapped_column(Integer, comment="持仓股数")
    note: Mapped[str | None] = mapped_column(String(255), comment="备注")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否参与评估")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MonitorRule(Base):
    """监控规则 — 一个信号（或带阈值的条件）作用于一只标的或整个监控池"""

    __tablename__ = "monitor_rule"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="规则名称")
    signal: Mapped[str] = mapped_column(String(32), nullable=False, comment="信号 key，见 monitor_engine.SIGNALS / THRESHOLD_RULES")
    ts_code: Mapped[str | None] = mapped_column(String(16), comment="作用的标的，为空表示整个监控池")
    params: Mapped[dict | None] = mapped_column(JSONB, comment='阈值参数，如 {"value": 5}')
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="warning", comment="info/warning/critical")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notify: Mapped[bool] = mapped_column(Boolean, default=True, comment="触发时是否进入通知摘要")
    cooldown_days: Mapped[int] = mapped_column(Integer, default=1, comment="触发后多少个自然日内不重复提醒，0 或 1 表示每个交易日都可触发")
    last_fired_date: Mapped[date | None] = mapped_column(Date, comment="最近一次触发的交易日")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MonitorEvent(Base):
    """规则触发事件 — 同一规则、同一交易日、同一标的只留一条"""

    __tablename__ = "monitor_event"
    __table_args__ = (UniqueConstraint("rule_id", "trade_date", "ts_code", name="uq_monitor_event"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="关联规则 ID")
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str | None] = mapped_column(String(64))
    signal: Mapped[str] = mapped_column(String(32), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSONB, comment="触发时的取值")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class NotifyLog(Base):
    """通知记录 — event_key 用于幂等（同一事件只发一次）"""

    __tablename__ = "notify_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True,
                                            comment="brief_pre/brief_post/emotion_phase/monitor_digest/inspection/test")
    event_key: Mapped[str | None] = mapped_column(String(96), index=True, comment="幂等键，如 brief_pre:2026-12-04")
    channel: Mapped[str] = mapped_column(String(16), nullable=False, comment="feishu/dingtalk")
    title: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), nullable=False, comment="sent/failed/skipped")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class InspectionSnapshot(Base):
    """持仓巡检快照 — 同一交易日、同一持仓与风格组合只留最新一份"""

    __tablename__ = "inspection_snapshot"
    __table_args__ = (UniqueConstraint("trade_date", "fingerprint", name="uq_inspection_snapshot"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    profile: Mapped[str] = mapped_column(String(16), nullable=False, comment="aggressive/balanced/steady")
    fingerprint: Mapped[str] = mapped_column(String(64), comment="持仓与风格的指纹，持仓变了算另一份")
    holdings: Mapped[list | None] = mapped_column(JSONB, comment="逐只持仓的明细")
    metrics: Mapped[dict | None] = mapped_column(JSONB, comment="仓位、集中度、相关性等指标")
    scores: Mapped[dict | None] = mapped_column(JSONB, comment="四维评分与总分")
    warnings: Mapped[list | None] = mapped_column(JSONB, comment="触发的问题说明")
    notes: Mapped[list | None] = mapped_column(JSONB, comment="口径与估算说明")
    skipped: Mapped[list | None] = mapped_column(JSONB, comment="未计入的持仓及原因")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
