"""抖音视频采集与分析模型"""
from datetime import date, datetime

from sqlalchemy import (
    BigInteger, Date, DateTime, Integer, String, Text, UniqueConstraint,
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DouyinVideo(Base):
    """抖音视频 — 元数据 + 文案 + AI 分析结果"""

    __tablename__ = "douyin_video"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True, comment="抖音视频ID")
    url: Mapped[str] = mapped_column(String(512), nullable=False, comment="原始链接")
    share_url: Mapped[str | None] = mapped_column(String(512), comment="分享链接")

    # 视频元数据
    title: Mapped[str | None] = mapped_column(String(512), comment="视频标题")
    desc: Mapped[str | None] = mapped_column(Text, comment="视频描述/文案")
    author: Mapped[str | None] = mapped_column(String(128), comment="作者昵称")
    author_id: Mapped[str | None] = mapped_column(String(64), index=True, comment="作者UID")
    cover_url: Mapped[str | None] = mapped_column(String(1024), comment="封面图URL")
    duration: Mapped[int | None] = mapped_column(Integer, comment="视频时长(秒)")
    play_count: Mapped[int | None] = mapped_column(BigInteger, comment="播放量")
    like_count: Mapped[int | None] = mapped_column(BigInteger, comment="点赞数")
    comment_count: Mapped[int | None] = mapped_column(BigInteger, comment="评论数")
    share_count: Mapped[int | None] = mapped_column(BigInteger, comment="分享数")
    publish_time: Mapped[datetime | None] = mapped_column(DateTime, comment="发布时间")

    # ASR 与 AI 分析
    transcript: Mapped[str | None] = mapped_column(Text, comment="ASR语音转写文本")
    analysis: Mapped[dict | None] = mapped_column(JSONB, comment="豆包AI分析结果(JSON)")

    # 状态
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending",
        comment="pending/fetching/transcribing/analyzing/done/failed",
    )
    error_msg: Mapped[str | None] = mapped_column(Text, comment="错误信息")
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual",
        comment="manual/extension/auto_scan",
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CctvNewsItem(Base):
    """新闻联播 — 按「条」存储的细粒度记录 + AI 分析结果。

    每天的新闻联播会被拆成多条（seq 从 1 开始），每条独立存储与分析，
    便于按条检索、关联个股/板块。唯一约束 (news_date, seq) 天然去重。
    """

    __tablename__ = "cctv_news_item"
    __table_args__ = (
        UniqueConstraint("news_date", "seq", name="uq_cctv_news_item"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    news_date: Mapped[date] = mapped_column(Date, nullable=False, index=True, comment="联播日期")
    seq: Mapped[int] = mapped_column(Integer, nullable=False, comment="当日条目序号(从1开始)")

    title: Mapped[str | None] = mapped_column(String(512), comment="条目标题")
    content: Mapped[str | None] = mapped_column(Text, comment="条目正文")

    # 取数来源：tushare / akshare
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="tushare", comment="数据源")

    # AI 分析结果（政策/受益板块/情绪等），由可配置大模型生成
    analysis: Mapped[dict | None] = mapped_column(JSONB, comment="AI分析结果(JSON)")

    # 状态机：pending(待分析)/analyzing/done/failed
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending",
        comment="pending/analyzing/done/failed",
    )
    error_msg: Mapped[str | None] = mapped_column(Text, comment="分析错误信息")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DouyinWatchUser(Base):
    """关注的抖音用户 — 用于自动监控"""

    __tablename__ = "douyin_watch_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="抖音用户UID")
    nickname: Mapped[str | None] = mapped_column(String(128), comment="昵称")
    homepage_url: Mapped[str | None] = mapped_column(String(512), comment="主页链接")
    is_active: Mapped[bool] = mapped_column(default=True, comment="是否启用监控")
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime, comment="上次扫描时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class XWatchUser(Base):
    """关注的 X（推特）博主 — 用于自动监控拉取"""

    __tablename__ = "x_watch_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    screen_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True, comment="X用户名(@后面的handle)")
    user_id: Mapped[str | None] = mapped_column(String(64), index=True, comment="X数字用户ID")
    display_name: Mapped[str | None] = mapped_column(String(128), comment="显示昵称")
    avatar_url: Mapped[str | None] = mapped_column(String(1024), comment="头像URL")
    is_active: Mapped[bool] = mapped_column(default=True, comment="是否启用监控")
    last_tweet_id: Mapped[str | None] = mapped_column(String(64), comment="已拉取的最新推文ID(增量游标)")
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime, comment="上次扫描时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class XPost(Base):
    """X（推特）推文 — 按条存储 + AI 分析（美股→A股映射）"""

    __tablename__ = "x_post"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tweet_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True, comment="推文ID")
    screen_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="作者用户名")
    author_name: Mapped[str | None] = mapped_column(String(128), comment="作者昵称")

    content: Mapped[str | None] = mapped_column(Text, comment="推文正文")
    lang: Mapped[str | None] = mapped_column(String(16), comment="语言")
    media: Mapped[dict | None] = mapped_column(JSONB, comment="图片/视频等媒体信息(JSON)")
    url: Mapped[str | None] = mapped_column(String(512), comment="推文原始链接")

    like_count: Mapped[int | None] = mapped_column(BigInteger, comment="点赞数")
    retweet_count: Mapped[int | None] = mapped_column(BigInteger, comment="转发数")
    reply_count: Mapped[int | None] = mapped_column(BigInteger, comment="回复数")
    view_count: Mapped[int | None] = mapped_column(BigInteger, comment="浏览量")
    tweet_time: Mapped[datetime | None] = mapped_column(DateTime, index=True, comment="发布时间")

    # AI 分析结果（是否A股相关/关联板块个股/美股→A股映射/情绪等）
    analysis: Mapped[dict | None] = mapped_column(JSONB, comment="AI分析结果(JSON)")

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending",
        comment="pending/analyzing/done/failed",
    )
    error_msg: Mapped[str | None] = mapped_column(Text, comment="分析错误信息")
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="auto_scan",
        comment="auto_scan/manual",
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
