"""add_error_detail_retry_count_to_sync_log

Revision ID: 1b264a92ab93
Revises: f0b223068a61
Create Date: 2026-03-29 18:18:27.778990

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = '1b264a92ab93'
down_revision: Union[str, None] = 'f0b223068a61'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    if not _offline():
        insp = sa.inspect(op.get_bind())
        if not insp.has_table('sync_log'):
            # 空库从头迁移时，sync_log 由后续基线迁移 c4e8a91b2d03 完整创建（含此两列）
            return
        existing_cols = {c['name'] for c in insp.get_columns('sync_log')}
        if 'error_detail' not in existing_cols:
            op.add_column('sync_log', sa.Column('error_detail', sa.Text(), nullable=True, comment='完整 traceback'))
        if 'retry_count' not in existing_cols:
            op.add_column('sync_log', sa.Column('retry_count', sa.Integer(), nullable=False, server_default='0', comment='第几次重试'))
        return

    op.add_column('sync_log', sa.Column('error_detail', sa.Text(), nullable=True, comment='完整 traceback'))
    op.add_column('sync_log', sa.Column('retry_count', sa.Integer(), nullable=False, server_default='0', comment='第几次重试'))


def downgrade() -> None:
    if not _offline():
        insp = sa.inspect(op.get_bind())
        if not insp.has_table('sync_log'):
            return
        existing_cols = {c['name'] for c in insp.get_columns('sync_log')}
        if 'retry_count' in existing_cols:
            op.drop_column('sync_log', 'retry_count')
        if 'error_detail' in existing_cols:
            op.drop_column('sync_log', 'error_detail')
        return

    op.drop_column('sync_log', 'retry_count')
    op.drop_column('sync_log', 'error_detail')
