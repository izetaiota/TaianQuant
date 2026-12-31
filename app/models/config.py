"""系统配置表 - 键值对存储运行时配置"""
from datetime import datetime

from sqlalchemy import String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SystemConfig(Base):
    __tablename__ = "system_config"

    key: Mapped[str] = mapped_column(String(128), primary_key=True, comment="配置键")
    value: Mapped[str | None] = mapped_column(Text, nullable=True, comment="配置值")
    group: Mapped[str] = mapped_column(String(64), default="default", comment="配置分组")
    remark: Mapped[str | None] = mapped_column(String(255), comment="备注")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )
