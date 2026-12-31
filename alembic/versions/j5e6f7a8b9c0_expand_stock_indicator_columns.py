"""expand stock_indicator with A-share extended indicators

Revision ID: j5e6f7a8b9c0
Revises: i4d5e6f7a8b9
Create Date: 2026-12-27 17:50:00.000000

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "j5e6f7a8b9c0"
down_revision: Union[str, None] = "i4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_NEW_COLUMNS: list[tuple[str, sa.types.TypeEngine]] = [
    ("cci14", sa.Numeric(precision=12, scale=4)),
    ("wr14", sa.Numeric(precision=10, scale=4)),
    ("dmi_pdi", sa.Numeric(precision=10, scale=4)),
    ("dmi_mdi", sa.Numeric(precision=10, scale=4)),
    ("adx14", sa.Numeric(precision=10, scale=4)),
    ("bias6", sa.Numeric(precision=10, scale=4)),
    ("bias12", sa.Numeric(precision=10, scale=4)),
    ("bias24", sa.Numeric(precision=10, scale=4)),
    ("psy12", sa.Numeric(precision=10, scale=4)),
    ("supertrend", sa.Numeric(precision=16, scale=6)),
    ("supertrend_dir", sa.Numeric(precision=6, scale=2)),
]


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    existing: set[str] = set()
    if not _offline():
        insp = sa.inspect(op.get_bind())
        if insp.has_table("stock_indicator"):
            existing = {c["name"] for c in insp.get_columns("stock_indicator")}

    for col_name, col_type in _NEW_COLUMNS:
        if _offline() or col_name not in existing:
            op.add_column("stock_indicator", sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    for col_name, _ in reversed(_NEW_COLUMNS):
        op.drop_column("stock_indicator", col_name)
