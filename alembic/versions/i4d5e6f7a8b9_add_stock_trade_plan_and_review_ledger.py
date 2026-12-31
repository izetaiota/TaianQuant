"""add stock_trade_plan and trade_review_ledger tables

Revision ID: i4d5e6f7a8b9
Revises: h3c4d5e6f7a8
Create Date: 2026-12-25 14:20:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "i4d5e6f7a8b9"
down_revision: Union[str, None] = "h3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    if _offline() or not insp.has_table("stock_trade_plan"):
        op.create_table(
            "stock_trade_plan",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("name", sa.String(length=64), nullable=True),
            sa.Column("plan_date", sa.Date(), nullable=False),
            sa.Column("adjust_mode", sa.String(length=16), server_default="qfq", nullable=False),
            sa.Column("market_and_sector", sa.Text(), nullable=True),
            sa.Column("entry_rationale", sa.Text(), nullable=True),
            sa.Column("entry_trigger", sa.Text(), nullable=True),
            sa.Column("entry_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("max_entry_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("invalidation_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("first_resistance", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("early_exit_rule", sa.Text(), nullable=True),
            sa.Column("trailing_stop_rule", sa.Text(), nullable=True),
            sa.Column("skip_conditions", sa.Text(), nullable=True),
            sa.Column("counter_hypothesis", sa.Text(), nullable=True),
            sa.Column("event_check_note", sa.Text(), nullable=True),
            sa.Column("space_risk_ratio", sa.Numeric(precision=10, scale=4), nullable=True),
            sa.Column("suggested_shares_100", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_stock_trade_plan_code_date", "stock_trade_plan", ["ts_code", "plan_date"])

    if _offline() or not insp.has_table("trade_review_ledger"):
        op.create_table(
            "trade_review_ledger",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("plan_id", sa.BigInteger(), nullable=True),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("review_date", sa.Date(), nullable=False),
            sa.Column("signal_outcome", sa.String(length=32), server_default="undecided", nullable=False),
            sa.Column("first_extreme_date", sa.Date(), nullable=True),
            sa.Column("confirm_judge_date", sa.Date(), nullable=True),
            sa.Column("planned_entry_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("actual_fill_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("actual_shares", sa.Integer(), server_default="0", nullable=False),
            sa.Column("exit_price", sa.Numeric(precision=12, scale=4), nullable=True),
            sa.Column("slippage_bps", sa.Numeric(precision=10, scale=2), nullable=True),
            sa.Column("pnl_pct", sa.Numeric(precision=10, scale=4), nullable=True),
            sa.Column("rule_adherence", sa.String(length=32), server_default="rule_win", nullable=False),
            sa.Column("deviation_note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_trade_review_ledger_plan", "trade_review_ledger", ["plan_id"])


def downgrade() -> None:
    op.drop_table("trade_review_ledger")
    op.drop_table("stock_trade_plan")
