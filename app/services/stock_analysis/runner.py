"""分析任务执行入口 — 由 Celery task 调用

流程：加载任务 → 按需刷新这只股票的数据 → 构建证据目录 → 并行分析图（三位分析师 → 研究总监，
全程程序校验）→ 把结构化结果、校验记录与证据目录一起落库。
"""
import asyncio
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal

from app.core.database import task_session
from app.services.stock_analysis.config import ANALYST_ORDER, PROGRESS_RANGES
from app.services.stock_analysis.progress import reset_analysts, update_progress

logger = logging.getLogger(__name__)


def _jsonable(value):
    """把落库结果里可能混入的日期、集合、Decimal 转成 JSON 原生类型。

    走到这一步时模型调用已经花掉了，不能因为某个字段序列化失败把整个任务丢掉。
    """
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _fail(task, task_id: str, message: str, *, step: str, progress: int) -> None:
    task.status = "failed"
    task.error_msg = message[:2000]
    task.finished_at = datetime.utcnow()
    update_progress(task_id, status="failed", progress=progress, step=step, message=message)


async def _load_provider_cfg(db, provider_id: str | None, *, role: str | None = None) -> tuple[str, str, str]:
    """从 SystemConfig.LLM_CONFIG 读取某个 provider（或场景路由 fallback）的 (api_key, base_url, model)"""
    try:
        import json as _json

        from app.core.security import decrypt_field
        from app.models.config import SystemConfig
        from sqlalchemy import select

        row = (await db.execute(select(SystemConfig).where(SystemConfig.key == "LLM_CONFIG"))).scalar_one_or_none()
        if row and row.value:
            data = _json.loads(row.value)
            role_models = data.get("roleModels") or {}
            pid = provider_id or (role_models.get(role) if role else None) or data.get("active") or ""
            cfg = (data.get("configs") or {}).get(pid) or {}
            raw_key = cfg.get("apiKey", "")
            return (decrypt_field(raw_key) if raw_key else ""), cfg.get("baseUrl", ""), cfg.get("model", "")
    except Exception as e:
        logger.warning("加载 provider[%s]配置失败: %s", provider_id, e)
    return "", "", ""


async def _count(awaitable, unit: str) -> str:
    return f"{await awaitable} {unit}"


async def _refresh_and_build_evidence(
    db, task_id: str, ts_code: str, stock_name: str, *, depth: str = "standard"
):
    """分析前按需刷新这只股票的数据，然后整理成证据目录。

    每个数据源单独容错：任何一个同步失败都只记为证据缺口，不中断分析。
    """
    from app.services.indicator_service import IndicatorService
    from app.services.stock_analysis.evidence import build_evidence
    from app.services.tushare_service import TushareService

    svc = TushareService()
    indic_svc = IndicatorService()
    today = datetime.now()
    start_date = (today - timedelta(days=120)).strftime("%Y%m%d")
    end_date = today.strftime("%Y%m%d")

    async def prices() -> str:
        # 拉一段日期区间而不是单独某天：周末或节假日也能补到最近一个交易日
        daily = await svc.sync_daily(db, ts_code=ts_code, start_date=start_date, end_date=end_date)
        basic = await svc.sync_daily_basic_single_range(db, ts_code=ts_code, start_date=start_date, end_date=end_date)
        indic = await indic_svc.compute_and_save(db, ts_code, limit=120)
        return f"日线 {daily} 行、每日指标 {basic} 行、技术指标 {indic} 行"

    async def statements() -> str:
        rows = await svc.sync_statements(db, ts_code)
        return f"利润表 {rows['income']} 行、资产负债表 {rows['balance_sheet']} 行"

    async def reports() -> str:
        rows = await svc.sync_stock_reports(db, ts_code)
        return "使用 24 小时内已拉取的研报" if rows < 0 else f"{rows} 份"

    async def events() -> str:
        rows = await svc.sync_stock_events(db, ts_code)
        return "、".join(f"{name} {count} 条" for name, count in rows.items())

    steps = [
        ("刷新行情与技术指标", prices),
        ("财务指标", lambda: _count(svc.sync_fina_indicator(db, ts_code), "期")),
        ("现金流量表", lambda: _count(svc.sync_cashflow(db, ts_code), "期")),
        ("利润表与资产负债表", statements),
        ("卖方研报", reports),
        ("个股资金流向", lambda: _count(svc.sync_moneyflow(db, ts_code), "个交易日")),
        ("股东与业绩事件", events),
    ]
    start, end = PROGRESS_RANGES["data_fetch"]
    count = len(steps) + 1   # 最后一步是整理证据目录
    failed: list[str] = []
    for idx, (label, work) in enumerate(steps):
        update_progress(task_id, status="running", progress=start + (end - start) * idx // count,
                        step="data_fetch", message=f"{label}...")
        try:
            logger.info("分析前刷新 %s %s：%s", ts_code, label, await work())
        except Exception as e:
            # 失败的事务会把会话带进 aborted 状态，先回滚才能继续用
            await db.rollback()
            logger.warning("分析前刷新 %s %s 失败：%s", ts_code, label, e)
            failed.append(f"{label}（同步失败：{type(e).__name__}）")

    update_progress(task_id, status="running", progress=end, step="data_fetch", message="整理证据目录...")
    pack = await build_evidence(db, ts_code, stock_name, depth=depth)
    pack.missing[0:0] = failed
    logger.info("证据目录 %s：%d 条，缺口 %d 项", ts_code, len(pack.items), len(pack.missing))
    return pack


