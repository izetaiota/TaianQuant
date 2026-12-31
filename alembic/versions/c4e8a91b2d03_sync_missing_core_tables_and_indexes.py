"""sync missing core tables and add missing indexes

补齐此前依赖 Base.metadata.create_all 自动创建、未纳入 Alembic 的核心表，
并补充 notify_log.event_key、login_log、oper_log 高频查询索引。
全过程幂等，既支持全新空库 `alembic upgrade head`，也支持存量库平滑升级。

Revision ID: c4e8a91b2d03
Revises: ed7dad927942
Create Date: 2026-12-14 22:45:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = 'c4e8a91b2d03'
down_revision: Union[str, None] = 'ed7dad927942'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CORE_HYPERTABLES = {
    'stock_daily': 'trade_date',
    'stock_minute': 'trade_time',
    'stock_indicator': 'trade_date',
}

NEW_INDEXES = [
    ('ix_notify_log_event_key', 'notify_log', ['event_key']),
    ('ix_login_log_user_time', 'login_log', ['user_id', 'login_at']),
    ('ix_oper_log_user_time', 'oper_log', ['user_id', 'created_at']),
]


def _offline() -> bool:
    return context.get_context().as_sql


def _has_index(table: str, index_name: str) -> bool:
    if _offline():
        return False
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return True
    return any(idx['name'] == index_name for idx in insp.get_indexes(table))


def upgrade() -> None:
    if not _offline():
        # 导入全部 ORM 模型并幂等补齐缺失的表
        from app.core.database import Base
        import app.models.market       # noqa: F401
        import app.models.strategy     # noqa: F401
        import app.models.auth         # noqa: F401
        import app.models.news         # noqa: F401
        import app.models.attachment   # noqa: F401
        import app.models.config       # noqa: F401
        import app.models.chat         # noqa: F401
        import app.models.analysis     # noqa: F401
        import app.models.institution  # noqa: F401
        import app.models.short_term   # noqa: F401
        import app.models.event        # noqa: F401
        import app.models.viewpoint    # noqa: F401
        import app.models.monitor      # noqa: F401

        bind = op.get_bind()
        Base.metadata.create_all(bind=bind, checkfirst=True)

        # 确保核心时序表已转为 TimescaleDB 超表
        for table, time_col in CORE_HYPERTABLES.items():
            op.execute(f"SELECT create_hypertable('{table}', '{time_col}', if_not_exists => TRUE)")

    for index_name, table, columns in NEW_INDEXES:
        if not _has_index(table, index_name):
            op.create_index(index_name, table, columns)


def downgrade() -> None:
    for index_name, table, _ in reversed(NEW_INDEXES):
        if _offline() or _has_index(table, index_name):
            op.drop_index(index_name, table_name=table)
