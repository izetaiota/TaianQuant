from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrategyCreate(BaseModel):
    name: str = Field(..., max_length=128)
    strategy_type: str = Field(..., description="ma_cross / rsi / macd / custom")
    description: str | None = None
    params: dict[str, Any] | None = None


class StrategyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    strategy_type: str
    description: str | None
    params: dict | None
    status: str
    health_state: str = "active"
    decay_streak: int = 0
    recovery_streak: int = 0
    decay_metrics: dict | None = None
    created_at: datetime


class BacktestTaskCreate(BaseModel):
    strategy_id: int
    ts_code: str = Field(..., description="如 600519.SH")
    start_date: date
    end_date: date
    initial_capital: Decimal = Field(default=Decimal("1000000"), ge=10000)


class BacktestTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    strategy_id: int
    ts_code: str
    start_date: date
    end_date: date
    initial_capital: Decimal
    status: str
    error_msg: str | None
    created_at: datetime
    finished_at: datetime | None


class BacktestResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    total_return: Decimal | None
    annual_return: Decimal | None
    sharpe_ratio: Decimal | None
    max_drawdown: Decimal | None
    win_rate: Decimal | None
    trade_count: int | None
    profit_factor: Decimal | None
    calmar_ratio: Decimal | None = None
    t_stat: Decimal | None = None
    max_underwater_days: int | None = None
    equity_curve: list | None
    trades: list | None
    config_snapshot: dict | None = None
    quality_report: dict | None = None
    created_at: datetime


class ResearchLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    strategy_id: int
    task_id: int | None
    strategy_type: str
    ts_code: str
    variant_index: int
    params: dict | None
    start_date: date
    end_date: date
    total_return: Decimal | None
    sharpe_ratio: Decimal | None
    t_stat: Decimal | None
    oos_sharpe: Decimal | None
    passed_quality: bool
    conclusion: str | None
    created_at: datetime


class AlertRuleCreate(BaseModel):
    name: str = Field(..., max_length=128)
    rule_type: str = Field(..., description="price_change / vol_anomaly / system_health / data_gap")
    target: str | None = None
    threshold: Decimal | None = None


class AlertRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    rule_type: str
    target: str | None
    threshold: Decimal | None
    status: str
    created_at: datetime


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int | None
    level: str
    title: str
    detail: str | None
    is_resolved: bool
    created_at: datetime


class SystemHealthOut(BaseModel):
    status: str
    timescaledb: str
    redis: str
    rabbitmq: str
    latest_sync: datetime | None
    pending_alerts: int
