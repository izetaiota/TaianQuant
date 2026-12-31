"""add emotion, viewpoint, monitor and tushare reference tables

新增 25 张表，全部没有外键，按用途分四组：
- 基础参考数据 17 张：交易日历、涨跌停价、财务指标与现金流量表、股东增减持、龙虎榜与榜单、题材、游资名录等
- 市场情绪 1 张：market_emotion_snapshot
- 观点共识与次日验证 2 张：viewpoint_consensus、viewpoint_check
- 监控与巡检 5 张：monitor_item、monitor_rule、monitor_event、notify_log、inspection_snapshot

注意：本项目启动时 `database.init_db()` 会执行 `Base.metadata.create_all` 并把时序表转成 TimescaleDB 超表，
表可能已被自动创建，故此处做存在性判断，保证迁移可重复执行（幂等）。
离线模式（`--sql`）拿不到连接、无法判断是否已存在：升级会生成完整的建表语句，降级会生成完整的删表语句。
stock_price_limit、stock_limit_pool、stock_kpl_limit 是时序表，建表后转成超表。

Revision ID: ed7dad927942
Revises: a3f7c21d5e08
Create Date: 2026-12-06 21:32:07.785119

"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'ed7dad927942'
down_revision: Union[str, None] = 'a3f7c21d5e08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 建完表要立刻转成 TimescaleDB 超表的时序表（与 init_db 的做法一致）
HYPERTABLES = {'stock_price_limit': 'trade_date', 'stock_limit_pool': 'trade_date', 'stock_kpl_limit': 'trade_date'}
# 本次新增的表，按建表顺序；downgrade 用它的倒序
NEW_TABLES = [
    'cash_flow_statement',
    'stock_fina_indicator',
    'stock_holder_trade',
    'stock_kpl_limit',
    'stock_limit_pool',
    'stock_moneyflow',
    'stock_performance_express',
    'stock_performance_forecast',
    'stock_price_limit',
    'stock_research_report',
    'stock_share_float',
    'stock_top_inst',
    'stock_top_list',
    'theme_kpl',
    'theme_kpl_cons',
    'trade_calendar',
    'trader_directory',
    'market_emotion_snapshot',
    'viewpoint_check',
    'viewpoint_consensus',
    'inspection_snapshot',
    'monitor_event',
    'monitor_item',
    'monitor_rule',
    'notify_log',
]


def _offline() -> bool:
    """离线模式（`--sql`）下没有连接，查不了库结构。"""
    return context.get_context().as_sql


def _table_exists(name: str) -> bool | None:
    """表是否存在；离线模式下无从判断，返回 None。"""
    return None if _offline() else sa.inspect(op.get_bind()).has_table(name)


def _should_create(name: str) -> bool:
    """要不要建这张表。离线模式下按「要」处理，生成完整的建表语句。"""
    return _table_exists(name) is not True


def _should_drop(name: str) -> bool:
    """要不要删这张表。离线模式下按「要」处理，生成完整的删表语句。"""
    return _table_exists(name) is not False


def _should_create_index(table: str, name: str) -> bool:
    if _offline():
        return True
    return all(index["name"] != name for index in sa.inspect(op.get_bind()).get_indexes(table))


def _make_hypertable(table: str) -> None:
    op.execute(f"SELECT create_hypertable('{table}', '{HYPERTABLES[table]}', if_not_exists => TRUE)")


def upgrade() -> None:
    # ── 基础参考数据：交易日历、涨跌停价、财务与股东、龙虎榜与榜单、题材、游资名录 ──
    if _should_create('cash_flow_statement'):
        op.create_table('cash_flow_statement',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('f_ann_date', sa.Date(), nullable=True, comment='实际公告日期'),
        sa.Column('end_date', sa.Date(), nullable=False, comment='报告期'),
        sa.Column('report_type', sa.String(length=4), nullable=True, comment='报告类型 1合并/11单季合并'),
        sa.Column('n_cashflow_act', sa.Numeric(precision=26, scale=4), nullable=True, comment='经营活动产生的现金流量净额'),
        sa.Column('n_cashflow_inv_act', sa.Numeric(precision=26, scale=4), nullable=True, comment='投资活动产生的现金流量净额'),
        sa.Column('n_cash_flows_fnc_act', sa.Numeric(precision=26, scale=4), nullable=True, comment='筹资活动产生的现金流量净额'),
        sa.Column('c_fr_sale_sg', sa.Numeric(precision=26, scale=4), nullable=True, comment='销售商品、提供劳务收到的现金'),
        sa.Column('c_cash_equ_end_period', sa.Numeric(precision=26, scale=4), nullable=True, comment='期末现金及现金等价物余额'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'end_date', 'report_type', name='uq_cash_flow_statement')
        )
    if _should_create('stock_fina_indicator'):
        op.create_table('stock_fina_indicator',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('end_date', sa.Date(), nullable=False, comment='报告期'),
        sa.Column('eps', sa.Numeric(precision=16, scale=4), nullable=True, comment='基本每股收益'),
        sa.Column('bps', sa.Numeric(precision=16, scale=4), nullable=True, comment='每股净资产'),
        sa.Column('roe', sa.Numeric(precision=10, scale=4), nullable=True, comment='净资产收益率(平均)'),
        sa.Column('roe_waa', sa.Numeric(precision=10, scale=4), nullable=True, comment='加权平均净资产收益率'),
        sa.Column('roe_dt', sa.Numeric(precision=10, scale=4), nullable=True, comment='净资产收益率(扣除非经常损益)'),
        sa.Column('roe_yearly', sa.Numeric(precision=10, scale=4), nullable=True, comment='年化净资产收益率'),
        sa.Column('grossprofit_margin', sa.Numeric(precision=10, scale=4), nullable=True, comment='销售毛利率%'),
        sa.Column('netprofit_margin', sa.Numeric(precision=10, scale=4), nullable=True, comment='销售净利率%'),
        sa.Column('debt_to_assets', sa.Numeric(precision=10, scale=4), nullable=True, comment='资产负债率%'),
        sa.Column('current_ratio', sa.Numeric(precision=10, scale=4), nullable=True, comment='流动比率'),
        sa.Column('quick_ratio', sa.Numeric(precision=10, scale=4), nullable=True, comment='速动比率'),
        sa.Column('netprofit_yoy', sa.Numeric(precision=12, scale=4), nullable=True, comment='归母净利润同比增长率%'),
        sa.Column('dt_netprofit_yoy', sa.Numeric(precision=12, scale=4), nullable=True, comment='扣非归母净利润同比增长率%'),
        sa.Column('or_yoy', sa.Numeric(precision=12, scale=4), nullable=True, comment='营业总收入同比增长率%'),
        sa.Column('tr_yoy', sa.Numeric(precision=12, scale=4), nullable=True, comment='营业收入同比增长率%'),
        sa.Column('q_sales_yoy', sa.Numeric(precision=12, scale=4), nullable=True, comment='单季营业总收入同比增长率%'),
        sa.Column('profit_dedt', sa.Numeric(precision=24, scale=4), nullable=True, comment='扣除非经常性损益后的净利润'),
        sa.Column('ocfps', sa.Numeric(precision=16, scale=4), nullable=True, comment='每股经营活动现金流'),
        sa.Column('ebit', sa.Numeric(precision=24, scale=4), nullable=True, comment='息税前利润'),
        sa.Column('arturn', sa.Numeric(precision=10, scale=4), nullable=True, comment='应收账款周转率'),
        sa.Column('invturn', sa.Numeric(precision=10, scale=4), nullable=True, comment='存货周转率'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'end_date', name='uq_stock_fina_indicator')
        )
    if _should_create('stock_holder_trade'):
        op.create_table('stock_holder_trade',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('holder_name', sa.String(length=128), nullable=True, comment='股东名称'),
        sa.Column('holder_type', sa.String(length=4), nullable=True, comment='股东类型 G高管 P个人 C公司'),
        sa.Column('in_de', sa.String(length=4), nullable=True, comment='变动方向 IN增持 DE减持'),
        sa.Column('change_vol', sa.Numeric(precision=20, scale=2), nullable=True, comment='变动数量(股)'),
        sa.Column('change_ratio', sa.Numeric(precision=10, scale=6), nullable=True, comment='占流通比例%'),
        sa.Column('after_ratio', sa.Numeric(precision=10, scale=6), nullable=True, comment='变动后占流通比例%'),
        sa.Column('avg_price', sa.Numeric(precision=12, scale=4), nullable=True, comment='平均价格'),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('stock_holder_trade', 'ix_stock_holder_trade_ts_code'):
        op.create_index(op.f('ix_stock_holder_trade_ts_code'), 'stock_holder_trade', ['ts_code'], unique=False)
    if _should_create('stock_kpl_limit'):
        op.create_table('stock_kpl_limit',
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='股票名称'),
        sa.Column('lu_time', sa.String(length=8), nullable=True, comment='涨停时间'),
        sa.Column('ld_time', sa.String(length=8), nullable=True, comment='跌停时间'),
        sa.Column('open_time', sa.String(length=8), nullable=True, comment='开板时间'),
        sa.Column('last_time', sa.String(length=8), nullable=True, comment='最后封板时间'),
        sa.Column('lu_desc', sa.String(length=64), nullable=True, comment='涨停原因'),
        sa.Column('tag', sa.String(length=8), nullable=False, comment='榜单类型 涨停/炸板/跌停'),
        sa.Column('theme', sa.String(length=255), nullable=True, comment='炒作题材（顿号分隔）'),
        sa.Column('status', sa.String(length=16), nullable=True, comment='板型 首板/N连板/N天M板'),
        sa.Column('net_change', sa.Numeric(precision=20, scale=2), nullable=True, comment='净额'),
        sa.Column('bid_amount', sa.Numeric(precision=20, scale=2), nullable=True, comment='竞价金额'),
        sa.Column('limit_order', sa.Numeric(precision=20, scale=2), nullable=True, comment='涨停委买额'),
        sa.Column('lu_limit_order', sa.Numeric(precision=20, scale=2), nullable=True, comment='涨停锁仓额'),
        sa.Column('lu_bid_vol', sa.Numeric(precision=20, scale=2), nullable=True, comment='涨停竞价成交量'),
        sa.Column('bid_change', sa.Numeric(precision=10, scale=4), nullable=True, comment='竞价金额变化'),
        sa.Column('bid_turnover', sa.Numeric(precision=10, scale=4), nullable=True, comment='竞价换手率%'),
        sa.Column('bid_pct_chg', sa.Numeric(precision=10, scale=4), nullable=True, comment='竞价涨幅%'),
        sa.Column('rt_pct_chg', sa.Numeric(precision=10, scale=4), nullable=True, comment='实时涨幅%'),
        sa.Column('pct_chg', sa.Numeric(precision=10, scale=4), nullable=True, comment='涨跌幅%'),
        sa.Column('amount', sa.Numeric(precision=20, scale=2), nullable=True, comment='成交额'),
        sa.Column('turnover_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='换手率%'),
        sa.Column('free_float', sa.Numeric(precision=20, scale=4), nullable=True, comment='实际流通股(股)'),
        sa.PrimaryKeyConstraint('trade_date', 'ts_code', 'tag', name='pk_stock_kpl_limit')
        )
        _make_hypertable('stock_kpl_limit')
    if _should_create('stock_limit_pool'):
        op.create_table('stock_limit_pool',
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='股票名称'),
        sa.Column('industry', sa.String(length=32), nullable=True, comment='所属行业'),
        sa.Column('close', sa.Numeric(precision=12, scale=4), nullable=True, comment='收盘价'),
        sa.Column('pct_chg', sa.Numeric(precision=10, scale=4), nullable=True, comment='涨跌幅%'),
        sa.Column('amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='成交额'),
        sa.Column('limit_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='涨跌停价'),
        sa.Column('float_mv', sa.Numeric(precision=20, scale=4), nullable=True, comment='流通市值(万元)'),
        sa.Column('total_mv', sa.Numeric(precision=20, scale=4), nullable=True, comment='总市值(万元)'),
        sa.Column('turnover_ratio', sa.Numeric(precision=10, scale=4), nullable=True, comment='换手率%'),
        sa.Column('fd_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='封单金额'),
        sa.Column('first_time', sa.String(length=8), nullable=True, comment='首次涨跌停时间 HH:MM:SS'),
        sa.Column('last_time', sa.String(length=8), nullable=True, comment='最后涨跌停时间 HH:MM:SS'),
        sa.Column('open_times', sa.Integer(), nullable=True, comment='打开次数'),
        sa.Column('up_stat', sa.String(length=16), nullable=True, comment='N天M板'),
        sa.Column('limit_times', sa.Integer(), nullable=True, comment='连续板数'),
        sa.Column('limit_type', sa.String(length=1), nullable=False, comment='U涨停/Z炸板/D跌停'),
        sa.PrimaryKeyConstraint('trade_date', 'ts_code', name='pk_stock_limit_pool')
        )
        _make_hypertable('stock_limit_pool')
    if _should_create('stock_moneyflow'):
        op.create_table('stock_moneyflow',
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('buy_lg_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='大单买入金额'),
        sa.Column('sell_lg_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='大单卖出金额'),
        sa.Column('buy_elg_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='超大单买入金额'),
        sa.Column('sell_elg_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='超大单卖出金额'),
        sa.Column('net_mf_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='净流入额（数据方口径）'),
        sa.PrimaryKeyConstraint('ts_code', 'trade_date', name='pk_stock_moneyflow')
        )
    if _should_create('stock_performance_express'):
        op.create_table('stock_performance_express',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('end_date', sa.Date(), nullable=True, comment='报告期'),
        sa.Column('revenue', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业总收入(元)'),
        sa.Column('operate_profit', sa.Numeric(precision=24, scale=4), nullable=True, comment='营业利润(元)'),
        sa.Column('n_income', sa.Numeric(precision=24, scale=4), nullable=True, comment='净利润(元)'),
        sa.Column('yoy_net_profit', sa.Numeric(precision=12, scale=4), nullable=True, comment='净利润同比增长率%'),
        sa.Column('perf_summary', sa.Text(), nullable=True, comment='业绩简要说明'),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('stock_performance_express', 'ix_stock_performance_express_ts_code'):
        op.create_index(op.f('ix_stock_performance_express_ts_code'), 'stock_performance_express', ['ts_code'], unique=False)
    if _should_create('stock_performance_forecast'):
        op.create_table('stock_performance_forecast',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('end_date', sa.Date(), nullable=True, comment='报告期'),
        sa.Column('type', sa.String(length=16), nullable=True, comment='预告类型 预增/预减/扭亏/首亏等'),
        sa.Column('p_change_min', sa.Numeric(precision=12, scale=4), nullable=True, comment='净利润变动幅度下限%'),
        sa.Column('p_change_max', sa.Numeric(precision=12, scale=4), nullable=True, comment='净利润变动幅度上限%'),
        sa.Column('net_profit_min', sa.Numeric(precision=24, scale=4), nullable=True, comment='预告净利润下限(元)'),
        sa.Column('net_profit_max', sa.Numeric(precision=24, scale=4), nullable=True, comment='预告净利润上限(元)'),
        sa.Column('summary', sa.Text(), nullable=True, comment='预告内容摘要'),
        sa.Column('change_reason', sa.Text(), nullable=True, comment='变动原因'),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('stock_performance_forecast', 'ix_stock_performance_forecast_ts_code'):
        op.create_index(op.f('ix_stock_performance_forecast_ts_code'), 'stock_performance_forecast', ['ts_code'], unique=False)
    if _should_create('stock_price_limit'):
        op.create_table('stock_price_limit',
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('up_limit', sa.Numeric(precision=12, scale=4), nullable=True, comment='涨停价'),
        sa.Column('down_limit', sa.Numeric(precision=12, scale=4), nullable=True, comment='跌停价'),
        sa.PrimaryKeyConstraint('ts_code', 'trade_date', name='pk_stock_price_limit')
        )
        _make_hypertable('stock_price_limit')
    if _should_create('stock_research_report'):
        op.create_table('stock_research_report',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('report_date', sa.Date(), nullable=True, comment='报告日期'),
        sa.Column('report_title', sa.String(length=255), nullable=True, comment='报告标题'),
        sa.Column('report_type', sa.String(length=32), nullable=True, comment='报告类型'),
        sa.Column('org_name', sa.String(length=64), nullable=True, comment='机构名称'),
        sa.Column('author_name', sa.String(length=128), nullable=True, comment='作者'),
        sa.Column('rating', sa.String(length=16), nullable=True, comment='机构评级'),
        sa.Column('max_price', sa.Numeric(precision=12, scale=4), nullable=True, comment='预测最高价'),
        sa.Column('min_price', sa.Numeric(precision=12, scale=4), nullable=True, comment='预测最低价'),
        sa.Column('fetched_at', sa.DateTime(), nullable=False, comment='抓取时间'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'report_date', 'report_title', 'org_name', name='uq_stock_research_report')
        )
    if _should_create_index('stock_research_report', 'ix_stock_research_report_report_date'):
        op.create_index(op.f('ix_stock_research_report_report_date'), 'stock_research_report', ['report_date'], unique=False)
    if _should_create_index('stock_research_report', 'ix_stock_research_report_ts_code'):
        op.create_index(op.f('ix_stock_research_report_ts_code'), 'stock_research_report', ['ts_code'], unique=False)
    if _should_create('stock_share_float'):
        op.create_table('stock_share_float',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('ann_date', sa.Date(), nullable=True, comment='公告日期'),
        sa.Column('float_date', sa.Date(), nullable=True, comment='解禁日期'),
        sa.Column('float_share', sa.Numeric(precision=20, scale=4), nullable=True, comment='解禁股份(股)'),
        sa.Column('float_ratio', sa.Numeric(precision=10, scale=6), nullable=True, comment='占总股本比例%'),
        sa.Column('holder_name', sa.String(length=128), nullable=True, comment='股东名称'),
        sa.Column('share_type', sa.String(length=32), nullable=True, comment='股份类型'),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('stock_share_float', 'ix_stock_share_float_ts_code'):
        op.create_index(op.f('ix_stock_share_float_ts_code'), 'stock_share_float', ['ts_code'], unique=False)
    if _should_create('stock_top_inst'):
        op.create_table('stock_top_inst',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('exalter', sa.String(length=128), nullable=True, comment='营业部名称'),
        sa.Column('buy', sa.Numeric(precision=20, scale=2), nullable=True, comment='买入额'),
        sa.Column('buy_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='买入占比%'),
        sa.Column('sell', sa.Numeric(precision=20, scale=2), nullable=True, comment='卖出额'),
        sa.Column('sell_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='卖出占比%'),
        sa.Column('net_buy', sa.Numeric(precision=20, scale=2), nullable=True, comment='净买入额'),
        sa.Column('side', sa.String(length=1), nullable=True, comment='0买方/1卖方'),
        sa.Column('reason', sa.String(length=255), nullable=True, comment='上榜原因'),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('stock_top_inst', 'ix_stock_top_inst_code'):
        op.create_index('ix_stock_top_inst_code', 'stock_top_inst', ['ts_code', 'trade_date'], unique=False)
    if _should_create_index('stock_top_inst', 'ix_stock_top_inst_exalter'):
        op.create_index('ix_stock_top_inst_exalter', 'stock_top_inst', ['exalter'], unique=False)
    if _should_create('stock_top_list'):
        op.create_table('stock_top_list',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='股票名称'),
        sa.Column('close', sa.Numeric(precision=12, scale=4), nullable=True, comment='收盘价'),
        sa.Column('pct_change', sa.Numeric(precision=10, scale=4), nullable=True, comment='涨跌幅%'),
        sa.Column('turnover_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='换手率%'),
        sa.Column('amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='总成交额'),
        sa.Column('l_sell', sa.Numeric(precision=20, scale=4), nullable=True, comment='龙虎榜卖出额'),
        sa.Column('l_buy', sa.Numeric(precision=20, scale=4), nullable=True, comment='龙虎榜买入额'),
        sa.Column('l_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='龙虎榜成交额'),
        sa.Column('net_amount', sa.Numeric(precision=20, scale=4), nullable=True, comment='龙虎榜净买入额'),
        sa.Column('net_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='龙虎榜净买入额占比%'),
        sa.Column('amount_rate', sa.Numeric(precision=10, scale=4), nullable=True, comment='龙虎榜成交额占比%'),
        sa.Column('reason', sa.String(length=255), nullable=True, comment='上榜原因'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trade_date', 'ts_code', name='uq_stock_top_list')
        )
    if _should_create('theme_kpl'):
        op.create_table('theme_kpl',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='题材代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='题材名称'),
        sa.Column('z_t_num', sa.Integer(), nullable=True, comment='涨停家数'),
        sa.Column('up_num', sa.Integer(), nullable=True, comment='上涨家数'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trade_date', 'ts_code', name='uq_theme_kpl')
        )
    if _should_create('theme_kpl_cons'):
        op.create_table('theme_kpl_cons',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='题材代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='题材名称'),
        sa.Column('con_code', sa.String(length=16), nullable=False, comment='成分股代码'),
        sa.Column('con_name', sa.String(length=64), nullable=True, comment='成分股名称'),
        sa.Column('desc', sa.Text(), nullable=True, comment='入选原因'),
        sa.Column('hot_num', sa.Integer(), nullable=True, comment='题材热度'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', 'con_code', 'trade_date', name='uq_theme_kpl_cons')
        )
    if _should_create('trade_calendar'):
        op.create_table('trade_calendar',
        sa.Column('cal_date', sa.Date(), nullable=False, comment='自然日'),
        sa.Column('is_open', sa.Integer(), nullable=False, comment='是否交易日 1开市/0休市'),
        sa.Column('pretrade_date', sa.Date(), nullable=True, comment='上一交易日'),
        sa.PrimaryKeyConstraint('cal_date')
        )
    if _should_create('trader_directory'):
        op.create_table('trader_directory',
        sa.Column('name', sa.String(length=64), nullable=False, comment='游资名称'),
        sa.Column('desc', sa.Text(), nullable=True, comment='风格简介'),
        sa.Column('orgs', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='常用营业部简称列表'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('name')
        )

    # ── 市场情绪快照 ──
    if _should_create('market_emotion_snapshot'):
        op.create_table('market_emotion_snapshot',
        sa.Column('trade_date', sa.Date(), nullable=False, comment='交易日期'),
        sa.Column('model_version', sa.String(length=16), nullable=False, comment='模型版本'),
        sa.Column('emotion_score', sa.Numeric(precision=6, scale=2), nullable=True, comment='情绪总分 0-100'),
        sa.Column('heat', sa.Numeric(precision=6, scale=2), nullable=True, comment='热度分'),
        sa.Column('profit', sa.Numeric(precision=6, scale=2), nullable=True, comment='赚钱效应分'),
        sa.Column('structure', sa.Numeric(precision=6, scale=2), nullable=True, comment='结构分'),
        sa.Column('phase', sa.String(length=16), nullable=True, comment='周期阶段'),
        sa.Column('confidence', sa.String(length=16), nullable=True, comment='置信度 正式/中等/较低/试运行'),
        sa.Column('history_samples', sa.Integer(), nullable=False, comment='参与分位计算的历史样本数'),
        sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='原始指标与分项'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('trade_date')
        )

    # ── 观点共识与次日验证 ──
    if _should_create('viewpoint_check'):
        op.create_table('viewpoint_check',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='共识所属交易日'),
        sa.Column('period', sa.String(length=16), nullable=False),
        sa.Column('target_date', sa.Date(), nullable=True, comment='用来检验的交易日'),
        sa.Column('bull_samples', sa.Integer(), nullable=False, comment='看多个股样本数'),
        sa.Column('bear_samples', sa.Integer(), nullable=False, comment='看空个股样本数'),
        sa.Column('bull_hit_rate', sa.Numeric(precision=6, scale=2), nullable=True, comment='看多个股中次日上涨的占比%'),
        sa.Column('bear_hit_rate', sa.Numeric(precision=6, scale=2), nullable=True, comment='看空个股中次日下跌的占比%'),
        sa.Column('baseline_up_ratio', sa.Numeric(precision=6, scale=2), nullable=True, comment='同日全市场上涨个股占比%'),
        sa.Column('market_median', sa.Numeric(precision=10, scale=4), nullable=True, comment='同日全市场涨幅中位数%'),
        sa.Column('stocks', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='个股明细：提及次数、情绪分布、次日涨跌'),
        sa.Column('note', sa.Text(), nullable=True, comment='样本量等说明'),
        sa.Column('checked_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trade_date', 'period', name='uq_viewpoint_check')
        )
    if _should_create_index('viewpoint_check', 'ix_viewpoint_check_trade_date'):
        op.create_index(op.f('ix_viewpoint_check_trade_date'), 'viewpoint_check', ['trade_date'], unique=False)
    if _should_create('viewpoint_consensus'):
        op.create_table('viewpoint_consensus',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False, comment='所属交易日'),
        sa.Column('period', sa.String(length=16), nullable=False, comment='pre_market 盘前 / post_market 盘后'),
        sa.Column('window_start', sa.DateTime(), nullable=False, comment='窗口起点（北京时间）'),
        sa.Column('window_end', sa.DateTime(), nullable=False, comment='窗口终点（北京时间）'),
        sa.Column('total', sa.Integer(), nullable=False, comment='窗口内已分析的内容条数'),
        sa.Column('related', sa.Integer(), nullable=False, comment='其中与市场相关的条数'),
        sa.Column('by_source', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='各来源条数与情绪分布'),
        sa.Column('sentiment', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='positive / negative / neutral 条数'),
        sa.Column('stocks', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='被提及的个股及情绪分布'),
        sa.Column('themes', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='被提到的板块 / 题材 / 关键词'),
        sa.Column('top_posts', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='互动量最高的若干条内容'),
        sa.Column('summary', sa.Text(), nullable=True, comment='一段话的共识摘要'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trade_date', 'period', name='uq_viewpoint_consensus')
        )
    if _should_create_index('viewpoint_consensus', 'ix_viewpoint_consensus_trade_date'):
        op.create_index(op.f('ix_viewpoint_consensus_trade_date'), 'viewpoint_consensus', ['trade_date'], unique=False)

    # ── 监控池、规则、触发事件、通知记录、持仓巡检快照 ──
    if _should_create('inspection_snapshot'):
        op.create_table('inspection_snapshot',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('profile', sa.String(length=16), nullable=False, comment='aggressive/balanced/steady'),
        sa.Column('fingerprint', sa.String(length=64), nullable=False, comment='持仓与风格的指纹，持仓变了算另一份'),
        sa.Column('holdings', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='逐只持仓的明细'),
        sa.Column('metrics', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='仓位、集中度、相关性等指标'),
        sa.Column('scores', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='四维评分与总分'),
        sa.Column('warnings', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='触发的问题说明'),
        sa.Column('notes', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='口径与估算说明'),
        sa.Column('skipped', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='未计入的持仓及原因'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trade_date', 'fingerprint', name='uq_inspection_snapshot')
        )
    if _should_create_index('inspection_snapshot', 'ix_inspection_snapshot_trade_date'):
        op.create_index(op.f('ix_inspection_snapshot_trade_date'), 'inspection_snapshot', ['trade_date'], unique=False)
    if _should_create('monitor_event'):
        op.create_table('monitor_event',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('rule_id', sa.BigInteger(), nullable=False, comment='关联规则 ID'),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False),
        sa.Column('name', sa.String(length=64), nullable=True),
        sa.Column('signal', sa.String(length=32), nullable=False),
        sa.Column('level', sa.String(length=16), nullable=False),
        sa.Column('title', sa.String(length=256), nullable=False),
        sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='触发时的取值'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('rule_id', 'trade_date', 'ts_code', name='uq_monitor_event')
        )
    if _should_create_index('monitor_event', 'ix_monitor_event_trade_date'):
        op.create_index(op.f('ix_monitor_event_trade_date'), 'monitor_event', ['trade_date'], unique=False)
    if _should_create('monitor_item'):
        op.create_table('monitor_item',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ts_code', sa.String(length=16), nullable=False, comment='TS代码'),
        sa.Column('name', sa.String(length=64), nullable=True, comment='股票名称'),
        sa.Column('kind', sa.String(length=16), nullable=False, comment='watch 自选 / position 持仓'),
        sa.Column('cost_price', sa.Numeric(precision=12, scale=4), nullable=True, comment='持仓成本价'),
        sa.Column('shares', sa.Integer(), nullable=True, comment='持仓股数'),
        sa.Column('note', sa.String(length=255), nullable=True, comment='备注'),
        sa.Column('enabled', sa.Boolean(), nullable=False, comment='是否参与评估'),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ts_code', name='uq_monitor_item_code')
        )
    if _should_create('monitor_rule'):
        op.create_table('monitor_rule',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=128), nullable=False, comment='规则名称'),
        sa.Column('signal', sa.String(length=32), nullable=False, comment='信号 key，见 monitor_engine.SIGNALS / THRESHOLD_RULES'),
        sa.Column('ts_code', sa.String(length=16), nullable=True, comment='作用的标的，为空表示整个监控池'),
        sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='阈值参数，如 {"value": 5}'),
        sa.Column('level', sa.String(length=16), nullable=False, comment='info/warning/critical'),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('notify', sa.Boolean(), nullable=False, comment='触发时是否进入通知摘要'),
        sa.Column('cooldown_days', sa.Integer(), nullable=False, comment='触发后多少个自然日内不重复提醒，0 或 1 表示每个交易日都可触发'),
        sa.Column('last_fired_date', sa.Date(), nullable=True, comment='最近一次触发的交易日'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create('notify_log'):
        op.create_table('notify_log',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('event_type', sa.String(length=32), nullable=False, comment='brief_pre/brief_post/emotion_phase/monitor_digest/inspection/test'),
        sa.Column('event_key', sa.String(length=96), nullable=True, comment='幂等键，如 brief_pre:2026-12-04'),
        sa.Column('channel', sa.String(length=16), nullable=False, comment='feishu/dingtalk'),
        sa.Column('title', sa.String(length=256), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False, comment='sent/failed/skipped'),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
        )
    if _should_create_index('notify_log', 'ix_notify_log_event_type'):
        op.create_index(op.f('ix_notify_log_event_type'), 'notify_log', ['event_type'], unique=False)


def downgrade() -> None:
    # 没有外键，顺序无关；按建表的倒序删
    for name in reversed(NEW_TABLES):
        if _should_drop(name):
            op.drop_table(name)
