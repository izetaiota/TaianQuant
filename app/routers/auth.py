"""JWT + OAuth2 认证路由 (art-design-pro 兼容格式)"""
from fastapi import APIRouter, Depends, File, HTTPException, Request, status, UploadFile
from fastapi import Query
from pydantic import BaseModel
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.core.utils import fmt_dt
from app.schemas.auth import (
    LoginRequest,
    TokenResponse,
    UserInfoResponse,
    CreateUserRequest,
    UpdateUserRequest,
    UpdateProfileRequest,
    UserProfileResponse,
    CockpitLayoutPayload,
)
from app.services.auth_service import (
    authenticate,
    issue_tokens,
    get_user_from_token,
    get_user_from_refresh_token,
    build_user_info,
    create_user,
    get_all_roles,
    get_user_by_id,
    get_user_by_username,
)
from app.models.auth import User, Role, LoginLog, UserProfile, OperLog, UserPreference
from sqlalchemy import select, desc, func

router = APIRouter(tags=["认证"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


# ------------------------------------------------------------------ #
# Dependency
# ------------------------------------------------------------------ #

def _extract_token(request: Request, oauth_token: str | None) -> str | None:
    """兼容 'Bearer <token>' 和直接 '<token>' 两种格式"""
    raw = request.headers.get("Authorization", "")
    if raw.lower().startswith("bearer "):
        return raw[7:]
    if raw:
        return raw
    return oauth_token


async def current_user(
    request: Request,
    oauth_token: str | None = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = _extract_token(request, oauth_token)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未提供认证令牌")
    user = await get_user_from_token(db, token)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="令牌无效或已过期")
    request.state.current_user = user
    request.state.current_user_id = int(user.id)
    request.state.current_username = str(user.username)
    return user


def _is_super(user: User) -> bool:
    if getattr(user, "is_superuser", False):
        return True
    roles = getattr(user, "roles", None) or []
    return any(getattr(r, "code", None) == "R_SUPER" and getattr(r, "is_active", True) for r in roles)


async def superuser_required(user: User = Depends(current_user)) -> User:
    if not _is_super(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要超级管理员权限")
    return user


def get_user_permissions(user: User) -> set[str]:
    """聚合用户所有启用角色的启用权限编码（R_SUPER / is_superuser 返回 {'*'}）。"""
    if _is_super(user):
        return {"*"}
    perms: set[str] = set()
    for role in getattr(user, "roles", None) or []:
        if not getattr(role, "is_active", True):
            continue
        for perm in getattr(role, "permissions", None) or []:
            if getattr(perm, "is_active", True) and getattr(perm, "code", None):
                perms.add(perm.code)
    return perms


def require_perm(*perm_codes: str):
    """RBAC 细粒度权限校验依赖：任一权限码命中即放行，R_SUPER 自动全放行。"""
    async def _checker(user: User = Depends(current_user)) -> User:
        if _is_super(user):
            return user
        user_perms = get_user_permissions(user)
        if any(code in user_perms for code in perm_codes):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"缺少操作权限：{', '.join(perm_codes)}",
        )
    return _checker


def require_role(*role_codes: str):
    """RBAC 角色校验依赖：拥有指定角色之一即可放行，R_SUPER 自动全放行。"""
    async def _checker(user: User = Depends(current_user)) -> User:
        if _is_super(user):
            return user
        user_roles = {
            getattr(r, "code", "")
            for r in (getattr(user, "roles", None) or [])
            if getattr(r, "is_active", True)
        }
        if user_roles & set(role_codes):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"需要角色权限：{', '.join(role_codes)}",
        )
    return _checker


# ------------------------------------------------------------------ #
# Auth endpoints  (art-design-pro 调用的固定路径)
# ------------------------------------------------------------------ #

@router.post("/api/auth/login", summary="登录")
async def login(request: Request, body: LoginRequest, db: AsyncSession = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    try:
        from app.services.cache_service import CacheService, get_redis
        allowed = await CacheService(await get_redis()).check_rate_limit(
            f"login:{client_ip}:{body.userName}", limit=15, window_seconds=60
        )
        if not allowed:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="登录尝试过于频繁，请 1 分钟后再试")
    except HTTPException:
        raise
    except Exception:
        pass

    ua = request.headers.get("user-agent", "")
    _os = "Win" if "windows" in ua.lower() else ("Mac" if "mac" in ua.lower() else ("Linux" if "linux" in ua.lower() else "Other"))
    _browser = "Chrome" if "chrome" in ua.lower() else ("Firefox" if "firefox" in ua.lower() else ("Safari" if "safari" in ua.lower() else "Other"))
    _location = "内网" if client_ip.startswith(("192.168.", "10.", "172.", "127.", "::1")) else "外网"

    user = await authenticate(db, body.userName, body.password)
    if not user:
        try:
            candidate = await get_user_by_username(db, body.userName)
            if candidate:
                db.add(LoginLog(
                    user_id=candidate.id, username=candidate.username,
                    ip=client_ip, location=_location, os=_os, browser=_browser, status="failed",
                ))
                await db.commit()
        except Exception:
            await db.rollback()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    result = ok(issue_tokens(user))

    # 记录登录日志，失败时不影响登录主流程
    try:
        db.add(LoginLog(
            user_id=user.id, username=user.username,
            ip=client_ip, location=_location, os=_os, browser=_browser, status="success",
        ))
        await db.commit()
    except Exception:
        await db.rollback()
    return result


@router.get("/api/auth/refresh", summary="刷新 Token")
async def refresh_token(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    user = await get_user_from_refresh_token(db, token or "")
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="刷新令牌无效")
    return ok(issue_tokens(user))


@router.get("/api/user/info", summary="获取当前用户信息")
async def get_user_info(user: User = Depends(current_user)):
    return ok(build_user_info(user).model_dump())


@router.get("/api/user/profile", summary="获取当前用户资料")
async def get_user_profile(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()
    data = UserProfileResponse(
        real_name=profile.real_name if profile else user.nickname or user.username,
        gender=profile.gender if profile else "1",
        mobile=profile.mobile if profile else None,
        address=profile.address if profile else "广东省深圳市南山区深港科技创新合作区",
        bio=profile.bio if profile else "不忘初心",
        tags=[tag for tag in (profile.tags.split(",") if profile and profile.tags else ["耐心", "专注", "执行", "洞察"]) if tag],
    )
    return ok(data.model_dump())


@router.put("/api/user/profile", summary="更新当前用户资料")
async def update_user_profile(
    body: UpdateProfileRequest,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.add(profile)

    if body.real_name is not None:
        profile.real_name = body.real_name.strip() or None
        user.nickname = profile.real_name or user.nickname
    if body.gender is not None:
        profile.gender = body.gender
    if body.mobile is not None:
        profile.mobile = body.mobile.strip() or None
    if body.address is not None:
        profile.address = body.address.strip() or None
    if body.bio is not None:
        profile.bio = body.bio.strip() or None
    if body.tags is not None:
        profile.tags = ",".join([tag.strip() for tag in body.tags if tag and tag.strip()]) or None

    await db.flush()
    return ok({"ok": True})


@router.get("/api/user/cockpit-layout", summary="获取当前用户驾驶舱版面配置")
async def get_cockpit_layout(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    pref = (
        await db.execute(select(UserPreference).where(UserPreference.user_id == user.id))
    ).scalar_one_or_none()
    return ok(pref.cockpit_layout if pref else None)


@router.put("/api/user/cockpit-layout", summary="保存当前用户驾驶舱版面配置")
async def save_cockpit_layout(
    body: CockpitLayoutPayload,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    pref = (
        await db.execute(select(UserPreference).where(UserPreference.user_id == user.id))
    ).scalar_one_or_none()
    if not pref:
        pref = UserPreference(user_id=user.id)
        db.add(pref)
    pref.cockpit_layout = body.model_dump(exclude_none=True)
    await db.flush()
    return ok({"ok": True})


@router.get("/api/user/login-logs", summary="当前用户登录日志")
async def get_login_logs(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
):
    from sqlalchemy import func
    total_r = await db.execute(
        select(func.count()).select_from(LoginLog).where(LoginLog.user_id == user.id)
    )
    total = total_r.scalar_one()
    rows = (await db.execute(
        select(LoginLog)
        .where(LoginLog.user_id == user.id)
        .order_by(desc(LoginLog.login_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()
    items = [
        {
            "id": r.id,
            "ip": r.ip,
            "location": r.location,
            "os": r.os,
            "browser": r.browser,
            "status": r.status,
            "login_at": fmt_dt(r.login_at),
        }
        for r in rows
    ]
    return ok({"total": total, "items": items})


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/api/user/avatar", summary="上传/更新当前用户头像")
async def upload_avatar(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    from pathlib import Path
    from app.services.storage.factory import get_storage_async

    allowed_mimes = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    mime = (file.content_type or "").lower()
    ext = Path(file.filename or "avatar.jpg").suffix.lower()
    if mime not in allowed_mimes or ext not in allowed_exts:
        raise HTTPException(status_code=400, detail="只允许上传 JPG/PNG/WEBP/GIF 图片")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片大小不能超过 5MB")
    storage = await get_storage_async(db)
    result = await storage.upload(
        data=content,
        filename=f"avatar{ext}",
        content_type=mime,
    )
    user.avatar = result.access_url
    await db.commit()
    return ok({"avatar": result.access_url})


@router.post("/api/user/change-password", summary="修改当前用户密码")
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.core.security import verify_password, hash_password
    if len(body.new_password or "") < 6:
        raise HTTPException(status_code=400, detail="新密码长度不能少于 6 位")
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="当前密码错误")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    return ok({"ok": True})


@router.get("/api/user/oper-logs", summary="当前用户操作日志")
async def get_oper_logs(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
):
    total_r = await db.execute(
        select(func.count()).select_from(OperLog).where(OperLog.user_id == user.id)
    )
    total = total_r.scalar_one()
    rows = (await db.execute(
        select(OperLog)
        .where(OperLog.user_id == user.id)
        .order_by(desc(OperLog.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()
    items = [
        {
            "id": r.id,
            "ip": r.ip,
            "location": r.location,
            "method": r.method,
            "path": r.path,
            "service_name": r.service_name,
            "created_at": fmt_dt(r.created_at),
        }
        for r in rows
    ]
    return ok({"total": total, "items": items})


# ------------------------------------------------------------------ #
# User management  (/api/v1/auth/users)
# ------------------------------------------------------------------ #

@router.get("/api/v1/auth/users", summary="用户列表")
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    result = await db.execute(select(User).order_by(User.id))
    users = result.scalars().all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "email": u.email,
            "nickname": u.nickname,
            "is_active": u.is_active,
            "is_superuser": u.is_superuser,
            "roles": [r.code for r in u.roles],
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.post("/api/v1/auth/users", summary="创建用户")
async def create_new_user(
    body: CreateUserRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    user = await create_user(
        db,
        username=body.username,
        password=body.password,
        email=body.email,
        nickname=body.nickname,
        is_superuser=body.is_superuser,
        role_codes=body.role_codes,
    )
    return {"id": user.id, "username": user.username}


@router.patch("/api/v1/auth/users/{user_id}", summary="更新用户")
async def update_user(
    user_id: int,
    body: UpdateUserRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(superuser_required),
):
    user = await get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    if body.email is not None:
        user.email = body.email
    if body.nickname is not None:
        user.nickname = body.nickname
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.role_codes is not None:
        roles_result = await db.execute(select(Role).where(Role.code.in_(body.role_codes)))
        user.roles = list(roles_result.scalars().all())
    await db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ #
# Role management
# ------------------------------------------------------------------ #

@router.get("/api/v1/auth/roles", summary="角色列表")
async def list_roles(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    roles = await get_all_roles(db)
    return [
        {
            "id": r.id,
            "code": r.code,
            "name": r.name,
            "permissions": [{"code": p.code, "name": p.name} for p in r.permissions],
        }
        for r in roles
    ]
