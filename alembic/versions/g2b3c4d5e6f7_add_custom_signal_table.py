"""add custom_signal table

Revision ID: g2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-20 12:55:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "g2b3c4d5e6f7"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    if _offline() or not insp.has_table("custom_signal"):
        op.create_table(
            "custom_signal",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("signal_key", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("direction", sa.Integer(), server_default="1", nullable=False),
            sa.Column("logic", sa.String(length=8), server_default="AND", nullable=False),
            sa.Column("conditions", sa.JSON(), nullable=False),
            sa.Column("sell_conditions", sa.JSON(), nullable=True),
            sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("signal_key", name="uq_custom_signal_key"),
        )


def downgrade() -> None:
    op.drop_table("custom_signal")
