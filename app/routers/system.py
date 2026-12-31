"""
系统管理路由 —— 与 art-design-pro 前端字段格式对齐
User 字段映射: username→userName, email→userEmail, nickname→nickName,
              is_active→status('1'=正常,'4'=注销), roles→userRoles, created_at→createTime
Role 字段映射: id→roleId, name→roleName, code→roleCode, is_active→enabled
"""
import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.core.security import hash_password
from app.core.utils import fmt_dt
from app.models.auth import User, Role, Permission, UserProfile
from app.models.config import SystemConfig
from app.routers.auth import _is_super, current_user, require_perm, superuser_required

router = APIRouter(tags=["系统管理"])


# ------------------------------------------------------------------ #
# Helper: field transform
# ------------------------------------------------------------------ #

def _fmt_dt(dt: datetime | None) -> str:
    return fmt_dt(dt) or ""


def _user_to_dict(u: User) -> dict:
    profile = getattr(u, "profile", None)
    phone = (getattr(profile, "mobile", None) if profile else None) or getattr(u, "phone", "") or ""
    gender = (getattr(profile, "gender", None) if profile else None) or getattr(u, "gender", "") or ""
    roles = getattr(u, "roles", None) or []
    return {
        "id": u.id,
        "userName": u.username,
        "nickName": u.nickname or u.username,
        "userEmail": u.email or "",
        "userPhone": phone,
        "userGender": gender,
        "avatar": u.avatar or "",
        "status": "1" if u.is_active else "4",
        "isSuper": u.is_superuser,
        "userRoles": [r.code for r in roles],
        "roleNames": [r.name for r in roles],
        "createTime": _fmt_dt(u.created_at),
    }


def _role_to_dict(r: Role) -> dict:
    perms = getattr(r, "permissions", None) or []
    return {
        "roleId": r.id,
        "roleName": r.name,
        "roleCode": r.code,
        "description": r.description or "",
        "enabled": r.is_active,
        "permCount": len(perms),
        "permCodes": [p.code for p in perms],
        "createTime": _fmt_dt(r.created_at),
    }


def _perm_to_dict(p: Permission) -> dict:
    return {"id": p.id, "code": p.code, "name": p.name, "type": p.type}


# ------------------------------------------------------------------ #
# User list  GET /api/user/list
# ------------------------------------------------------------------ #

@router.get("/api/user/list", summary="用户列表")
async def user_list(
    current: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    userName: str | None = Query(None),
    userEmail: str | None = Query(None),
    userPhone: str | None = Query(None),
    userGender: str | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_USER_MANAGE")),
):
    q = select(User)
    if userName:
        q = q.where(or_(User.username.ilike(f"%{userName}%"), User.nickname.ilike(f"%{userName}%")))
    if userEmail:
        q = q.where(User.email.ilike(f"%{userEmail}%"))
    if userPhone:
        q = q.where(User.profile.has(UserProfile.mobile.ilike(f"%{userPhone}%")))
    if userGender:
        gender_val = {"1": "男", "2": "女"}.get(userGender, userGender)
        q = q.where(User.profile.has(UserProfile.gender == gender_val))
    if status_ == "1":
        q = q.where(User.is_active == True)
    elif status_ == "4":
        q = q.where(User.is_active == False)

    total_res = await db.execute(select(func.count()).select_from(q.subquery()))
    total = total_res.scalar_one()

    q = q.order_by(User.id).offset((current - 1) * size).limit(size)
    users = (await db.execute(q)).scalars().all()

    return ok({"records": [_user_to_dict(u) for u in users], "total": total, "current": current, "size": size})


# ------------------------------------------------------------------ #
# User CRUD
# ------------------------------------------------------------------ #

class UserCreateBody(BaseModel):
    userName: str
    password: str = "123456"
    userEmail: str | None = None
    nickName: str | None = None
    userGender: str | None = None
    userPhone: str | None = None
    roleIds: list[str] = []
    isSuper: bool = False


class UserUpdateBody(BaseModel):
    id: int
    userName: str | None = None
    userEmail: str | None = None
    nickName: str | None = None
    userGender: str | None = None
    userPhone: str | None = None
    roleIds: list[str] | None = None
    status: str | None = None
    isSuper: bool | None = None


class ChangePasswordBody(BaseModel):
    id: int
    newPassword: str


@router.post("/api/user/create", summary="创建用户")
async def user_create(
    body: UserCreateBody,
    db: AsyncSession = Depends(get_db),
    operator: User = Depends(require_perm("B_USER_MANAGE")),
):
    exists = await db.execute(select(User).where(User.username == body.userName))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="用户名已存在")
    if (body.isSuper or "R_SUPER" in body.roleIds) and not _is_super(operator):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可分配超级管理员权限")
    roles = []
    if body.roleIds:
        roles_res = await db.execute(select(Role).where(Role.code.in_(body.roleIds)))
        roles = list(roles_res.scalars().all())
    user = User(
        username=body.userName,
        password_hash=hash_password(body.password),
        email=body.userEmail,
        nickname=body.nickName or body.userName,
        is_superuser=body.isSuper,
        roles=roles,
    )
    db.add(user)
    await db.flush()
    if body.userPhone or body.userGender:
        db.add(
            UserProfile(
                user_id=user.id,
                real_name=body.nickName or body.userName,
                mobile=body.userPhone or None,
                gender=body.userGender or None,
            )
        )
    await db.commit()
    await db.refresh(user)
    return ok({"id": user.id, "userName": user.username})


