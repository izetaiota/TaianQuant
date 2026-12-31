"""AI 聊天记录模型"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class AiChatSession(Base):
    __tablename__ = "ai_chat_session"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属用户ID")
    title: Mapped[str] = mapped_column(String(200), default="新对话", comment="会话标题")
    provider: Mapped[str | None] = mapped_column(String(64), comment="模型服务商")
    model: Mapped[str | None] = mapped_column(String(128), comment="模型名称")
    message_count: Mapped[int] = mapped_column(Integer, default=0, comment="消息数量")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")

    messages: Mapped[list["AiChatMessage"]] = relationship(
        "AiChatMessage",
        back_populates="session",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="AiChatMessage.created_at",
    )


class AiChatMessage(Base):
    __tablename__ = "ai_chat_message"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("ai_chat_session.id", ondelete="CASCADE"), nullable=False, index=True, comment="会话ID")
    role: Mapped[str] = mapped_column(String(16), comment="角色 user/assistant/system")
    content: Mapped[str] = mapped_column(Text, comment="消息内容")
    provider: Mapped[str | None] = mapped_column(String(64), comment="模型服务商")
    model: Mapped[str | None] = mapped_column(String(128), comment="模型名称")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True, comment="创建时间")

    session: Mapped["AiChatSession"] = relationship("AiChatSession", back_populates="messages", lazy="selectin")
