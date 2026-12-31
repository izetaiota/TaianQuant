from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_recycle=1800,          # 每30分钟回收连接，防止长时间空闲后失效
    pool_timeout=30,            # 等待连接超时
    echo=False,
    connect_args={
        "ssl": settings.DB_SSL,
        "server_settings": {"application_name": "taianquant"},
        "command_timeout": 60,
    },
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def task_session():
    """Celery task 专用：每次调用创建独立的 engine + session，并在 finally 中
    dispose，保证所有 asyncpg 连接在当前 asyncio.run() 关闭事件循环之前被正确
    关闭。避免 Windows ProactorEventLoop 关闭后 _proactor=None 导致的
    AttributeError: 'NoneType' object has no attribute 'send'。
    """
    _engine = create_async_engine(
        settings.DATABASE_URL,
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
        pool_recycle=3600,
        pool_use_lifo=True,
        echo=False,
    )
    _sm = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    try:
        async with _sm() as session:
            yield session
    finally:
        await _engine.dispose()


async def init_db() -> None:
    """创建所有表（含 TimescaleDB 超表转换）"""
    from app.models import market      # noqa: F401 — 触发模型注册（含新增 StockDailyBasic/IncomeStatement/BalanceSheet）
    from app.models import strategy   # noqa: F401
    from app.models import auth       # noqa: F401
    from app.models import attachment  # noqa: F401
    from app.models import config      # noqa: F401
    from app.models import chat        # noqa: F401
    from app.models import news        # noqa: F401
    from app.models import analysis   # noqa: F401
    from app.models import institution  # noqa: F401
    from app.models import short_term   # noqa: F401
    from app.models import event        # noqa: F401
    from app.models import viewpoint    # noqa: F401
    from app.models import monitor      # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await _create_hypertables()


async def _create_hypertables() -> None:
    """将时序表转换为 TimescaleDB 超表"""
    hypertable_sqls = [
        "SELECT create_hypertable('stock_daily', 'trade_date', if_not_exists => TRUE);",
        "SELECT create_hypertable('stock_minute', 'trade_time', if_not_exists => TRUE);",
        "SELECT create_hypertable('stock_indicator', 'trade_date', if_not_exists => TRUE);",
        "SELECT create_hypertable('stock_price_limit', 'trade_date', if_not_exists => TRUE);",
        "SELECT create_hypertable('stock_limit_pool', 'trade_date', if_not_exists => TRUE);",
        "SELECT create_hypertable('stock_kpl_limit', 'trade_date', if_not_exists => TRUE);",
    ]
    async with AsyncSessionLocal() as session:
        for sql in hypertable_sqls:
            try:
                await session.execute(__import__("sqlalchemy").text(sql))
                await session.commit()
            except Exception as e:
                await session.rollback()
                print(f"[hypertable] {sql[:60]}... -> {e}")
