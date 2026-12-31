import asyncio
import sys
from pathlib import Path

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

# Windows 上 ProactorEventLoop 关闭后 _proactor=None，asyncpg 写操作触发
# AttributeError: 'NoneType' object has no attribute 'send'
# 切换为 SelectorEventLoop 彻底规避此问题。
if sys.platform.startswith('win'):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

celery_app = Celery(
    "taianquant",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.sync_tasks", "app.tasks.analysis_task",
        "app.tasks.institution_tasks", "app.tasks.news_tasks",
        "app.tasks.short_term_tasks",
        "app.tasks.viewpoint_tasks",
        "app.tasks.monitor_tasks",
    ],
)

runtime_dir = Path(__file__).resolve().parents[2] / "runtime"
runtime_dir.mkdir(exist_ok=True)

celery_app.conf.update(
    beat_schedule_filename=str(runtime_dir / "celerybeat-schedule"),
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    result_expires=86400,
    broker_connection_retry_on_startup=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=600,
    task_time_limit=900,
)

# macOS 和 Windows 使用 solo，避免 spawn 子进程未初始化 Celery 任务执行上下文。
if sys.platform == "darwin" or sys.platform.startswith("win"):
    celery_app.conf.worker_pool = "solo"

celery_app.conf.task_queues = {
    "history_sync": {"exchange": "history_sync", "routing_key": "history_sync"},
    "realtime_feed": {"exchange": "realtime_feed", "routing_key": "realtime_feed"},
    "news_crawl": {"exchange": "news_crawl", "routing_key": "news_crawl"},
    "model_inference": {"exchange": "model_inference", "routing_key": "model_inference"},
}

celery_app.conf.task_default_queue = "history_sync"

