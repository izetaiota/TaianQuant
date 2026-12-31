"""add backtest quality columns and research_log table

Revision ID: f1a2b3c4d5e6
Revises: e9a1b2c3d4f5
Create Date: 2026-12-19 21:12:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "e9a1b2c3d4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())

    if _offline() or insp.has_table("backtest_result"):
        cols = set() if _offline() else {c["name"] for c in insp.get_columns("backtest_result")}
        new_cols = [
            ("calmar_ratio", sa.Numeric(10, 4)),
            ("t_stat", sa.Numeric(10, 4)),
            ("max_underwater_days", sa.Integer()),
            ("config_snapshot", sa.JSON()),
            ("quality_report", sa.JSON()),
        ]
        for cname, ctype in new_cols:
            if cname not in cols:
                op.add_column("backtest_result", sa.Column(cname, ctype, nullable=True))

    if _offline() or not insp.has_table("research_log"):
        op.create_table(
            "research_log",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("strategy_id", sa.BigInteger(), nullable=False),
            sa.Column("task_id", sa.BigInteger(), nullable=True),
            sa.Column("strategy_type", sa.String(length=32), nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("variant_index", sa.Integer(), server_default="1", nullable=False),
            sa.Column("params", sa.JSON(), nullable=True),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("end_date", sa.Date(), nullable=False),
            sa.Column("total_return", sa.Numeric(10, 4), nullable=True),
            sa.Column("sharpe_ratio", sa.Numeric(10, 4), nullable=True),
            sa.Column("t_stat", sa.Numeric(10, 4), nullable=True),
            sa.Column("oos_sharpe", sa.Numeric(10, 4), nullable=True),
            sa.Column("passed_quality", sa.Boolean(), server_default=sa.text("false"), nullable=False),
            sa.Column("conclusion", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_research_log_strategy_variant", "research_log", ["strategy_id", "variant_index"], unique=False)


def downgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    if _offline() or insp.has_table("research_log"):
        op.drop_table("research_log")
    if _offline() or insp.has_table("backtest_result"):
        cols = set() if _offline() else {c["name"] for c in insp.get_columns("backtest_result")}
        for cname in ("quality_report", "config_snapshot", "max_underwater_days", "t_stat", "calmar_ratio"):
            if cname in cols:
                op.drop_column("backtest_result", cname)
