"""AI 股票分析任务模型"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AnalysisTask(Base):
    """AI 股票分析任务 — 记录提交、进度、结果"""

    __tablename__ = "analysis_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True, comment="Celery 任务 UUID")
    user_id: Mapped[int | None] = mapped_column(Integer, comment="提交用户 ID")

    # 分析标的
    ts_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="TS 股票代码")
    stock_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="股票名称")
    market_type: Mapped[str] = mapped_column(String(8), nullable=False, default="A", comment="A/HK/US")

    # 分析配置
    analysis_depth: Mapped[str] = mapped_column(String(16), nullable=False, default="standard", comment="quick/standard/deep")
    analyst_types: Mapped[list | None] = mapped_column(JSONB, comment='["market","fundamentals","news"]')
    provider: Mapped[str | None] = mapped_column(String(32), comment="分析师模型 provider ID")
    deep_provider: Mapped[str | None] = mapped_column(String(32), comment="研究总监模型 provider ID，空则与 provider 相同")

    # 运行状态
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending",
        comment="pending/running/success/failed",
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, comment="0-100 进度百分比")
    current_step: Mapped[str | None] = mapped_column(String(64), comment="当前执行步骤名称")

    # 结果存储
    result: Mapped[dict | None] = mapped_column(JSONB, comment="最终分析结果 JSON")
    agent_reports: Mapped[dict | None] = mapped_column(JSONB, comment="各 Agent 分析报告 JSON")
    error_msg: Mapped[str | None] = mapped_column(Text, comment="错误信息")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, comment="完成时间")
