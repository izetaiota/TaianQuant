"""add stock_adj_factor table

Revision ID: h3c4d5e6f7a8
Revises: g2b3c4d5e6f7
Create Date: 2026-12-25 11:50:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "h3c4d5e6f7a8"
down_revision: Union[str, None] = "g2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    if _offline() or not insp.has_table("stock_adj_factor"):
        op.create_table(
            "stock_adj_factor",
            sa.Column("ts_code", sa.String(length=16), nullable=False, comment="TS代码"),
            sa.Column("trade_date", sa.Date(), nullable=False, comment="交易日期"),
            sa.Column("adj_factor", sa.Numeric(precision=16, scale=6), nullable=True, comment="复权因子"),
            sa.PrimaryKeyConstraint("ts_code", "trade_date", name="pk_stock_adj_factor"),
        )


def downgrade() -> None:
    op.drop_table("stock_adj_factor")