@router.put("/api/user/update", summary="更新用户")
async def user_update(
    body: UserUpdateBody,
    db: AsyncSession = Depends(get_db),
    operator: User = Depends(require_perm("B_USER_MANAGE")),
):
    user = await db.get(User, body.id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    if body.status is not None and body.status != "1" and user.id == operator.id:
        raise HTTPException(status_code=400, detail="不能禁用当前登录账号")
    if body.roleIds is not None and "R_SUPER" in body.roleIds and not _is_super(operator):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可分配超级管理员角色")
    if body.isSuper and not _is_super(operator):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可授予超级管理员标识")
    if body.userName is not None:
        user.username = body.userName
    if body.userEmail is not None:
        user.email = body.userEmail or None
    if body.nickName is not None:
        user.nickname = body.nickName
    if body.status is not None:
        user.is_active = body.status == "1"
    if body.isSuper is not None and _is_super(operator):
        user.is_superuser = body.isSuper
    if body.roleIds is not None:
        roles_res = await db.execute(select(Role).where(Role.code.in_(body.roleIds)))
        user.roles = list(roles_res.scalars().all())
    if body.userPhone is not None or body.userGender is not None or body.nickName is not None:
        profile = (await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))).scalar_one_or_none()
        if not profile:
            profile = UserProfile(user_id=user.id)
            db.add(profile)
        if body.userPhone is not None:
            profile.mobile = body.userPhone or None
        if body.userGender is not None:
            profile.gender = body.userGender or None
        if body.nickName is not None and not profile.real_name:
            profile.real_name = body.nickName
    await db.commit()
    return ok({"ok": True})


class UserDeleteBody(BaseModel):
    ids: list[int]


@router.delete("/api/user/delete", summary="删除用户")
async def user_delete(
    body: UserDeleteBody,
    db: AsyncSession = Depends(get_db),
    operator: User = Depends(require_perm("B_USER_MANAGE")),
):
    for uid in body.ids:
        if uid == operator.id:
            raise HTTPException(status_code=400, detail="不能删除当前登录账号")
        user = await db.get(User, uid)
        if user:
            if user.is_superuser and not _is_super(operator):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅超级管理员可删除超级管理员账号")
            await db.delete(user)
    await db.commit()
    return ok({"ok": True})


