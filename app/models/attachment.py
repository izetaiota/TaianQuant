"""附件管理模型"""
from datetime import datetime

from sqlalchemy import BigInteger, String, Text, DateTime, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AttachmentCategory(Base):
    __tablename__ = "attachment_category"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="分类名称")
    parent_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="父分类ID")
    sort: Mapped[int] = mapped_column(Integer, default=0, comment="排序")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Attachment(Base):
    __tablename__ = "attachment"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False, comment="存储文件名")
    original_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="文件访问路径")
    file_size: Mapped[int] = mapped_column(BigInteger, default=0, comment="文件大小(bytes)")
    mime_type: Mapped[str | None] = mapped_column(String(128), comment="MIME类型")
    category_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="分类ID")
    storage_type: Mapped[str] = mapped_column(String(32), default="本地存储", comment="存储类型")
    uploader_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="上传者ID")
    uploader_name: Mapped[str | None] = mapped_column(String(64), comment="上传者名称")
    remark: Mapped[str | None] = mapped_column(Text, comment="备注")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, comment="上传时间")
