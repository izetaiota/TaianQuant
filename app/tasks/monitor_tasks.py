"""收盘后监控评估、简报推送与持仓巡检的 Celery 任务

顺序对应盘后的数据链路：17:00 日线 → 18:20 涨跌停池 → 18:35 龙虎榜 → 19:10 情绪快照 → 19:30 收盘评估 → 19:45 持仓巡检。
盘前简报在 08:40 的盘前共识之后推送（08:45），盘后简报在盘后共识与次日验证之后推送（20:30）；
推送前都会重算一次共识，把这段时间内新分析完的内容算进来。
"""
from app.tasks.celery_app import celery_app
from app.tasks.short_term_tasks import _run_with_log, _skipped
from app.tasks.viewpoint_tasks import _target_day


@celery_app.task(
    name="app.tasks.monitor_tasks.task_monitor_daily",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_monitor_daily(self, trade_date: str | None = None):
    """收盘后评估监控池：匹配规则、落事件、发摘要，并提醒情绪阶段切换（默认评估最近一个已收盘的交易日）。"""
    from collections import Counter

    from app.services.monitor_engine import run_daily
    from app.services.tushare_service import TushareService

    async def work(db):
        day = await TushareService().resolve_trade_date(db, trade_date)
        if day is None:
            return _skipped("交易日历不可用")
        result = await run_daily(db, day)
        if result.get("skipped"):
            return _skipped(result["skipped"])
        grades = dict(Counter(f["grade"] for f in result["findings"]))
        sent = sum(1 for n in result["notifications"] if n["status"] == "sent")
        return {
            "status": "success", "trade_date": str(day), "records": len(result["findings"]),
            "grades": grades, "events": len(result["events"]), "phase_change": result["phase_change"],
            "notifications": result["notifications"],
            "message": f"{day} 评估 {len(result['findings'])} 只：" + "、".join(f"{k} {v}" for k, v in grades.items())
                       + f"；规则触发 {len(result['events'])} 条；通知发出 {sent} 条",
        }

    return _run_with_log("monitor_daily", self, work)


@celery_app.task(
    name="app.tasks.monitor_tasks.task_notify_brief",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_notify_brief(self, period: str = "pre_market", trade_date: str | None = None):
    """把盘前 / 盘后简报推到飞书 / 钉钉（默认今天，非交易日跳过）。"""
    from datetime import datetime

    from app.services.notify_service import dispatch
    from app.services.viewpoint_service import PERIODS, PERIOD_LABELS, build_and_save, build_brief, consensus_window

    async def work(db):
        day, skip = await _target_day(db, trade_date)
        if skip:
            return _skipped(skip)
        if period not in PERIODS:
            raise ValueError(f"未知的时段：{period}，可选 {PERIODS}")
        # 推送前重算一次共识：20:00 那次可能赶不上还没分析完的新闻联播，这里把窗口内已分析的都算进来
        start, end = consensus_window(period, day)
        if datetime.now() > start:
            await build_and_save(db, day, period, start, min(end, datetime.now()))
        brief = await build_brief(db, day, period)
        event = "brief_pre" if period == "pre_market" else "brief_post"
        label = PERIOD_LABELS[period]
        results = await dispatch(db, event, f"{label}简报 {day:%m-%d}", brief["text"], event_key=f"{event}:{day}")
        sent = [r for r in results if r["status"] == "sent"]
        reason = next((r["error"] for r in results if r["status"] != "sent"), "未知原因")
        return {
            "status": "success", "trade_date": str(day), "period": period, "records": len(sent),
            "notifications": results,
            "message": f"{day} {label}简报已推送 {len(sent)} 个渠道" if sent else f"{day} {label}简报未推送：{reason}",
        }

    return _run_with_log(f"notify_brief:{period}", self, work)


@celery_app.task(
    name="app.tasks.monitor_tasks.task_portfolio_inspection",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="history_sync",
)
def task_portfolio_inspection(self, trade_date: str | None = None):
    """给监控池里的持仓做一次巡检并留快照（默认最近一个已收盘的交易日）；有持仓才推送。"""
    from app.services.inspection_service import inspect, save_snapshot
    from app.services.notify_service import dispatch
    from app.services.tushare_service import TushareService

    async def work(db):
        day = await TushareService().resolve_trade_date(db, trade_date)
        if day is None:
            return _skipped("交易日历不可用")
        result = await inspect(db, day)
        if result["metrics"]["holdings"] == 0:
            return _skipped("监控池里没有填了股数的持仓")
        await save_snapshot(db, result)
        notifications = await dispatch(db, "inspection", f"持仓巡检 {day}", result["text"],
                                       event_key=f"inspection:{day}:{result['fingerprint']}")
        sent = sum(1 for n in notifications if n["status"] == "sent")
        return {
            "status": "success", "trade_date": str(day), "records": 1,
            "total_score": result["scores"]["total"], "scores": result["scores"], "warnings": result["warnings"],
            "notifications": notifications,
            "message": f"{day} 巡检 {result['metrics']['holdings']} 只持仓，总分 {result['scores']['total']}；通知发出 {sent} 条",
        }

    return _run_with_log("portfolio_inspection", self, work)