@router.post("/api/user/changePassword", summary="重置密码")
async def user_change_password(
    body: ChangePasswordBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_USER_MANAGE")),
):
    if len(body.newPassword or "") < 6:
        raise HTTPException(status_code=400, detail="新密码长度不能少于 6 位")
    user = await db.get(User, body.id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    user.password_hash = hash_password(body.newPassword)
    await db.commit()
    return ok({"ok": True})


# ------------------------------------------------------------------ #
# Role list  GET /api/role/list
# ------------------------------------------------------------------ #

@router.get("/api/role/list", summary="角色列表")
async def role_list(
    current: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    roleName: str | None = Query(None),
    roleCode: str | None = Query(None),
    description: str | None = Query(None),
    enabled: bool | None = Query(None),
    startTime: str | None = Query(None),
    endTime: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    q = select(Role)
    if roleName:
        q = q.where(Role.name.ilike(f"%{roleName}%"))
    if roleCode:
        q = q.where(Role.code.ilike(f"%{roleCode}%"))
    if description:
        q = q.where(Role.description.ilike(f"%{description}%"))
    if enabled is not None:
        q = q.where(Role.is_active == enabled)
    if startTime:
        try:
            q = q.where(Role.created_at >= datetime.strptime(startTime[:10], "%Y-%m-%d"))
        except ValueError:
            pass
    if endTime:
        try:
            dt_end = datetime.strptime(endTime[:10], "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            q = q.where(Role.created_at <= dt_end)
        except ValueError:
            pass

    total_res = await db.execute(select(func.count()).select_from(q.subquery()))
    total = total_res.scalar_one()

    q = q.order_by(Role.id).offset((current - 1) * size).limit(size)
    roles = (await db.execute(q)).scalars().all()

    return ok({"records": [_role_to_dict(r) for r in roles], "total": total, "current": current, "size": size})


@router.get("/api/role/all", summary="所有角色（下拉用）")
async def role_all(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    roles = (await db.execute(select(Role).where(Role.is_active == True).order_by(Role.id))).scalars().all()
    return ok([{"roleCode": r.code, "roleName": r.name} for r in roles])


# ------------------------------------------------------------------ #
# Role CRUD
# ------------------------------------------------------------------ #

class RoleCreateBody(BaseModel):
    roleName: str
    roleCode: str
    description: str | None = None
    enabled: bool = True


class RoleUpdateBody(BaseModel):
    roleId: int
    roleName: str | None = None
    roleCode: str | None = None
    description: str | None = None
    enabled: bool | None = None


@router.post("/api/role/create", summary="创建角色")
async def role_create(
    body: RoleCreateBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_ROLE_MANAGE")),
):
    exists = await db.execute(select(Role).where(Role.code == body.roleCode))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="角色编码已存在")
    role = Role(code=body.roleCode, name=body.roleName, description=body.description, is_active=body.enabled)
    db.add(role)
    await db.commit()
    await db.refresh(role)
    return ok({"roleId": role.id, "roleCode": role.code})


@router.put("/api/role/update", summary="更新角色")
async def role_update(
    body: RoleUpdateBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_ROLE_MANAGE")),
):
    role = await db.get(Role, body.roleId)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    if role.code in {"R_SUPER", "R_ADMIN", "R_NORMAL", "R_VIEWER"} and body.roleCode and body.roleCode != role.code:
        raise HTTPException(status_code=400, detail="内置角色编码不可修改")
    if body.roleName is not None:
        role.name = body.roleName
    if body.roleCode is not None:
        role.code = body.roleCode
    if body.description is not None:
        role.description = body.description
    if body.enabled is not None:
        if role.code == "R_SUPER" and not body.enabled:
            raise HTTPException(status_code=400, detail="超级管理员角色不可禁用")
        role.is_active = body.enabled
    await db.commit()
    return ok({"ok": True})


@router.delete("/api/role/delete/{role_id}", summary="删除角色")
async def role_delete(
    role_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_ROLE_MANAGE")),
):
    role = await db.get(Role, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    if role.code == "R_SUPER":
        raise HTTPException(status_code=400, detail="超级管理员角色不可删除")
    await db.delete(role)
    await db.commit()
    return ok({"ok": True})


# ------------------------------------------------------------------ #
# Role permissions
# ------------------------------------------------------------------ #

class RolePermBody(BaseModel):
    roleId: int
    permCodes: list[str]


@router.get("/api/role/permissions/{role_id}", summary="获取角色已有权限")
async def get_role_permissions(
    role_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    role = await db.get(Role, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    all_perms = (await db.execute(select(Permission).where(Permission.is_active == True))).scalars().all()
    assigned_codes = {p.code for p in role.permissions}
    return ok({
        "roleId": role_id,
        "roleName": role.name,
        "allPermissions": [_perm_to_dict(p) for p in all_perms],
        "assignedCodes": list(assigned_codes),
    })


@router.put("/api/role/permissions", summary="保存角色权限")
async def save_role_permissions(
    body: RolePermBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_ROLE_MANAGE")),
):
    role = await db.get(Role, body.roleId)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    perms_res = await db.execute(select(Permission).where(Permission.code.in_(body.permCodes)))
    role.permissions = list(perms_res.scalars().all())
    await db.commit()
    return ok({"ok": True})


# ------------------------------------------------------------------ #
# Permission list
# ------------------------------------------------------------------ #

@router.get("/api/permission/list", summary="权限列表")
async def permission_list(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    perms = (await db.execute(select(Permission).where(Permission.is_active == True).order_by(Permission.id))).scalars().all()
    return ok([_perm_to_dict(p) for p in perms])


# ------------------------------------------------------------------ #
# Menu config (RBAC 菜单与权限标识持久化)
# ------------------------------------------------------------------ #

_MENUS_CONFIG_KEY = "SYS_MENUS"


class MenuTreeSaveBody(BaseModel):
    menus: list[dict]


@router.get("/api/system/menus", summary="获取系统菜单配置（未自定义时返回 null）")
async def get_system_menus(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == _MENUS_CONFIG_KEY))).scalar_one_or_none()
    if not row or not row.value:
        return ok(None)
    try:
        data = json.loads(row.value)
        return ok(data if isinstance(data, list) else None)
    except ValueError:
        return ok(None)


@router.put("/api/system/menus", summary="保存系统菜单配置")
async def save_system_menus(
    body: MenuTreeSaveBody,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_MENU_MANAGE")),
):
    payload = json.dumps(body.menus, ensure_ascii=False)
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == _MENUS_CONFIG_KEY))).scalar_one_or_none()
    if row:
        row.value = payload
        row.group = "system"
    else:
        db.add(SystemConfig(key=_MENUS_CONFIG_KEY, value=payload, group="system", remark="RBAC 动态菜单与角色权限覆盖"))
    await db.commit()
    return ok({"ok": True, "count": len(body.menus)})


@router.delete("/api/system/menus", summary="恢复系统默认菜单")
async def reset_system_menus(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_perm("B_MENU_MANAGE")),
):
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == _MENUS_CONFIG_KEY))).scalar_one_or_none()
    if row:
        await db.delete(row)
        await db.commit()
    return ok({"ok": True})
