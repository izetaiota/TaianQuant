import asyncio
import logging
import traceback
from datetime import date, datetime

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run(coro):
    """在 Celery worker（同步）中运行 async 函数。
    每个 task 通过 task_session() 持有独立的 engine，在 asyncio.run()
    关闭事件循环之前已完成 dispose，不留任何 asyncpg 连接，
    彻底避免 Windows ProactorEventLoop _proactor=None 问题。
    """
    return asyncio.run(coro)


def _retry_or_abort(task, exc: Exception, *, context: str) -> dict:
    """对 Tushare 异常分类处理：权限/Token 类直接中止，限流/未出数指数退避重试，瞬态异常常规重试。"""
    from app.services.tushare_service import DataNotReadyError, classify_tushare_error

    if isinstance(exc, DataNotReadyError):
        countdown = min(900, 180 * (2 ** task.request.retries))
        logger.warning("[%s] 上游暂未出数，%ss 后重试: %s", context, countdown, exc)
        raise task.retry(exc=exc, countdown=countdown)

    kind = classify_tushare_error(exc)
    if kind == "auth":
        logger.error("[%s] Tushare 权限/Token 错误，中止无意义重试: %s", context, exc)
        return {"status": "failed", "reason": "non_retriable:auth", "error": str(exc)}
    if kind == "rate_limit":
        countdown = min(600, 90 * (2 ** task.request.retries))
        logger.warning("[%s] 触发 Tushare 频控，%ss 后指数退避重试: %s", context, countdown, exc)
        raise task.retry(exc=exc, countdown=countdown)
    raise task.retry(exc=exc)


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_index_daily",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="history_sync",
)
def task_sync_index_daily(self, trade_date: str | None = None):
    """同步指数日线行情并落库（工作日 17:30）"""
    from app.core.database import task_session
    from app.services.tushare_service import TushareService

    async def _inner():
        svc = TushareService()
        started_at = datetime.utcnow()
        async with task_session() as db:
            try:
                count = await svc.sync_index_daily(db, trade_date)
                await svc.write_sync_log(
                    db, "sync_index_daily", "success",
                    records=count, started_at=started_at,
                )
                return {"status": "success", "records": count}
            except Exception as exc:
                await db.rollback()
                await svc.write_sync_log(
                    db, "sync_index_daily", "failed",
                    message=str(exc),
                    error_detail=traceback.format_exc(),
                    retry_count=self.request.retries,
                    started_at=started_at,
                )
                return _retry_or_abort(self, exc, context="sync_index_daily")

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_stock_basic",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="history_sync",
)
def task_sync_stock_basic(self):
    """同步股票基本信息（每周一 08:00）"""
    from app.core.database import task_session
    from app.services.cache_service import distributed_task_lock
    from app.services.tushare_service import TushareService

    async def _inner():
        async with distributed_task_lock("sync_stock_basic", ttl_seconds=600) as acquired:
            if not acquired:
                logger.info("[sync_stock_basic] 已有同类任务运行中，跳过本次触发")
                return {"status": "skipped", "reason": "already_running"}
            svc = TushareService()
            started_at = datetime.utcnow()
            async with task_session() as db:
                try:
                    count = await svc.sync_stock_basic(db)
                    await svc.write_sync_log(
                        db, "sync_stock_basic", "success",
                        records=count, started_at=started_at,
                    )
                    return {"status": "success", "records": count}
                except Exception as exc:
                    await db.rollback()
                    await svc.write_sync_log(
                        db, "sync_stock_basic", "failed",
                        message=str(exc),
                        error_detail=traceback.format_exc(),
                        retry_count=self.request.retries,
                        started_at=started_at,
                    )
                    return _retry_or_abort(self, exc, context="sync_stock_basic")

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_daily_all",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_daily_all(self, trade_date: str | None = None):
    """同步全市场当日日线行情（工作日 17:00）"""
    from app.core.database import task_session
    from app.services.cache_service import distributed_task_lock
    from app.services.tushare_service import DataNotReadyError, TushareService

    async def _inner():
        lock_key = f"sync_daily_all:{trade_date or 'latest'}"
        async with distributed_task_lock(lock_key, ttl_seconds=900) as acquired:
            if not acquired:
                logger.info("[%s] 已有同类任务运行中，跳过本次触发", lock_key)
                return {"status": "skipped", "reason": "already_running", "trade_date": trade_date}
            svc = TushareService()
            started_at = datetime.utcnow()
            async with task_session() as db:
                try:
                    resolved = await svc.resolve_trade_date(db, trade_date)
                    if resolved is None:
                        msg = "跳过：交易日历为空，请先同步交易日历"
                        await svc.write_sync_log(db, "sync_daily_all", "success", records=0, message=msg, started_at=started_at)
                        return {"status": "skipped", "records": 0, "message": msg}
                    is_open = await svc.is_trading_day(db, resolved)
                    if is_open is False:
                        msg = f"跳过：{resolved} 非交易日"
                        await svc.write_sync_log(db, "sync_daily_all", "success", records=0, message=msg, started_at=started_at)
                        return {"status": "skipped", "records": 0, "trade_date": resolved.strftime("%Y%m%d"), "message": msg}

                    _date = resolved.strftime("%Y%m%d")
                    count = await svc.sync_daily(db, trade_date=_date)
                    if count == 0:
                        raise DataNotReadyError(f"Tushare daily 在 {_date} 返回 0 行，上游可能尚未出数")
                    adj_count = 0
                    try:
                        adj_count = await svc.sync_adj_factor(db, trade_date=_date)
                    except Exception as adj_exc:
                        logger.warning("[sync_daily_all] adj_factor 同步失败（非阻塞）: %s", adj_exc)
                    await svc.write_sync_log(
                        db, "sync_daily_all", "success",
                        records=count, message=f"{_date} 日线 {count} 条 / 复权因子 {adj_count} 条", started_at=started_at,
                    )
                    return {"status": "success", "records": count, "adj_records": adj_count, "trade_date": _date}
                except Exception as exc:
                    await db.rollback()
                    await svc.write_sync_log(
                        db, "sync_daily_all", "failed",
                        message=str(exc),
                        error_detail=traceback.format_exc(),
                        retry_count=self.request.retries,
                        started_at=started_at,
                    )
                    return _retry_or_abort(self, exc, context=lock_key)

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_daily_single",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="history_sync",
)
def task_sync_daily_single(
    self,
    ts_code: str,
    start_date: str | None = None,
    end_date: str | None = None,
):
    """同步单只股票历史日线（手动触发）"""
    from app.core.database import task_session
    from app.services.tushare_service import TushareService

    async def _inner():
        svc = TushareService()
        started_at = datetime.utcnow()
        async with task_session() as db:
            try:
                count = await svc.sync_daily(
                    db,
                    ts_code=ts_code,
                    start_date=start_date,
                    end_date=end_date,
                )
                adj_count = 0
                try:
                    adj_count = await svc.sync_adj_factor(
                        db, ts_code=ts_code, start_date=start_date, end_date=end_date,
                    )
                except Exception as adj_exc:
                    logger.warning("[sync_daily:%s] adj_factor 同步失败（非阻塞）: %s", ts_code, adj_exc)
                await svc.write_sync_log(
                    db, f"sync_daily:{ts_code}", "success",
                    records=count, message=f"日线 {count} 条 / 复权因子 {adj_count} 条", started_at=started_at,
                )
                return {"status": "success", "ts_code": ts_code, "records": count, "adj_records": adj_count}
            except Exception as exc:
                await db.rollback()
                await svc.write_sync_log(
                    db, f"sync_daily:{ts_code}", "failed",
                    message=str(exc), started_at=started_at,
                )
                return _retry_or_abort(self, exc, context=f"sync_daily:{ts_code}")

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_compute_indicators",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="history_sync",
)
def task_compute_indicators(self, ts_code: str, limit: int = 500):
    """计算单只股票技术指标并写入 stock_indicator"""
    from app.core.database import task_session
    from app.services.indicator_service import IndicatorService
    from app.services.tushare_service import TushareService

    async def _inner():
        svc = IndicatorService()
        tushare_svc = TushareService()
        started_at = datetime.utcnow()
        async with task_session() as db:
            try:
                count = await svc.compute_and_save(db, ts_code, limit=limit)
                await tushare_svc.write_sync_log(
                    db, f"compute_indicators:{ts_code}", "success",
                    records=count, started_at=started_at,
                )
                return {"status": "success", "ts_code": ts_code, "computed": count}
            except Exception as exc:
                await db.rollback()
                await tushare_svc.write_sync_log(
                    db, f"compute_indicators:{ts_code}", "failed",
                    message=str(exc),
                    error_detail=traceback.format_exc(),
                    retry_count=self.request.retries,
                    started_at=started_at,
                )
                raise self.retry(exc=exc)

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_compute_indicators_batch",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    queue="history_sync",
)
def task_compute_indicators_batch(self, ts_codes: list[str] | None = None, limit: int = 500):
    """批量计算技术指标（全市场或指定列表）"""
    from app.core.database import task_session
    from app.models.market import StockBasic
    from app.services.cache_service import distributed_task_lock
    from app.services.indicator_service import IndicatorService
    from app.services.tushare_service import TushareService
    from sqlalchemy import select

    async def _inner():
        async with distributed_task_lock("compute_indicators_batch", ttl_seconds=1800) as acquired:
            if not acquired:
                logger.info("[compute_indicators_batch] 已有同类任务运行中，跳过本次触发")
                return {"status": "skipped", "reason": "already_running"}
            svc = IndicatorService()
            tushare_svc = TushareService()
            started_at = datetime.utcnow()
            total = 0

            async with task_session() as db:
                if not ts_codes:
                    result = await db.execute(select(StockBasic.ts_code))
                    codes = [row[0] for row in result.fetchall()]
                else:
                    codes = ts_codes

                for code in codes:
                    try:
                        count = await svc.compute_and_save(db, code, limit=limit)
                        total += count
                    except Exception as exc:
                        await db.rollback()
                        logger.warning("[indicator_batch] %s 失败: %s", code, exc)

                await tushare_svc.write_sync_log(
                    db, "compute_indicators_batch", "success",
                    records=total, started_at=started_at,
                )
            return {"status": "success", "total_computed": total, "stocks": len(codes)}

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_daily_basic",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_daily_basic(self, trade_date: str | None = None):
    """同步全市场当日每日指标 PE/PB/市值（工作日 17:15）"""
    from app.core.database import task_session
    from app.services.cache_service import distributed_task_lock
    from app.services.tushare_service import DataNotReadyError, TushareService

    async def _inner():
        lock_key = f"sync_daily_basic:{trade_date or 'latest'}"
        async with distributed_task_lock(lock_key, ttl_seconds=900) as acquired:
            if not acquired:
                logger.info("[%s] 已有同类任务运行中，跳过本次触发", lock_key)
                return {"status": "skipped", "reason": "already_running", "trade_date": trade_date}
            svc = TushareService()
            started_at = datetime.utcnow()
            async with task_session() as db:
                try:
                    resolved = await svc.resolve_trade_date(db, trade_date)
                    if resolved is None:
                        msg = "跳过：交易日历为空，请先同步交易日历"
                        await svc.write_sync_log(db, "sync_daily_basic", "success", records=0, message=msg, started_at=started_at)
                        return {"status": "skipped", "records": 0, "message": msg}
                    is_open = await svc.is_trading_day(db, resolved)
                    if is_open is False:
                        msg = f"跳过：{resolved} 非交易日"
                        await svc.write_sync_log(db, "sync_daily_basic", "success", records=0, message=msg, started_at=started_at)
                        return {"status": "skipped", "records": 0, "trade_date": resolved.strftime("%Y%m%d"), "message": msg}

                    _date = resolved.strftime("%Y%m%d")
                    count = await svc.sync_daily_basic(db, trade_date=_date)
                    if count == 0:
                        raise DataNotReadyError(f"Tushare daily_basic 在 {_date} 返回 0 行，上游可能尚未出数")
                    await svc.write_sync_log(
                        db, "sync_daily_basic", "success",
                        records=count, message=f"{_date} 每日指标 {count} 条", started_at=started_at,
                    )
                    return {"status": "success", "records": count, "trade_date": _date}
                except Exception as exc:
                    await db.rollback()
                    await svc.write_sync_log(
                        db, "sync_daily_basic", "failed",
                        message=str(exc),
                        error_detail=traceback.format_exc(),
                        retry_count=self.request.retries,
                        started_at=started_at,
                    )
                    return _retry_or_abort(self, exc, context="sync_daily_basic")

    return _run(_inner())


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_financial_reports",
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    queue="history_sync",
)
def task_sync_financial_reports(self, period: str | None = None, ts_codes: list[str] | None = None):
    """同步财务数据（利润表 + 资产负债表 + 财务指标 + 现金流量表），全市场优先走 *_vip 批量接口，无权限时降级逐股补缺口。"""
    from app.core.database import task_session
    from app.models.market import IncomeStatement, StockBasic
    from app.services.cache_service import distributed_task_lock
    from app.services.tushare_service import TushareService, classify_tushare_error, latest_disclosed_period
    from sqlalchemy import select

    async def _inner():
        svc = TushareService()
        started_at = datetime.utcnow()
        _period = period or latest_disclosed_period()
        async with distributed_task_lock(f"sync_financial_reports:{_period}", ttl_seconds=1800) as acquired:
            if not acquired:
                logger.info("[sync_financial_reports:%s] 已有同类任务运行中，跳过本次触发", _period)
                return {"status": "skipped", "reason": "already_running", "period": _period}

            income_total = balance_total = fina_total = cash_total = 0
            async with task_session() as db:
                try:
                    if not ts_codes:
                        try:
                            vip_counts = await svc.sync_financial_period_vip(db, _period)
                            total = sum(vip_counts.values())
                            if total == 0:
                                raise RuntimeError(f"报告期 {_period} 全市场财务数据为 0 行，请确认该报告期已披露")
                            await svc.write_sync_log(
                                db, f"sync_financial_reports:{_period}", "success",
                                records=total, started_at=started_at,
                            )
                            return {"status": "success", "period": _period, "mode": "vip", **vip_counts}
                        except Exception as vip_exc:
                            await db.rollback()
                            if classify_tushare_error(vip_exc) != "auth":
                                raise
                            logger.info("[financial_reports] *_vip 接口无权限，降级逐股补全: %s", vip_exc)

                    if not ts_codes:
                        period_dt = datetime.strptime(_period, "%Y%m%d").date()
                        existing = {
                            row[0] for row in (
                                await db.execute(select(IncomeStatement.ts_code).where(IncomeStatement.end_date == period_dt))
                            ).fetchall()
                        }
                        all_codes = [row[0] for row in (await db.execute(select(StockBasic.ts_code))).fetchall()]
                        codes = [c for c in all_codes if c not in existing]
                    else:
                        codes = ts_codes

                    if not ts_codes and not codes:
                        await svc.write_sync_log(
                            db, f"sync_financial_reports:{_period}", "success",
                            records=0, message=f"报告期 {_period} 已完整，无需补全", started_at=started_at,
                        )
                        return {"status": "success", "period": _period, "mode": "up_to_date"}

                    if not codes:
                        raise RuntimeError("股票列表为空，请先同步股票基础信息")

                    import time as _time
                    loop_started = _time.monotonic()
                    budget_hit = False
                    processed = 0
                    for code in codes:
                        if not ts_codes and _time.monotonic() - loop_started >= 480:
                            budget_hit = True
                            break
                        try:
                            income_total += await svc.sync_income(db, code, _period)
                            balance_total += await svc.sync_balance_sheet(db, code, _period)
                            fina_total += await svc.sync_fina_indicator(db, code, period=_period)
                            cash_total += await svc.sync_cashflow(db, code, period=_period)
                            processed += 1
                            await asyncio.sleep(0.25)
                        except Exception as exc:
                            await db.rollback()
                            if classify_tushare_error(exc) == "auth":
                                raise
                            logger.warning("[financial_reports] %s 失败: %s", code, exc)

                    total = income_total + balance_total + fina_total + cash_total
                    if total == 0 and not budget_hit:
                        raise RuntimeError(f"报告期 {_period} 全市场财务数据为 0 行，请确认该报告期已披露")
                    note = (
                        f"分片执行已达单次预算，本轮完成 {processed}/{len(codes)} 只，剩余可在下次运行自动续传"
                        if budget_hit else None
                    )
                    await svc.write_sync_log(
                        db, f"sync_financial_reports:{_period}", "success",
                        records=total, message=note, started_at=started_at,
                    )
                    return {
                        "status": "partial" if budget_hit else "success",
                        "period": _period,
                        "mode": "per_stock",
                        "processed": processed,
                        "pending": max(0, len(codes) - processed),
                        "income_records": income_total,
                        "balance_records": balance_total,
                        "fina_indicator_records": fina_total,
                        "cashflow_records": cash_total,
                    }
                except Exception as exc:
                    await db.rollback()
                    await svc.write_sync_log(
                        db, f"sync_financial_reports:{_period}", "failed",
                        message=str(exc),
                        error_detail=traceback.format_exc(),
                        retry_count=self.request.retries,
                        started_at=started_at,
                    )
                    return _retry_or_abort(self, exc, context=f"sync_financial_reports:{_period}")

    return _run(_inner())


