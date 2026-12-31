from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text as sa_text
import asyncio
import logging
import os
import uuid

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine, get_db, init_db
from app.core.logging_config import configure_logging, request_id_var

configure_logging()
logger = logging.getLogger(__name__)
from app.routers import auth, backtest, custom_signals, data, indicator, market, monitor, news, system, task, attachment, config_api, analysis, institution, datasource, short_term, monitor_engine
from app.services.auth_service import ensure_default_roles_and_user


# ------------------------------------------------------------------ #
# 操作日志：路径 → 业务名称映射
# ------------------------------------------------------------------ #

_SERVICE_MAP: dict[tuple[str, str], str] = {
    ("PUT",    "/api/user/profile"):         "用户修改资料",
    ("POST",   "/api/user/create"):          "创建用户",
    ("PUT",    "/api/user/update"):          "修改用户",
    ("DELETE", "/api/user/delete"):          "删除用户",
    ("POST",   "/api/user/changePassword"):  "修改密码",
    ("POST",   "/api/role/create"):          "创建角色",
    ("PUT",    "/api/role/update"):          "修改角色",
    ("DELETE", "/api/role/delete"):          "删除角色",
    ("PUT",    "/api/role/permissions"):     "设置角色权限",
    ("POST",   "/api/auth/logout"):          "用户退出",
    ("PUT",    "/api/user/info"):            "修改用户信息",
}

_SKIP_PATHS = {"/api/auth/login", "/api/auth/refresh", "/health", "/docs", "/redoc"}


def _service_name(method: str, path: str) -> str:
    key = (method.upper(), path.split("?")[0].rstrip("/"))
    if key in _SERVICE_MAP:
        return _SERVICE_MAP[key]
    # 通用降级：根据方法和路径末尾段生成名称
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    verb = {"POST": "新增", "PUT": "修改", "PATCH": "修改", "DELETE": "删除"}.get(method.upper(), "操作")
    return f"{verb} {segment}"


