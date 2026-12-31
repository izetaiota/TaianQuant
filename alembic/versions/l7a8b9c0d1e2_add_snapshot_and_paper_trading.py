"""add backtest_snapshot and paper trading tables

Revision ID: l7a8b9c0d1e2
Revises: k6f7a8b9c0d1
Create Date: 2026-12-27 19:32:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "l7a8b9c0d1e2"
down_revision: Union[str, None] = "k6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def _has_table(insp, name: str) -> bool:
    return False if insp is None else bool(insp.has_table(name))


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())

    if _offline() or not _has_table(insp, "backtest_snapshot"):
        op.create_table(
            "backtest_snapshot",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("task_id", sa.BigInteger(), nullable=False),
            sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
            sa.Column("mode", sa.String(length=32), server_default="single", nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("task_id"),
        )
        op.create_index("ix_backtest_snapshot_hash", "backtest_snapshot", ["snapshot_hash"])

    if _offline() or not _has_table(insp, "paper_account"):
        op.create_table(
            "paper_account",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("strategy_id", sa.BigInteger(), nullable=True),
            sa.Column("bar_freq", sa.String(length=16), server_default="5m", nullable=False),
            sa.Column("initial_capital", sa.Numeric(precision=18, scale=2), server_default="1000000", nullable=False),
            sa.Column("cash", sa.Numeric(precision=18, scale=2), server_default="1000000", nullable=False),
            sa.Column("total_equity", sa.Numeric(precision=18, scale=2), server_default="1000000", nullable=False),
            sa.Column("nav", sa.Numeric(precision=18, scale=6), server_default="1", nullable=False),
            sa.Column("shadow_benchmark_code", sa.String(length=16), server_default="000001.SH", nullable=False),
            sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
            sa.Column("config", sa.JSON(), nullable=True),
            sa.Column("last_step_time", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name"),
        )

    if _offline() or not _has_table(insp, "paper_position"):
        op.create_table(
            "paper_position",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("account_id", sa.BigInteger(), nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("shares", sa.Integer(), server_default="0", nullable=False),
            sa.Column("available_shares", sa.Integer(), server_default="0", nullable=False),
            sa.Column("avg_cost", sa.Numeric(precision=12, scale=4), server_default="0", nullable=False),
            sa.Column("last_price", sa.Numeric(precision=12, scale=4), server_default="0", nullable=False),
            sa.Column("last_buy_date", sa.Date(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_paper_position_account_code", "paper_position", ["account_id", "ts_code"], unique=True)

    if _offline() or not _has_table(insp, "paper_order"):
        op.create_table(
            "paper_order",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("account_id", sa.BigInteger(), nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("side", sa.String(length=8), nullable=False),
            sa.Column("shares", sa.Integer(), nullable=False),
            sa.Column("fill_price", sa.Numeric(precision=12, scale=4), nullable=False),
            sa.Column("fee_yuan", sa.Numeric(precision=12, scale=4), server_default="0", nullable=False),
            sa.Column("bar_time", sa.DateTime(), nullable=False),
            sa.Column("bar_freq", sa.String(length=16), server_default="5m", nullable=False),
            sa.Column("data_source", sa.String(length=32), server_default="stock_minute_5m", nullable=False),
            sa.Column("status", sa.String(length=16), server_default="filled", nullable=False),
            sa.Column("note", sa.String(length=256), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_paper_order_account_time", "paper_order", ["account_id", "bar_time"])

    if _offline() or not _has_table(insp, "paper_nav_log"):
        op.create_table(
            "paper_nav_log",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("account_id", sa.BigInteger(), nullable=False),
            sa.Column("snap_time", sa.DateTime(), nullable=False),
            sa.Column("bar_freq", sa.String(length=16), server_default="5m", nullable=False),
            sa.Column("data_source", sa.String(length=32), server_default="stock_minute_5m", nullable=False),
            sa.Column("paper_equity", sa.Numeric(precision=18, scale=2), nullable=False),
            sa.Column("paper_nav", sa.Numeric(precision=18, scale=6), nullable=False),
            sa.Column("shadow_nav", sa.Numeric(precision=18, scale=6), nullable=True),
            sa.Column("nav_diff_pct", sa.Numeric(precision=10, scale=4), nullable=True),
            sa.Column("tracking_error_pct", sa.Numeric(precision=10, scale=4), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_paper_nav_log_account_time", "paper_nav_log", ["account_id", "snap_time"])


def downgrade() -> None:
    op.drop_index("ix_paper_nav_log_account_time", table_name="paper_nav_log")
    op.drop_table("paper_nav_log")
    op.drop_index("ix_paper_order_account_time", table_name="paper_order")
    op.drop_table("paper_order")
    op.drop_index("ix_paper_position_account_code", table_name="paper_position")
    op.drop_table("paper_position")
    op.drop_table("paper_account")
    op.drop_index("ix_backtest_snapshot_hash", table_name="backtest_snapshot")
    op.drop_table("backtest_snapshot")
