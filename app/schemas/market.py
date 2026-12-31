from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class StockBasicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ts_code: str
    symbol: str
    name: str
    area: str | None
    industry: str | None
    market: str | None
    list_date: str | None
    list_status: str | None


class StockDailyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ts_code: str
    trade_date: date
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    pre_close: Decimal | None
    change: Decimal | None
    pct_chg: Decimal | None
    vol: Decimal | None
    amount: Decimal | None


class SyncLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_name: str
    status: str
    records: int | None
    message: str | None
    started_at: datetime
    finished_at: datetime | None


class StockIndicatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ts_code: str
    trade_date: date
    ma5: Decimal | None
    ma10: Decimal | None
    ma20: Decimal | None
    ma60: Decimal | None
    ema12: Decimal | None
    ema26: Decimal | None
    macd_dif: Decimal | None
    macd_dea: Decimal | None
    macd_bar: Decimal | None
    rsi6: Decimal | None
    rsi14: Decimal | None
    boll_upper: Decimal | None
    boll_mid: Decimal | None
    boll_lower: Decimal | None
    kdj_k: Decimal | None
    kdj_d: Decimal | None
    kdj_j: Decimal | None
    atr14: Decimal | None
    obv: Decimal | None
    cci14: Decimal | None = None
    wr14: Decimal | None = None
    dmi_pdi: Decimal | None = None
    dmi_mdi: Decimal | None = None
    adx14: Decimal | None = None
    bias6: Decimal | None = None
    bias12: Decimal | None = None
    bias24: Decimal | None = None
    psy12: Decimal | None = None
    supertrend: Decimal | None = None
    supertrend_dir: Decimal | None = None


class CleanSummaryOut(BaseModel):
    ts_code: str
    total_rows: int
    null_counts: dict
    vol_anomalies: int
    price_limit_flags: int


class PageResult(BaseModel):
    total: int
    page: int
    page_size: int
    items: list
