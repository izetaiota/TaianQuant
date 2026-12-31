"""
RBAC 权限模型
- User          用户表
- Role          角色表
- Permission    权限（按钮/菜单）表
- UserRole      用户-角色 多对多
- RolePermission 角色-权限 多对多
"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class UserRole(Base):
    __tablename__ = "user_role"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_role.id", ondelete="CASCADE"), primary_key=True)


class RolePermission(Base):
    __tablename__ = "role_permission"
    role_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_role.id", ondelete="CASCADE"), primary_key=True)
    perm_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_permission.id", ondelete="CASCADE"), primary_key=True)


class User(Base):
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="登录用户名")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False, comment="bcrypt 哈希密码")
    email: Mapped[str | None] = mapped_column(String(128), unique=True, comment="邮箱")
    nickname: Mapped[str | None] = mapped_column(String(64), comment="昵称")
    avatar: Mapped[str | None] = mapped_column(Text, comment="头像 URL")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False, comment="超级管理员")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    roles: Mapped[list["Role"]] = relationship("Role", secondary="user_role", back_populates="users", lazy="selectin")
    profile: Mapped["UserProfile | None"] = relationship(
        "UserProfile", back_populates="user", lazy="selectin", uselist=False
    )


class Role(Base):
    __tablename__ = "sys_role"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, comment="角色代码 R_SUPER/R_ADMIN/R_NORMAL")
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="角色名称")
    description: Mapped[str | None] = mapped_column(Text, comment="角色描述")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    users: Mapped[list["User"]] = relationship("User", secondary="user_role", back_populates="roles")
    permissions: Mapped[list["Permission"]] = relationship(
        "Permission", secondary="role_permission", back_populates="roles", lazy="selectin"
    )


class Permission(Base):
    __tablename__ = "sys_permission"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="权限代码 如 B_STOCK_READ")
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="权限名称")
    type: Mapped[str] = mapped_column(String(16), default="button", comment="类型: menu/button/api")
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    roles: Mapped[list["Role"]] = relationship(
        "Role", secondary="role_permission", back_populates="permissions"
    )


class UserProfile(Base):
    __tablename__ = "user_profile"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    real_name: Mapped[str | None] = mapped_column(String(64), comment="真实姓名")
    gender: Mapped[str | None] = mapped_column(String(16), comment="性别")
    mobile: Mapped[str | None] = mapped_column(String(32), comment="手机号")
    address: Mapped[str | None] = mapped_column(String(255), comment="地址")
    bio: Mapped[str | None] = mapped_column(Text, comment="个人介绍")
    tags: Mapped[str | None] = mapped_column(String(255), comment="标签，逗号分隔")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user: Mapped["User"] = relationship("User", back_populates="profile")


class LoginLog(Base):
    """登录日志"""

    __tablename__ = "login_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False, comment="登录用户名")
    ip: Mapped[str | None] = mapped_column(String(64), comment="登录IP")
    location: Mapped[str | None] = mapped_column(String(128), comment="登录位置")
    os: Mapped[str | None] = mapped_column(String(64), comment="操作系统")
    browser: Mapped[str | None] = mapped_column(String(64), comment="浏览器")
    status: Mapped[str] = mapped_column(String(16), default="success", comment="状态 success/failed")
    login_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, comment="登录时间")


class OperLog(Base):
    """操作日志"""

    __tablename__ = "oper_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, comment="操作用户ID")
    username: Mapped[str | None] = mapped_column(String(64), comment="操作用户名")
    ip: Mapped[str | None] = mapped_column(String(64), comment="操作IP")
    location: Mapped[str | None] = mapped_column(String(128), comment="操作地点")
    method: Mapped[str | None] = mapped_column(String(16), comment="请求方式")
    path: Mapped[str | None] = mapped_column(String(255), comment="请求路由")
    service_name: Mapped[str | None] = mapped_column(String(128), comment="业务名称")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, comment="操作时间")


class UserPreference(Base):
    """用户个性化偏好（工作台/驾驶舱版面、关注板块、自选股等）"""

    __tablename__ = "user_preference"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    cockpit_layout: Mapped[dict | None] = mapped_column(JSONB, comment="驾驶舱自定义版面与偏好 JSON")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
