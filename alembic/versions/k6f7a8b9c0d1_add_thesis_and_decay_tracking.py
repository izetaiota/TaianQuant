"""add strategy decay state machine and trade plan horizon_reviews columns

Revision ID: k6f7a8b9c0d1
Revises: j5e6f7a8b9c0
Create Date: 2026-12-27 19:20:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "k6f7a8b9c0d1"
down_revision: Union[str, None] = "j5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def _existing_cols(insp, table: str) -> set[str]:
    if insp is None or not insp.has_table(table):
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())

    ts_cols = _existing_cols(insp, "trading_strategy")
    if _offline() or "health_state" not in ts_cols:
        op.add_column("trading_strategy", sa.Column("health_state", sa.String(length=16), server_default="active", nullable=False))
    if _offline() or "decay_streak" not in ts_cols:
        op.add_column("trading_strategy", sa.Column("decay_streak", sa.Integer(), server_default="0", nullable=False))
    if _offline() or "recovery_streak" not in ts_cols:
        op.add_column("trading_strategy", sa.Column("recovery_streak", sa.Integer(), server_default="0", nullable=False))
    if _offline() or "decay_metrics" not in ts_cols:
        op.add_column("trading_strategy", sa.Column("decay_metrics", sa.JSON(), nullable=True))

    tp_cols = _existing_cols(insp, "stock_trade_plan")
    if _offline() or "benchmark_code" not in tp_cols:
        op.add_column("stock_trade_plan", sa.Column("benchmark_code", sa.String(length=16), server_default="000001.SH", nullable=False))
    if _offline() or "benchmark_entry_close" not in tp_cols:
        op.add_column("stock_trade_plan", sa.Column("benchmark_entry_close", sa.Numeric(precision=12, scale=4), nullable=True))
    if _offline() or "horizon_reviews" not in tp_cols:
        op.add_column("stock_trade_plan", sa.Column("horizon_reviews", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("stock_trade_plan", "horizon_reviews")
    op.drop_column("stock_trade_plan", "benchmark_entry_close")
    op.drop_column("stock_trade_plan", "benchmark_code")
    op.drop_column("trading_strategy", "decay_metrics")
    op.drop_column("trading_strategy", "recovery_streak")
    op.drop_column("trading_strategy", "decay_streak")
    op.drop_column("trading_strategy", "health_state")
