"""add_stock_daily_basic_income_balance

Revision ID: f0b223068a61
Revises: 
Create Date: 2026-03-29 12:30:45.016517

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = 'f0b223068a61'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _offline() -> bool:
    return context.get_context().as_sql


def upgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    if _offline() or not insp.has_table('balance_sheet'):
        op.create_table('balance_sheet',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('f_ann_date', sa.Date(), nullable=True, comment='实际公告日期'),
        sa.Column('end_date', sa.Date(), nullable=False, comment='报告期'),
        sa.Column('report_type', sa.String(length=4), nullable=True, comment='报告类型'),
        sa.Column('total_assets', sa.Numeric(precision=24, scale=4), nullable=True, comment='资产总计'),
        sa.Column('total_liab', sa.Numeric(precision=24, scale=4), nullable=True, comment='负债合计'),
        sa.Column('total_hldr_eqy_exc_min_int', sa.Numeric(precision=24, scale=4), nullable=True, comment='归母股东权益'),
        sa.Column('money_cap', sa.Numeric(precision=24, scale=4), nullable=True, comment='货币资金'),
        sa.Column('accounts_receiv', sa.Numeric(precision=24, scale=4), nullable=True, comment='应收账款'),
        sa.Column('inventories', sa.Numeric(precision=24, scale=4), nullable=True, comment='存货'),
        sa.Column('total_cur_assets', sa.Numeric(precision=24, scale=4), nullable=True, comment='流动资产合计'),
        sa.Column('total_nca', sa.Numeric(precision=24, scale=4), nullable=True, comment='非流动资产合计'),
        sa.Column('total_cur_liab', sa.Numeric(precision=24, scale=4), nullable=True, comment='流动负债合计'),
        sa.Column('total_ncl', sa.Numeric(precision=24, scale=4), nullable=True, comment='非流动负债合计'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'end_date', 'report_type', name='uq_balance_sheet')
        )
    if _offline() or not insp.has_table('income_statement'):
        op.create_table('income_statement',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('f_ann_date', sa.Date(), nullable=True, comment='实际公告日期'),
        sa.Column('end_date', sa.Date(), nullable=False, comment='报告期'),
        sa.Column('report_type', sa.String(length=4), nullable=True, comment='报告类型 1合并/11单季合并'),
        sa.Column('comp_type', sa.String(length=4), nullable=True, comment='公司类型'),
        sa.Column('total_revenue', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业总收入'),
        sa.Column('revenue', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业收入'),
        sa.Column('total_cogs', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业总成本'),
        sa.Column('operate_profit', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业利润'),
        sa.Column('n_income', sa.Numeric(precision=24, scale=4), nullable=True, comment='净利润'),
        sa.Column('n_income_attr_p', sa.Numeric(precision=24, scale=4), nullable=True, comment='归母净利润'),
        sa.Column('basic_eps', sa.Numeric(precision=16, scale=4), nullable=True, comment='基本每股收益'),
        sa.Column('diluted_eps', sa.Numeric(precision=16, scale=4), nullable=True, comment='稀释每股收益'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'end_date', 'report_type', name='uq_income_statement')
        )
    if _offline() or not insp.has_table('stock_daily_basic'):
        op.create_table('stock_daily_basic',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('close', sa.Numeric(precision=12, scale=4), nullable=True, comment='当日收盘价'),
        sa.Column('turnover_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='换手率%'),
        sa.Column('turnover_rate_f', sa.Numeric(precision=10, scale=4), nullable=True, comment='自由流通换手率%'),
        sa.Column('volume_ratio', sa.Numeric(precision=10, scale=4), nullable=True, comment='量比'),
        sa.Column('pe', sa.Numeric(precision=16, scale=4), nullable=True, comment='市盈率（总市值/净利润）'),
        sa.Column('pe_ttm', sa.Numeric(precision=16, scale=4), nullable=True, comment='市盈率TTM'),
        sa.Column('pb', sa.Numeric(precision=16, scale=4), nullable=True, comment='市净率'),
        sa.Column('ps', sa.Numeric(precision=16, scale=4), nullable=True, comment='市销率'),
        sa.Column('ps_ttm', sa.Numeric(precision=16, scale=4), nullable=True, comment='市销率TTM'),
        sa.Column('dv_ratio', sa.Numeric(precision=10, scale=4), nullable=True, comment='股息率%'),
        sa.Column('dv_ttm', sa.Numeric(precision=10, scale=4), nullable=True, comment='股息率TTM%'),
        sa.Column('total_share', sa.Numeric(precision=24, scale=4), nullable=True, comment='总股本（万股）'),
        sa.Column('float_share', sa.Numeric(precision=24, scale=4), nullable=True, comment='流通股本（万股）'),
        sa.Column('free_share', sa.Numeric(precision=24, scale=4), nullable=True, comment='自由流通股本（万股）'),
        sa.Column('total_mv', sa.Numeric(precision=24, scale=4), nullable=True, comment='总市值（万元）'),
        sa.Column('circ_mv', sa.Numeric(precision=24, scale=4), nullable=True, comment='流通市值（万元）'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'trade_date', name='uq_stock_daily_basic')
        )


def downgrade() -> None:
    insp = None if _offline() else sa.inspect(op.get_bind())
    for tbl in ('stock_daily_basic', 'income_statement', 'balance_sheet'):
        if _offline() or insp.has_table(tbl):
            op.drop_table(tbl)
    op.create_table('trading_strategy',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('name', sa.VARCHAR(length=128), autoincrement=False, nullable=False, comment='策略名称'),
    sa.Column('strategy_type', sa.VARCHAR(length=32), autoincrement=False, nullable=False, comment='策略类型: ma_cross/rsi/macd/custom'),
    sa.Column('description', sa.TEXT(), autoincrement=False, nullable=True, comment='策略描述'),
    sa.Column('params', postgresql.JSON(astext_type=sa.Text()), autoincrement=False, nullable=True, comment='策略参数（JSON）'),
    sa.Column('status', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='active/paused/archived'),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.Column('updated_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='trading_strategy_pkey'),
    sa.UniqueConstraint('name', name='trading_strategy_name_key')
    )
    op.create_table('sys_role',
    sa.Column('id', sa.BIGINT(), server_default=sa.text("nextval('sys_role_id_seq'::regclass)"), autoincrement=True, nullable=False),
    sa.Column('code', sa.VARCHAR(length=32), autoincrement=False, nullable=False, comment='角色代码 R_SUPER/R_ADMIN/R_NORMAL'),
    sa.Column('name', sa.VARCHAR(length=64), autoincrement=False, nullable=False, comment='角色名称'),
    sa.Column('description', sa.TEXT(), autoincrement=False, nullable=True, comment='角色描述'),
    sa.Column('is_active', sa.BOOLEAN(), autoincrement=False, nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='sys_role_pkey'),
    sa.UniqueConstraint('code', name='sys_role_code_key'),
    postgresql_ignore_search_path=False
    )
    op.create_table('alert_rule',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('name', sa.VARCHAR(length=128), autoincrement=False, nullable=False, comment='告警名称'),
    sa.Column('rule_type', sa.VARCHAR(length=32), autoincrement=False, nullable=False, comment='price_change/vol_anomaly/system_health/data_gap'),
    sa.Column('target', sa.VARCHAR(length=64), autoincrement=False, nullable=True, comment='监控对象（ts_code 或 system）'),
    sa.Column('threshold', sa.NUMERIC(precision=12, scale=4), autoincrement=False, nullable=True, comment='阈值'),
    sa.Column('status', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='active/paused'),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='alert_rule_pkey')
    )
    op.create_table('sys_permission',
    sa.Column('id', sa.BIGINT(), server_default=sa.text("nextval('sys_permission_id_seq'::regclass)"), autoincrement=True, nullable=False),
    sa.Column('code', sa.VARCHAR(length=64), autoincrement=False, nullable=False, comment='权限代码 如 B_STOCK_READ'),
    sa.Column('name', sa.VARCHAR(length=64), autoincrement=False, nullable=False, comment='权限名称'),
    sa.Column('type', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='类型: menu/button/api'),
    sa.Column('description', sa.TEXT(), autoincrement=False, nullable=True),
    sa.Column('is_active', sa.BOOLEAN(), autoincrement=False, nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='sys_permission_pkey'),
    sa.UniqueConstraint('code', name='sys_permission_code_key'),
    postgresql_ignore_search_path=False
    )
    op.create_table('user_role',
    sa.Column('user_id', sa.BIGINT(), autoincrement=False, nullable=False),
    sa.Column('role_id', sa.BIGINT(), autoincrement=False, nullable=False),
    sa.ForeignKeyConstraint(['role_id'], ['sys_role.id'], name='user_role_role_id_fkey', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['sys_user.id'], name='user_role_user_id_fkey', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'role_id', name='user_role_pkey')
    )
    op.create_table('sys_user',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('username', sa.VARCHAR(length=64), autoincrement=False, nullable=False, comment='登录用户名'),
    sa.Column('password_hash', sa.VARCHAR(length=128), autoincrement=False, nullable=False, comment='bcrypt 哈希密码'),
    sa.Column('email', sa.VARCHAR(length=128), autoincrement=False, nullable=True, comment='邮箱'),
    sa.Column('nickname', sa.VARCHAR(length=64), autoincrement=False, nullable=True, comment='昵称'),
    sa.Column('avatar', sa.TEXT(), autoincrement=False, nullable=True, comment='头像 URL'),
    sa.Column('is_active', sa.BOOLEAN(), autoincrement=False, nullable=False, comment='是否启用'),
    sa.Column('is_superuser', sa.BOOLEAN(), autoincrement=False, nullable=False, comment='超级管理员'),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.Column('updated_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='sys_user_pkey'),
    sa.UniqueConstraint('email', name='sys_user_email_key'),
    sa.UniqueConstraint('username', name='sys_user_username_key')
    )
    op.create_table('backtest_task',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('strategy_id', sa.BIGINT(), autoincrement=False, nullable=False, comment='关联策略 ID'),
    sa.Column('ts_code', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='回测标的'),
    sa.Column('start_date', sa.DATE(), autoincrement=False, nullable=False, comment='回测开始日期'),
    sa.Column('end_date', sa.DATE(), autoincrement=False, nullable=False, comment='回测结束日期'),
    sa.Column('initial_capital', sa.NUMERIC(precision=18, scale=2), autoincrement=False, nullable=False, comment='初始资金'),
    sa.Column('status', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='pending/running/done/failed'),
    sa.Column('error_msg', sa.TEXT(), autoincrement=False, nullable=True),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.Column('finished_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=True),
    sa.PrimaryKeyConstraint('id', name='backtest_task_pkey')
    )
    op.create_index('ix_backtest_task_strategy', 'backtest_task', ['strategy_id'], unique=False)
    op.create_index('ix_backtest_task_created', 'backtest_task', ['created_at'], unique=False)
    op.create_table('role_permission',
    sa.Column('role_id', sa.BIGINT(), autoincrement=False, nullable=False),
    sa.Column('perm_id', sa.BIGINT(), autoincrement=False, nullable=False),
    sa.ForeignKeyConstraint(['perm_id'], ['sys_permission.id'], name='role_permission_perm_id_fkey', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['role_id'], ['sys_role.id'], name='role_permission_role_id_fkey', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('role_id', 'perm_id', name='role_permission_pkey')
    )
    op.create_table('backtest_result',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('task_id', sa.BIGINT(), autoincrement=False, nullable=False, comment='关联回测任务 ID'),
    sa.Column('total_return', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='总收益率%'),
    sa.Column('annual_return', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='年化收益率%'),
    sa.Column('sharpe_ratio', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='夏普比率'),
    sa.Column('max_drawdown', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='最大回撤%'),
    sa.Column('win_rate', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='胜率%'),
    sa.Column('trade_count', sa.INTEGER(), autoincrement=False, nullable=True, comment='交易次数'),
    sa.Column('profit_factor', sa.NUMERIC(precision=10, scale=4), autoincrement=False, nullable=True, comment='盈亏比'),
    sa.Column('equity_curve', postgresql.JSON(astext_type=sa.Text()), autoincrement=False, nullable=True, comment='资金曲线 [{date, equity}]'),
    sa.Column('trades', postgresql.JSON(astext_type=sa.Text()), autoincrement=False, nullable=True, comment='交易记录列表'),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='backtest_result_pkey'),
    sa.UniqueConstraint('task_id', name='backtest_result_task_id_key')
    )
    op.create_table('alert_event',
    sa.Column('id', sa.BIGINT(), autoincrement=True, nullable=False),
    sa.Column('rule_id', sa.BIGINT(), autoincrement=False, nullable=True, comment='关联规则 ID'),
    sa.Column('level', sa.VARCHAR(length=16), autoincrement=False, nullable=False, comment='info/warning/critical'),
    sa.Column('title', sa.VARCHAR(length=256), autoincrement=False, nullable=False),
    sa.Column('detail', sa.TEXT(), autoincrement=False, nullable=True),
    sa.Column('is_resolved', sa.BOOLEAN(), autoincrement=False, nullable=False),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='alert_event_pkey')
    )
    op.create_index('ix_alert_event_created', 'alert_event', ['created_at'], unique=False)
    op.drop_table('stock_daily_basic')
    op.drop_table('income_statement')
    op.drop_table('balance_sheet')
    # ### end Alembic commands ###
