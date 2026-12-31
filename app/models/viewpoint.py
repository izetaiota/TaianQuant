"""观点共识与次日验证 — 把某个时间窗口内的舆情汇总落库，再用实际走势检验

共识是统计结果，不是投资建议；验证记录是对「这批声音有没有参考价值」的客观留痕。
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ViewpointConsensus(Base):
    """观点共识 — 一个时间窗口一条（盘前 / 盘后各一条）

    stocks / themes / top_posts 保存汇总用的全部明细，接口与验证都从这里取，不需要重新扫舆情表。
    """

    __tablename__ = "viewpoint_consensus"
    __table_args__ = (UniqueConstraint("trade_date", "period", name="uq_viewpoint_consensus"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="所属交易日")
    period: Mapped[str] = mapped_column(String(16), nullable=False, comment="pre_market 盘前 / post_market 盘后")
    window_start: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="窗口起点（北京时间）")
    window_end: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="窗口终点（北京时间）")
    total: Mapped[int] = mapped_column(Integer, default=0, comment="窗口内已分析的内容条数")
    related: Mapped[int] = mapped_column(Integer, default=0, comment="其中与市场相关的条数")
    by_source: Mapped[dict | None] = mapped_column(JSONB, comment="各来源条数与情绪分布")
    sentiment: Mapped[dict | None] = mapped_column(JSONB, comment="positive / negative / neutral 条数")
    stocks: Mapped[list | None] = mapped_column(JSONB, comment="被提及的个股及情绪分布")
    themes: Mapped[list | None] = mapped_column(JSONB, comment="被提到的板块 / 题材 / 关键词")
    top_posts: Mapped[list | None] = mapped_column(JSONB, comment="互动量最高的若干条内容")
    summary: Mapped[str | None] = mapped_column(Text, comment="一段话的共识摘要")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ViewpointCheck(Base):
    """次日验证 — 用目标交易日的实际涨跌检验共识里的看多、看空个股"""

    __tablename__ = "viewpoint_check"
    __table_args__ = (UniqueConstraint("trade_date", "period", name="uq_viewpoint_check"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="共识所属交易日")
    period: Mapped[str] = mapped_column(String(16), nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, comment="用来检验的交易日")
    bull_samples: Mapped[int] = mapped_column(Integer, default=0, comment="看多个股样本数")
    bear_samples: Mapped[int] = mapped_column(Integer, default=0, comment="看空个股样本数")
    bull_hit_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="看多个股中次日上涨的占比%")
    bear_hit_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="看空个股中次日下跌的占比%")
    baseline_up_ratio: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), comment="同日全市场上涨个股占比%")
    market_median: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), comment="同日全市场涨幅中位数%")
    stocks: Mapped[list | None] = mapped_column(JSONB, comment="个股明细：提及次数、情绪分布、次日涨跌")
    note: Mapped[str | None] = mapped_column(Text, comment="样本量等说明")
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
