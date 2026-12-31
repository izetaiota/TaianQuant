"""认证 & RBAC 服务"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token, decode_token
from app.models.auth import User, Role, Permission
from app.schemas.auth import UserInfoResponse


# ------------------------------------------------------------------ #
# User helpers
# ------------------------------------------------------------------ #

async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    username: str,
    password: str,
    email: str | None = None,
    nickname: str | None = None,
    is_superuser: bool = False,
    role_codes: list[str] | None = None,
) -> User:
    user = User(
        username=username,
        password_hash=hash_password(password),
        email=email,
        nickname=nickname or username,
        is_superuser=is_superuser,
    )
    if role_codes:
        roles_result = await db.execute(select(Role).where(Role.code.in_(role_codes)))
        user.roles = list(roles_result.scalars().all())
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate(db: AsyncSession, username: str, password: str) -> User | None:
    user = await get_user_by_username(db, username)
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


# ------------------------------------------------------------------ #
# Token helpers
# ------------------------------------------------------------------ #

def issue_tokens(user: User) -> dict[str, str]:
    access = create_access_token(subject=user.id)
    refresh = create_refresh_token(subject=user.id)
    return {"token": access, "refreshToken": refresh}


async def get_user_from_token(db: AsyncSession, token: str) -> User | None:
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            return None
        user_id = int(payload["sub"])
    except Exception:
        return None
    return await get_user_by_id(db, user_id)


async def get_user_from_refresh_token(db: AsyncSession, token: str) -> User | None:
    try:
        payload = decode_token(token)
        if payload.get("type") != "refresh":
            return None
        user_id = int(payload["sub"])
    except Exception:
        return None
    return await get_user_by_id(db, user_id)


# ------------------------------------------------------------------ #
# UserInfo builder (art-design-pro format)
# ------------------------------------------------------------------ #

def build_user_info(user: User) -> UserInfoResponse:
    active_roles = [r for r in (user.roles or []) if getattr(r, "is_active", True)]
    roles = [r.code for r in active_roles]
    is_super = bool(user.is_superuser or "R_SUPER" in roles)
    if is_super and "R_SUPER" not in roles:
        roles.insert(0, "R_SUPER")
    buttons: list[str] = []
    if is_super:
        buttons.extend(["*", "add", "edit", "delete"])
    for role in active_roles:
        for perm in role.permissions:
            if getattr(perm, "is_active", True) and perm.code not in buttons:
                buttons.append(perm.code)
    return UserInfoResponse(
        userId=user.id,
        userName=user.username,
        email=user.email,
        avatar=user.avatar,
        nickname=user.nickname,
        roles=roles,
        buttons=buttons,
    )


# ------------------------------------------------------------------ #
# Role helpers
# ------------------------------------------------------------------ #

async def get_all_roles(db: AsyncSession) -> list[Role]:
    result = await db.execute(select(Role).where(Role.is_active == True))
    return list(result.scalars().all())


async def get_role_by_code(db: AsyncSession, code: str) -> Role | None:
    result = await db.execute(select(Role).where(Role.code == code))
    return result.scalar_one_or_none()


async def ensure_default_roles_and_user(db: AsyncSession) -> None:
    """
    启动时确保默认角色、权限及超级管理员账号存在。
    幂等操作，重复调用安全，并自动回填默认角色描述与新增权限点。
    """
    # 默认权限点
    default_perms = [
        ("B_STOCK_READ",    "查看行情与投研数据",  "button"),
        ("B_STOCK_SYNC",    "触发行情与数据同步",  "button"),
        ("B_BACKTEST_RUN",  "策略编辑与运行回测",  "button"),
        ("B_MONITOR_VIEW",  "查看监控与持仓巡检",  "button"),
        ("B_CONFIG_EDIT",   "修改系统与风控配置",  "button"),
        ("B_USER_MANAGE",   "用户管理",            "button"),
        ("B_ROLE_MANAGE",   "角色与权限管理",      "button"),
        ("B_MENU_MANAGE",   "菜单与权限标识管理",  "button"),
    ]
    perm_objects: dict[str, Permission] = {}
    for code, name, ptype in default_perms:
        result = await db.execute(select(Permission).where(Permission.code == code))
        perm = result.scalar_one_or_none()
        if not perm:
            perm = Permission(code=code, name=name, type=ptype)
            db.add(perm)
        perm_objects[code] = perm
    await db.flush()

    # 默认角色（编码、名称、说明、默认权限集合）
    default_roles = [
        (
            "R_SUPER",
            "超级管理员",
            "拥有系统全部功能、配置中心、定时任务及用户/角色/菜单权限",
            list(perm_objects.values()),
        ),
        (
            "R_ADMIN",
            "管理员",
            "可管理日常用户、查看监控并触发数据同步与量化分析，不含高危系统配置",
            [perm_objects[k] for k in ("B_STOCK_READ", "B_STOCK_SYNC", "B_BACKTEST_RUN", "B_MONITOR_VIEW", "B_USER_MANAGE")],
        ),
        (
            "R_NORMAL",
            "普通用户",
            "可使用工作台、选股、回测、AI 分析与盯盘等核心投研功能",
            [perm_objects[k] for k in ("B_STOCK_READ", "B_BACKTEST_RUN", "B_MONITOR_VIEW")],
        ),
        (
            "R_VIEWER",
            "只读用户",
            "仅限只读查看行情、看板与分析报告，禁止触发同步与修改策略",
            [perm_objects[k] for k in ("B_STOCK_READ", "B_MONITOR_VIEW")],
        ),
    ]
    role_objects: dict[str, Role] = {}
    for code, name, desc, perms in default_roles:
        result = await db.execute(select(Role).where(Role.code == code))
        role = result.scalar_one_or_none()
        if not role:
            role = Role(code=code, name=name, description=desc, permissions=perms)
            db.add(role)
        else:
            if not role.description:
                role.description = desc
            existing_codes = {p.code for p in (role.permissions or [])}
            for p in perms:
                if code == "R_SUPER" and p.code not in existing_codes:
                    role.permissions.append(p)
        role_objects[code] = role
    await db.flush()

    # 默认超级管理员（仅在系统尚无任何超级管理员时创建；用户名/密码从环境变量读取）
    import logging
    import secrets
    from app.core.config import settings

    admin_username = (settings.INIT_ADMIN_USERNAME or "admin").strip() or "admin"
    existing = await db.execute(
        select(User.id).where((User.username == admin_username) | (User.is_superuser == True)).limit(1)
    )
    if not existing.scalar_one_or_none():
        init_pwd = settings.INIT_ADMIN_PASSWORD or secrets.token_urlsafe(12)
        if not settings.INIT_ADMIN_PASSWORD:
            logging.getLogger(__name__).warning(
                "首次初始化超级管理员 %s，已生成临时随机密码: %s （请登录后立即修改，或在 .env 设置 INIT_ADMIN_PASSWORD）",
                admin_username,
                init_pwd,
            )
        admin = User(
            username=admin_username,
            password_hash=hash_password(init_pwd),
            email=f"{admin_username}@taianquant.local",
            nickname="泰安管理员",
            is_superuser=True,
            roles=[role_objects["R_SUPER"]],
        )
        db.add(admin)

    await db.commit()
