"""AI 股票分析 Pydantic 模型"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AnalysisCreateRequest(BaseModel):
    ts_code: str = Field(..., description="TS 代码，如 000001.SZ")
    stock_name: str = Field(..., description="股票名称，如 平安银行")
    market_type: str = Field("A", description="市场类型: A/HK/US")
    analysis_depth: str = Field("standard", description="分析深度: quick/standard/deep")
    analyst_types: list[str] = Field(
        default=["market", "fundamentals", "news"],
        description="参与分析的智能体列表",
    )
    provider: str | None = Field(None, description="分析师模型 provider ID（技术面/基本面/消息面）")
    deep_provider: str | None = Field(None, description="研究总监模型 provider ID，留空则与 provider 相同")


class AnalysisTaskResponse(BaseModel):
    id: int
    task_id: str
    ts_code: str
    stock_name: str
    market_type: str
    analysis_depth: str
    analyst_types: list[str] | None
    status: str
    progress: int
    current_step: str | None
    provider: str | None
    deep_provider: str | None
    result: dict | None
    agent_reports: dict | None
    error_msg: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class StockComparisonRequest(BaseModel):
    ts_codes: list[str] = Field(..., min_length=2, max_length=8, description="对比股票代码列表（2~8只）")
    period: str | None = Field(None, description="可选指定报告期 YYYYMMDD")


class MorningNoteRequest(BaseModel):
    trade_date: str | None = Field(None, description="可选基准交易日 YYYYMMDD，默认最近已收盘交易日")
    with_ai: bool = Field(False, description="是否调用已配置大模型生成晨会策略导语")
    provider: str | None = Field(None, description="大模型 provider ID")


class AnalysisProgressResponse(BaseModel):
    task_id: str
    status: str
    progress: int
    current_step: str | None
    message: str | None
    result: dict | None


class AnalysisListItem(BaseModel):
    id: int
    task_id: str
    ts_code: str
    stock_name: str
    analysis_depth: str
    status: str
    progress: int
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class StockComparisonRequest(BaseModel):
    ts_codes: list[str] = Field(..., min_length=2, max_length=8, description="对比股票代码列表（2~8只）")
    period: str | None = Field(None, description="可选指定报告期 YYYYMMDD")


class MorningNoteRequest(BaseModel):
    trade_date: str | None = Field(None, description="可选基准交易日 YYYYMMDD，默认最近已收盘交易日")
    with_ai: bool = Field(False, description="是否调用已配置大模型生成晨会策略导语")
    provider: str | None = Field(None, description="大模型 provider ID")
