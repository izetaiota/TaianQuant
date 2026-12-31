"""add user_preference table for cockpit layout

Revision ID: d8f2c3a4b5e6
Revises: c4e8a91b2d03
Create Date: 2026-12-19 15:55:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'd8f2c3a4b5e6'
down_revision: Union[str, None] = 'c4e8a91b2d03'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    if not _offline():
        insp = sa.inspect(op.get_bind())
        if insp.has_table('user_preference'):
            return
    op.create_table(
        'user_preference',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('cockpit_layout', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='驾驶舱自定义版面与偏好 JSON'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['sys_user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id'),
    )


def downgrade() -> None:
    if _offline() or sa.inspect(op.get_bind()).has_table('user_preference'):
        op.drop_table('user_preference')