async def _save_oper_log(
    user_id: int, username: str,
    ip: str, location: str,
    method: str, path: str, service_name: str,
) -> None:
    from app.models.auth import OperLog
    try:
        async with AsyncSessionLocal() as db:
            db.add(OperLog(
                user_id=user_id, username=username,
                ip=ip, location=location,
                method=method, path=path,
                service_name=service_name,
            ))
            await db.commit()
    except Exception as exc:
        logger.warning("写入操作日志失败 (%s %s): %s", method, path, exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.JWT_SECRET_KEY == "taianquant-change-this-secret-key-in-production":
        logger.warning(
            "安全提示：当前正在使用默认 JWT_SECRET_KEY，公网或生产部署前请务必在 .env 中设置高强度随机密钥与独立 FIELD_ENCRYPTION_KEY"
        )
    if settings.AUTO_INIT_DB:
        await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_default_roles_and_user(db)
        try:
            from app.services.datasource import get_registry
            await get_registry().load_overrides(db, force=True)
        except Exception as exc:
            logger.warning("加载数据源配置覆盖失败: %s", exc)
    yield
    # 优雅停机：释放数据库、Redis 与驾驶舱共享 HTTP 连接池
    try:
        from app.services.cache_service import close_redis_pool
        from app.services.cockpit_feeds import close_shared_client
        await close_shared_client()
        await close_redis_pool()
    except Exception as exc:
        logger.warning("关闭外部连接池时出现异常: %s", exc)
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url=f"{settings.API_PREFIX}/openapi.json",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    req_id = request_id_var.get()
    logger.exception("未捕获异常 [%s %s] request_id=%s", request.method, request.url.path, req_id)
    return JSONResponse(
        status_code=500,
        content={"code": 500, "msg": "服务器内部错误", "data": None, "request_id": req_id},
        headers={"X-Request-ID": req_id},
    )

class _SseSafeGZipMiddleware(GZipMiddleware):
    """对大 JSON 启用 GZip 压缩，但跳过 SSE 流式路径避免缓冲延迟。"""

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").endswith("/stream"):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


app.add_middleware(_SseSafeGZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.middleware("http")
async def request_id_and_security_headers_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    token = request_id_var.set(req_id)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = req_id
    if request.url.path.startswith("/static/uploads/"):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@app.middleware("http")
async def oper_log_middleware(request: Request, call_next):
    response = await call_next(request)
    method = request.method.upper()
    path = request.url.path
    if (
        method in ("POST", "PUT", "PATCH", "DELETE")
        and response.status_code < 400
        and not any(path.startswith(s) for s in _SKIP_PATHS)
    ):
        uid = getattr(request.state, "current_user_id", None)
        uname = getattr(request.state, "current_username", None)
        if uid is None or uname is None:
            user = getattr(request.state, "current_user", None)
            if user is None:
                raw_auth = request.headers.get("Authorization", "")
                token = raw_auth[7:] if raw_auth.lower().startswith("bearer ") else raw_auth
                if token:
                    try:
                        from app.services.auth_service import get_user_from_token
                        async with AsyncSessionLocal() as db:
                            user = await get_user_from_token(db, token)
                            if user:
                                uid = int(user.id)
                                uname = str(user.username)
                    except Exception as exc:
                        logger.debug("操作日志解析用户失败: %s", exc)
            else:
                try:
                    uid = int(user.id)
                    uname = str(user.username)
                except Exception:
                    uid, uname = None, None
        if uid is not None and uname:
            client_ip = request.client.host if request.client else "unknown"
            location = "内网IP" if client_ip.startswith(("192.168.", "10.", "172.", "127.", "::1")) else "外网IP"
            asyncio.create_task(_save_oper_log(
                user_id=uid,
                username=uname,
                ip=client_ip,
                location=location,
                method=method,
                path=path,
                service_name=_service_name(method, path),
            ))
    return response


app.include_router(auth.router)
app.include_router(system.router)
app.include_router(attachment.router)
app.include_router(config_api.router)
app.include_router(market.router, prefix=settings.API_PREFIX)
app.include_router(task.router, prefix=settings.API_PREFIX)
app.include_router(indicator.router, prefix=settings.API_PREFIX)
app.include_router(backtest.router, prefix=settings.API_PREFIX)
app.include_router(monitor.router, prefix=settings.API_PREFIX)
app.include_router(data.router, prefix=settings.API_PREFIX)
app.include_router(news.router, prefix=settings.API_PREFIX)
app.include_router(analysis.router, prefix=settings.API_PREFIX)
app.include_router(institution.router, prefix=settings.API_PREFIX)
app.include_router(datasource.router, prefix=settings.API_PREFIX)
app.include_router(short_term.router, prefix=settings.API_PREFIX)
app.include_router(monitor_engine.router, prefix=settings.API_PREFIX)
app.include_router(custom_signals.router, prefix=settings.API_PREFIX)

_static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(_static_dir):
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")


@app.get("/", include_in_schema=False)
async def dashboard():
    _index = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(_index):
        return FileResponse(_index)
    return {"status": "ok", "version": settings.VERSION}


@app.get("/health", tags=["健康检查"])
async def health():
    return {"status": "ok", "version": settings.VERSION}


@app.get("/ready", tags=["健康检查"])
async def readiness():
    """就绪探针：实际检测 PostgreSQL 与 Redis 连通性。"""
    checks: dict[str, str] = {}
    ok_all = True

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(sa_text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        ok_all = False
        checks["postgres"] = f"error: {type(exc).__name__}"

    try:
        from app.services.cache_service import get_redis
        r = await get_redis()
        await r.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        ok_all = False
        checks["redis"] = f"error: {type(exc).__name__}"

    return JSONResponse(
        status_code=200 if ok_all else 503,
        content={
            "status": "ready" if ok_all else "degraded",
            "version": settings.VERSION,
            "checks": checks,
        },
    )