async def _run_trade_date_range_sync(
    task,
    *,
    task_prefix: str,
    start_date: str,
    end_date: str,
    fetch_fn_name: str,
) -> dict:
    """共享区间回补逻辑：只跑开市日、非阻塞休眠、单日异常分类处理。"""
    from datetime import datetime as _dt
    from app.core.database import task_session
    from app.services.cache_service import distributed_task_lock
    from app.services.tushare_service import TushareService, classify_tushare_error

    lock_key = f"{task_prefix}:{start_date}-{end_date}"
    async with distributed_task_lock(lock_key, ttl_seconds=1800) as acquired:
        if not acquired:
            logger.info("[%s] 已有同类区间回补运行中，跳过", lock_key)
            return {"status": "skipped", "reason": "already_running"}

        svc = TushareService()
        sync_fn = getattr(svc, fetch_fn_name)
        started_at = datetime.utcnow()
        total_records = 0
        synced_dates: list[str] = []
        skipped_dates: list[str] = []
        d0 = _dt.strptime(start_date, "%Y%m%d").date()
        d1 = _dt.strptime(end_date, "%Y%m%d").date()

        async with task_session() as db:
            try:
                days = await svc.trading_days_or_weekdays(db, d0, d1)
                for d in days:
                    ds = d.strftime("%Y%m%d")
                    try:
                        cnt = await sync_fn(db, trade_date=ds)
                        if cnt:
                            total_records += cnt
                            synced_dates.append(ds)
                        else:
                            skipped_dates.append(ds)
                    except Exception as exc:
                        await db.rollback()
                        if classify_tushare_error(exc) == "auth":
                            raise
                        logger.warning("[%s] %s 失败: %s", task_prefix, ds, exc)
                        skipped_dates.append(ds)
                    await asyncio.sleep(0.35)

                await svc.write_sync_log(
                    db, f"{task_prefix}:{start_date}-{end_date}", "success",
                    records=total_records, started_at=started_at,
                )
                return {
                    "status": "success",
                    "records": total_records,
                    "synced_dates": synced_dates,
                    "skipped_dates": skipped_dates,
                }
            except Exception as exc:
                await db.rollback()
                await svc.write_sync_log(
                    db, f"{task_prefix}:{start_date}-{end_date}", "failed",
                    message=str(exc),
                    error_detail=traceback.format_exc(),
                    retry_count=task.request.retries,
                    started_at=started_at,
                )
                return _retry_or_abort(task, exc, context=lock_key)


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_daily_basic_range",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_daily_basic_range(self, start_date: str, end_date: str):
    """回补 stock_daily_basic 一段区间（YYYYMMDD~YYYYMMDD，闭区间，按交易日过滤）。"""
    return _run(_run_trade_date_range_sync(
        self,
        task_prefix="sync_daily_basic_range",
        start_date=start_date,
        end_date=end_date,
        fetch_fn_name="sync_daily_basic",
    ))


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_daily_all_range",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="history_sync",
)
def task_sync_daily_all_range(self, start_date: str, end_date: str):
    """回补 stock_daily 一段区间（YYYYMMDD~YYYYMMDD，闭区间，按交易日过滤）。"""
    return _run(_run_trade_date_range_sync(
        self,
        task_prefix="sync_daily_all_range",
        start_date=start_date,
        end_date=end_date,
        fetch_fn_name="sync_daily",
    ))


@celery_app.task(
    name="app.tasks.sync_tasks.task_sync_paper_minutes",
    bind=True,
    max_retries=1,
    queue="realtime_feed",
)
def task_sync_paper_minutes(self, auto_signal: bool = False):
    """定时拉取模拟盘/监控池 A 股 5m 分钟线至 StockMinute 并推进活跃模拟盘结算。"""
    async def _inner():
        from app.core.database import task_session
        from app.services.paper_trading import sync_and_step_active_paper_accounts
        from app.services.tushare_service import TushareService

        async with task_session() as db:
            today = date.today()
            if not await TushareService().is_trading_day(db, today):
                return {"skipped": True, "reason": f"{today} 非交易日"}
            res = await sync_and_step_active_paper_accounts(db, auto_signal=auto_signal)
            return res

    return _run(_inner())