async def _run_analysis(task_id: str) -> None:
    """异步执行入口：读取任务配置 → 刷新数据与证据 → 运行分析图 → 回写 DB"""
    from sqlalchemy import select

    from app.models.analysis import AnalysisTask
    from app.services.stock_analysis.evidence import EVIDENCE_PROTOCOL_VERSION

    async with task_session() as db:
        # ── 1. 加载任务 ──────────────────────────────────────
        task = (await db.execute(select(AnalysisTask).where(AnalysisTask.task_id == task_id))).scalar_one_or_none()
        if not task:
            logger.error("分析任务不存在: %s", task_id)
            return

        task.status = "running"
        task.progress = 5
        task.current_step = "init"
        await db.commit()
        reset_analysts(task_id)
        update_progress(task_id, status="running", progress=5, step="init", message="任务初始化完成，开始准备数据...")

        # ── 2. 大模型配置（没配就早点失败，不白等数据刷新） ──────
        from app.core.config import settings
        from app.services.llm_config import load_llm_config

        depth = task.analysis_depth or "standard"
        analyst_role = "fast" if depth == "quick" else "chat"
        llm_api_key, llm_base_url, llm_model = await _load_provider_cfg(db, task.provider or None, role=analyst_role)
        deep_key, deep_base, deep_model = await _load_provider_cfg(
            db, task.deep_provider or None, role="deep"
        )
        if not deep_key and task.provider:
            deep_key, deep_base, deep_model = llm_api_key, llm_base_url, llm_model
        full_cfg = await load_llm_config(db, task.provider or None, role=analyst_role)
        full_deep_cfg = await load_llm_config(db, task.deep_provider or None, role="deep")
        if not (llm_api_key or settings.ANALYSIS_LLM_API_KEY or settings.DOUBAO_API_KEY):
            _fail(task, task_id, "未配置大模型：请在「大模型配置」中设置模型与 API Key", step="init", progress=5)
            await db.commit()
            return

        # ── 3. 刷新数据并构建证据目录 ─────────────────────────
        ts_code, stock_name = task.ts_code, task.stock_name or task.ts_code
        depth = task.analysis_depth or "standard"
        try:
            pack = await _refresh_and_build_evidence(db, task_id, ts_code, stock_name, depth=depth)
        except Exception as e:
            logger.exception("证据准备失败 %s: %s", ts_code, e)
            await db.rollback()
            task = (await db.execute(select(AnalysisTask).where(AnalysisTask.task_id == task_id))).scalar_one_or_none()
            if task is None:
                return
            _fail(task, task_id, f"数据准备失败: {e}", step="data_fetch", progress=20)
            await db.commit()
            return
        if not pack.latest_trade_date:
            _fail(task, task_id, f"没有获取到 {ts_code} 的行情数据：请确认股票代码正确，或稍后重试",
                  step="data_fetch", progress=20)
            await db.commit()
            return
        # 刷新过程中某个数据源失败时会回滚会话，task 对象随之过期；显式重新加载后再读写
        await db.refresh(task)

        # ── 4. 运行分析图（同步执行，放到线程里避免阻塞事件循环） ──
        depth = task.analysis_depth or "standard"
        initial_state = {
            "task_id": task_id,
            "ts_code": ts_code,
            "stock_name": stock_name,
            "analysis_depth": depth,
            "analyst_types": task.analyst_types or list(ANALYST_ORDER),
            "llm_api_key": llm_api_key,
            "llm_base_url": llm_base_url,
            "llm_model": llm_model,
            "llm_deep_api_key": deep_key,
            "llm_deep_base_url": deep_base,
            "llm_deep_model": deep_model,
            "llm_temperature": full_cfg.temperature if full_cfg.available else None,
            "llm_max_tokens": full_cfg.max_tokens if full_cfg.available else None,
            "llm_deep_max_tokens": full_deep_cfg.max_tokens if full_deep_cfg.available else None,
            "evidence": pack,
            "errors": [],
            "llm_calls": {},
        }
        start, _ = PROGRESS_RANGES["analysts"]
        update_progress(task_id, status="running", progress=start, step="market",
                        message="技术面、基本面、消息面并行分析中...")
        try:
            from app.services.stock_analysis.graph import get_analysis_graph

            graph = get_analysis_graph()
            final_state: dict = await asyncio.get_event_loop().run_in_executor(None, graph.invoke, initial_state)
        except Exception as e:
            logger.exception("分析图执行失败: %s", e)
            _fail(task, task_id, f"分析图执行失败: {e}", step="research_manager", progress=70)
            await db.commit()
            return

        # ── 5. 持久化结果 ─────────────────────────────────────
        update_progress(task_id, status="running", progress=97, step="research_manager", message="保存分析报告...")
        decision = (final_state.get("director_doc") or {}).get("decision") or {}
        validation = final_state.get("validation") or {}
        errors = final_state.get("errors") or []
        finished_at = datetime.utcnow()

        reports_payload = {d: final_state.get(f"{d}_report", "") for d in ANALYST_ORDER}
        if final_state.get("cross_exam_report"):
            reports_payload["cross_exam"] = final_state["cross_exam_report"]
        task.agent_reports = _jsonable(reports_payload)
        task.result = _jsonable({
            "ts_code": ts_code,
            "stock_name": stock_name,
            "analysis_depth": depth,
            "recommendation": final_state.get("recommendation", ""),
            "final_report": final_state.get("final_report", ""),
            # 结构化结论与程序校验记录；证据目录是 recommendation 的全部依据
            "decision_status": decision.get("status", ""),
            "evidence_level": validation.get("evidence_level", ""),
            "structured": final_state.get("director_doc") or {},
            "analysts": {d: final_state.get(f"{d}_doc") or {} for d in ANALYST_ORDER},
            "cross_exam": final_state.get("cross_exam_doc") or {"skipped": True},
            # 各维度自己的校验记录：哪条论断被降级、原因是什么，事后回看要用
            "analyst_validation": {
                d: (final_state[f"{d}_validation"].to_dict() if final_state.get(f"{d}_validation") else None)
                for d in ANALYST_ORDER
            },
            "validation": validation,
            "evidence": {
                "protocol": EVIDENCE_PROTOCOL_VERSION,
                "depth": pack.depth,
                "budget": pack.budget,
                "latest_trade_date": str(pack.latest_trade_date),
                "price_lag_days": pack.price_lag_days,
                "anchors": pack.anchors,
                "missing": pack.missing,
                "items": pack.to_dicts(),
            },
            "errors": errors,
            "llm_calls": final_state.get("llm_calls") or {},
            "finished_at": finished_at.isoformat(),
        })
        if decision:
            # 总监给出了结论才算成功；个别分析师失败只体现在 errors 与报告的证据缺口里
            task.status = "success"
            task.progress = 100
            task.current_step = "done"
        else:
            task.status = "failed"
            task.error_msg = (errors[0] if errors else "综合研判失败")[:2000]
        task.finished_at = finished_at
        await db.commit()

        if decision:
            update_progress(task_id, status="success", progress=100, step="done",
                            message="分析完成" + ("（部分维度失败）" if errors else ""))
        else:
            update_progress(task_id, status="failed", progress=90, step="research_manager",
                            message=task.error_msg or "综合研判失败")
        calls = final_state.get("llm_calls") or {}
        logger.info("分析任务完成: %s -> %s / %s / 证据 %s / 模型调用 %s 次（%s）", task_id, decision.get("rating"),
                    decision.get("status"), validation.get("evidence_level"), sum(calls.values()), calls)


def run_stock_analysis(task_id: str) -> None:
    """Celery task 同步入口 (使用 asyncio.run)"""
    asyncio.run(_run_analysis(task_id))
