"""add_hsgt_money_flow_and_top10

沪深港通资金流向 + 十大成交股建表。

背景：A股北向「每日持股明细」已停止披露，`northbound_hold` 无法继续更新；
本迁移新增的两张表使用 Tushare 仍在正常披露的口径（moneyflow_hsgt / hsgt_top10）
作为替补数据源。

注意：本项目启动时 `database.init_db()` 会执行 `Base.metadata.create_all`，
表可能已被自动创建，故此处做存在性判断，保证迁移可重复执行（幂等）。

Revision ID: a3f7c21d5e08
Revises: 1b264a92ab93
Create Date: 2026-08-16 13:52:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a3f7c21d5e08'
down_revision: Union[str, None] = '1b264a92ab93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    bind = op.get_bind()
    return sa.inspect(bind).has_table(name)


def upgrade() -> None:
    if not _has_table('hsgt_money_flow'):
        op.create_table(
            'hsgt_money_flow',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日'),
            sa.Column('hgt', sa.Numeric(precision=20, scale=4), nullable=True, comment='沪股通（百万元）'),
            sa.Column('sgt', sa.Numeric(precision=20, scale=4), nullable=True, comment='深股通（百万元）'),
            sa.Column('north_money', sa.Numeric(precision=20, scale=4), nullable=True, comment='北向资金合计（百万元）'),
            sa.Column('south_money', sa.Numeric(precision=20, scale=4), nullable=True, comment='南向资金合计（百万元）'),
            sa.Column('ggt_ss', sa.Numeric(precision=20, scale=4), nullable=True, comment='港股通（上海，百万元）'),
            sa.Column('ggt_sz', sa.Numeric(precision=20, scale=4), nullable=True, comment='港股通（深圳，百万元）'),
            sa.Column('data_source', sa.String(length=16), nullable=False, server_default='tushare', comment='数据来源'),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('trade_date', name='uq_hsgt_flow_date'),
            comment='沪深港通资金流向（日频，单位：百万元）',
        )
        op.create_index('ix_hsgt_money_flow_trade_date', 'hsgt_money_flow', ['trade_date'])

    if not _has_table('hsgt_top10'):
        op.create_table(
            'hsgt_top10',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日'),
            sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
            sa.Column('name', sa.String(length=64), nullable=True, comment='股票名称'),
            sa.Column('market_type', sa.String(length=4), nullable=False, server_default='1', comment='1=沪市 3=深市'),
            sa.Column('rank', sa.Integer(), nullable=True, comment='成交额排名'),
            sa.Column('close', sa.Numeric(precision=14, scale=4), nullable=True, comment='收盘价'),
            sa.Column('change', sa.Numeric(precision=14, scale=4), nullable=True, comment='涨跌额'),
            sa.Column('amount', sa.Numeric(precision=20, scale=2), nullable=True, comment='成交金额（元）'),
            sa.Column('net_amount', sa.Numeric(precision=20, scale=2), nullable=True, comment='净买入额（元）'),
            sa.Column('buy', sa.Numeric(precision=20, scale=2), nullable=True, comment='买入金额（元）'),
            sa.Column('sell', sa.Numeric(precision=20, scale=2), nullable=True, comment='卖出金额（元）'),
            sa.Column('data_source', sa.String(length=16), nullable=False, server_default='tushare', comment='数据来源'),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('trade_date', 'ts_code', 'market_type', name='uq_hsgt_top10_date_code_mkt'),
            comment='沪深股通十大成交股（日频）',
        )
        op.create_index('ix_hsgt_top10_trade_date', 'hsgt_top10', ['trade_date'])
        op.create_index('ix_hsgt_top10_ts_code', 'hsgt_top10', ['ts_code'])


def downgrade() -> None:
    if _has_table('hsgt_top10'):
        op.drop_index('ix_hsgt_top10_ts_code', table_name='hsgt_top10')
        op.drop_index('ix_hsgt_top10_trade_date', table_name='hsgt_top10')
        op.drop_table('hsgt_top10')

    if _has_table('hsgt_money_flow'):
        op.drop_index('ix_hsgt_money_flow_trade_date', table_name='hsgt_money_flow')
        op.drop_table('hsgt_money_flow')