# 定时任务
celery_app.conf.beat_schedule = {
    "sync-stock-basic-weekly": {
        "task": "app.tasks.sync_tasks.task_sync_stock_basic",
        "schedule": crontab(hour=8, minute=0, day_of_week="monday"),
        "options": {"queue": "history_sync"},
    },
    "sync-daily-after-close": {
        "task": "app.tasks.sync_tasks.task_sync_daily_all",
        "schedule": crontab(hour=17, minute=0, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "compute-indicators-daily": {
        "task": "app.tasks.sync_tasks.task_compute_indicators_batch",
        "schedule": crontab(hour=17, minute=30, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "sync-daily-basic-after-close": {
        "task": "app.tasks.sync_tasks.task_sync_daily_basic",
        "schedule": crontab(hour=17, minute=15, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "sync-financial-reports-quarterly": {
        "task": "app.tasks.sync_tasks.task_sync_financial_reports",
        "schedule": crontab(hour=8, minute=0, day_of_month="1", month_of_year="1,4,7,10"),
        "options": {"queue": "history_sync"},
    },
    "sync-index-daily-after-close": {
        "task": "app.tasks.sync_tasks.task_sync_index_daily",
        "schedule": crontab(hour=17, minute=30, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 盘中/收盘 5m 分钟线入库 StockMinute 并推进活跃 5m 模拟盘净值
    "sync-paper-minute-bars-intraday": {
        "task": "app.tasks.sync_tasks.task_sync_paper_minutes",
        "schedule": crontab(minute="*/10", hour="9-15", day_of_week="1-5"),
        "options": {"queue": "realtime_feed"},
    },
    # 注：sync-northbound-daily（A股北向每日持股明细）因监管已停止披露，已从定时调度移除，
    #     改由下方 sync-hsgt-flow-daily（沪深港通资金流向）替代。
    # 沪深港通资金流向（Tushare）——东财不可达时的替补口径，回看 15 天 upsert 自动补漏
    "sync-hsgt-flow-daily": {
        "task": "app.tasks.institution_tasks.task_sync_hsgt_flow",
        "schedule": crontab(hour=18, minute=10, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "sync-institution-holdings-quarterly": {
        "task": "app.tasks.institution_tasks.task_sync_institution_holdings",
        "schedule": crontab(hour=9, minute=0, day_of_month="20", month_of_year="1,4,7,10"),
        "options": {"queue": "history_sync"},
    },
    # 宽基/行业 ETF 每日份额与代理净申赎
    "sync-etf-daily-share": {
        "task": "app.tasks.institution_tasks.task_sync_etf_daily_share",
        "schedule": crontab(hour=18, minute=25, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 巨潮资讯核心宽基 ETF 定期报告前十大持有人（每周检查披露）
    "sync-etf-holders-weekly": {
        "task": "app.tasks.institution_tasks.task_sync_etf_holders_cninfo",
        "schedule": crontab(hour=7, minute=45, day_of_week="sunday"),
        "options": {"queue": "news_crawl"},
    },
    "sync-cctv-news-daily": {
        "task": "app.tasks.news_tasks.task_sync_cctv_news",
        "schedule": crontab(hour=19, minute=45),   # 新闻联播播完后
        "options": {"queue": "news_crawl"},
    },
    "scan-x-watch-users": {
        "task": "app.tasks.news_tasks.task_scan_x_watch_users",
        "schedule": crontab(minute="*/30", hour="8-23", day_of_week="1-5"),  # 工作日 8-23 点每30分钟
        "options": {"queue": "news_crawl"},
    },
    # ── 短线数据 ──────────────────────────────────────────────────
    # 以下任务虽然按周一至周五触发，但内部都会先查交易日历，节假日自动跳过
    "sync-trade-calendar-weekly": {
        "task": "app.tasks.short_term_tasks.task_sync_trade_calendar",
        "schedule": crontab(hour=7, minute=30, day_of_week="monday"),
        "options": {"queue": "history_sync"},
    },
    "sync-limit-daily": {
        "task": "app.tasks.short_term_tasks.task_sync_limit_daily",
        "schedule": crontab(hour=18, minute=20, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "sync-top-list-daily": {
        "task": "app.tasks.short_term_tasks.task_sync_top_list_daily",
        "schedule": crontab(hour=18, minute=35, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "sync-theme-daily": {
        "task": "app.tasks.short_term_tasks.task_sync_theme_daily",
        "schedule": crontab(hour=18, minute=50, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 情绪快照依赖当日全市场日线（17:00）、涨跌停池（18:20）、龙虎榜（18:35），排在其后
    "compute-market-emotion-daily": {
        "task": "app.tasks.short_term_tasks.task_compute_market_emotion",
        "schedule": crontab(hour=19, minute=10, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 观点共识：盘前在开盘前汇总隔夜内容；盘后排在新闻联播同步（19:45）之后
    "viewpoint-consensus-pre-market": {
        "task": "app.tasks.viewpoint_tasks.task_build_viewpoint_consensus",
        "schedule": crontab(hour=8, minute=40, day_of_week="1-5"),
        "args": ("pre_market",),
        "options": {"queue": "history_sync"},
    },
    "viewpoint-consensus-post-market": {
        "task": "app.tasks.viewpoint_tasks.task_build_viewpoint_consensus",
        "schedule": crontab(hour=20, minute=0, day_of_week="1-5"),
        "args": ("post_market",),
        "options": {"queue": "history_sync"},
    },
    # 次日验证：当日行情 17:00 入库、盘后共识 20:00 生成之后
    "verify-viewpoints-daily": {
        "task": "app.tasks.viewpoint_tasks.task_verify_viewpoints",
        "schedule": crontab(hour=20, minute=20, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 收盘评估依赖情绪快照（19:10）；巡检排在评估之后
    "monitor-daily": {
        "task": "app.tasks.monitor_tasks.task_monitor_daily",
        "schedule": crontab(hour=19, minute=30, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    "portfolio-inspection-daily": {
        "task": "app.tasks.monitor_tasks.task_portfolio_inspection",
        "schedule": crontab(hour=19, minute=45, day_of_week="1-5"),
        "options": {"queue": "history_sync"},
    },
    # 简报推送：盘前在盘前共识（08:40）之后；盘后在盘后共识（20:00）与次日验证（20:20）之后
    "notify-brief-pre-market": {
        "task": "app.tasks.monitor_tasks.task_notify_brief",
        "schedule": crontab(hour=8, minute=45, day_of_week="1-5"),
        "args": ("pre_market",),
        "options": {"queue": "history_sync"},
    },
    "notify-brief-post-market": {
        "task": "app.tasks.monitor_tasks.task_notify_brief",
        "schedule": crontab(hour=20, minute=30, day_of_week="1-5"),
        "args": ("post_market",),
        "options": {"queue": "history_sync"},
    },
    "sync-trader-directory-monthly": {
        "task": "app.tasks.short_term_tasks.task_sync_trader_directory",
        "schedule": crontab(hour=6, minute=0, day_of_month=1),
        "options": {"queue": "history_sync"},
    },
}
