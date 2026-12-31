import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.core.database import Base

# 必须导入**全部**模型模块，否则 Base.metadata 不完整，
# `alembic revision --autogenerate` 会把未注册的表判定为「已删除」并生成
# op.drop_table(...)，一次误执行即可清空整库。保持与 database.init_db() 同步。
from app.models import analysis    # noqa: F401
from app.models import attachment  # noqa: F401
from app.models import auth        # noqa: F401
from app.models import chat        # noqa: F401
from app.models import event       # noqa: F401
from app.models import config as _config_models  # noqa: F401
from app.models import institution  # noqa: F401
from app.models import market      # noqa: F401
from app.models import news        # noqa: F401
from app.models import short_term  # noqa: F401
from app.models import viewpoint  # noqa: F401
from app.models import monitor  # noqa: F401
from app.models import strategy    # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
