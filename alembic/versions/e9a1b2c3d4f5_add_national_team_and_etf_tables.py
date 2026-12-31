"""add national_team columns and etf observation tables

Revision ID: e9a1b2c3d4f5
Revises: d8f2c3a4b5e6
Create Date: 2026-12-19 17:12:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "e9a1b2c3d4f5"
down_revision: Union[str, None] = "d8f2c3a4b5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())

    # 1. institution_holding 补充国家队识别字段
    if _offline() or insp.has_table("institution_holding"):
        existing_cols = set() if _offline() else {c["name"] for c in insp.get_columns("institution_holding")}
        if "national_count" not in existing_cols:
            op.add_column(
                "institution_holding",
                sa.Column("national_count", sa.Integer(), server_default="0", nullable=True, comment="国家队主体家数（汇金/证金等）"),
            )
        if "national_hold_ratio" not in existing_cols:
            op.add_column(
                "institution_holding",
                sa.Column("national_hold_ratio", sa.Numeric(10, 4), nullable=True, comment="国家队合计持股比例%"),
            )

    # 2. etf_pool
    if _offline() or not insp.has_table("etf_pool"):
        op.create_table(
            "etf_pool",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("name", sa.String(length=64), nullable=False),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("benchmark_index", sa.String(length=64), nullable=True),
            sa.Column("is_core_22", sa.Boolean(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("ts_code", name="uq_etf_pool_code"),
            comment="重点观测宽基与行业 ETF 池",
        )
        op.create_index("ix_etf_pool_ts_code", "etf_pool", ["ts_code"], unique=False)

    # 3. etf_daily_share
    if _offline() or not insp.has_table("etf_daily_share"):
        op.create_table(
            "etf_daily_share",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("trade_date", sa.Date(), nullable=False),
            sa.Column("fd_share", sa.Numeric(20, 4), nullable=True),
            sa.Column("pre_share", sa.Numeric(20, 4), nullable=True),
            sa.Column("share_change", sa.Numeric(20, 4), nullable=True),
            sa.Column("close", sa.Numeric(14, 4), nullable=True),
            sa.Column("net_inflow_amt", sa.Numeric(20, 4), nullable=True),
            sa.Column("data_source", sa.String(length=16), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("ts_code", "trade_date", name="uq_etf_share_code_date"),
            comment="ETF 每日份额与估算净申赎（日频）",
        )
        op.create_index("ix_etf_daily_share_ts_code", "etf_daily_share", ["ts_code"], unique=False)
        op.create_index("ix_etf_daily_share_trade_date", "etf_daily_share", ["trade_date"], unique=False)

    # 4. etf_holder_snapshot
    if _offline() or not insp.has_table("etf_holder_snapshot"):
        op.create_table(
            "etf_holder_snapshot",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("ts_code", sa.String(length=16), nullable=False),
            sa.Column("period", sa.Date(), nullable=False),
            sa.Column("ann_date", sa.Date(), nullable=True),
            sa.Column("rank", sa.Integer(), nullable=True),
            sa.Column("holder_name", sa.String(length=128), nullable=False),
            sa.Column("is_national", sa.Boolean(), nullable=True),
            sa.Column("hold_share", sa.Numeric(20, 4), nullable=True),
            sa.Column("hold_ratio", sa.Numeric(10, 4), nullable=True),
            sa.Column("share_change", sa.Numeric(20, 4), nullable=True),
            sa.Column("source_url", sa.String(length=512), nullable=True),
            sa.Column("data_source", sa.String(length=16), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("ts_code", "period", "holder_name", name="uq_etf_holder_code_period_name"),
            comment="ETF 定期报告前十大持有人快照",
        )
        op.create_index("ix_etf_holder_snapshot_ts_code", "etf_holder_snapshot", ["ts_code"], unique=False)
        op.create_index("ix_etf_holder_snapshot_period", "etf_holder_snapshot", ["period"], unique=False)


def downgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    for tbl in ("etf_holder_snapshot", "etf_daily_share", "etf_pool"):
        if _offline() or insp.has_table(tbl):
            op.drop_table(tbl)
    if _offline() or insp.has_table("institution_holding"):
        cols = set() if _offline() else {c["name"] for c in insp.get_columns("institution_holding")}
        for col in ("national_hold_ratio", "national_count"):
            if col in cols:
                op.drop_column("institution_holding", col)
