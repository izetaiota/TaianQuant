"""LangGraph 节点 — 三位分析师并行出论断，研究总监综合研判

每个节点的流程相同：调用模型 → 解析 JSON → 程序校验 → 不通过时让模型修复 → 择优定稿。
模型只负责解读证据；引用是否真实、数字是否有据、方案是否自洽，全部由 validation.py 判定。
"""
import json
import logging
import operator
from typing import Annotated, Callable, TypedDict

from app.core.config import settings
from app.services.stock_analysis.config import (
    ANALYST_ORDER,
    ANALYST_STEP_LABELS,
    ANALYST_TYPES,
    DEPTH_MAX_TOKENS,
    MAX_REPAIR_ROUNDS,
    PROGRESS_RANGES,
)
from app.services.stock_analysis.evidence import EvidencePack
from app.services.stock_analysis.progress import mark_analyst_done, update_progress
from app.services.stock_analysis.prompts import (
    analyst_prompt,
    cross_exam_prompt,
    director_prompt,
    format_issues,
    repair_prompt,
)
from app.services.stock_analysis.render import clean_text, render_analyst, render_cross_exam, render_final
from app.services.stock_analysis.validation import (
    ValidationReport,
    merge_stats,
    parse_json,
    validate_analyst,
    validate_cross_exam,
    validate_director,
)

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# LangGraph State
# ──────────────────────────────────────────────

def _merge_dicts(left: dict, right: dict) -> dict:
    return {**left, **right}


class AnalysisState(TypedDict):
    task_id: str
    ts_code: str
    stock_name: str
    analysis_depth: str
    analyst_types: list[str]
    # 分析师模型（由 runner 从 DB 加载）
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    # 研究总监模型（默认与分析师模型相同）
    llm_deep_api_key: str
    llm_deep_base_url: str
    llm_deep_model: str
    llm_temperature: float | None
    llm_max_tokens: int | None
    llm_deep_max_tokens: int | None
    # 证据目录：由程序构建，模型输出里引用的编号以此为准
    evidence: EvidencePack
    # 各分析师：结构化结果 / 给前端看的 Markdown / 校验报告（None 表示该维度失败）
    market_doc: dict
    market_report: str
    market_validation: ValidationReport
    fundamentals_doc: dict
    fundamentals_report: str
    fundamentals_validation: ValidationReport
    news_doc: dict
    news_report: str
    news_validation: ValidationReport
    # 深度研判：阶段隔离的交叉质证（禁用外部工具）
    cross_exam_doc: dict
    cross_exam_report: str
    cross_exam_validation: ValidationReport
    # 研究总监
    director_doc: dict
    director_validation: ValidationReport
    validation: dict
    final_report: str
    recommendation: str
    # 累计错误与各节点的模型调用次数（并行节点都会写，分别用追加与合并的方式汇总）
    errors: Annotated[list[str], operator.add]
    llm_calls: Annotated[dict[str, int], _merge_dicts]


# ──────────────────────────────────────────────
# LLM 调用
# ──────────────────────────────────────────────

def _call_llm(
    system_prompt: str,
    user_content: str,
    model: str,
    max_tokens: int = 4096,
    api_key: str = "",
    base_url: str = "",
    temperature: float | None = None,
    *,
    external_tools_allowed: bool = False,
) -> str:
    """同步调用 LLM，优先使用传入的 api_key/base_url，fallback 到 env 配置。

    所有分析与质证节点严格走无外部工具纯结构化 JSON 对话（Battle 阶段隔离保障）。
    """
    del external_tools_allowed
    from openai import OpenAI

    _api_key = api_key or settings.ANALYSIS_LLM_API_KEY or settings.DOUBAO_API_KEY
    _base_url = base_url or settings.ANALYSIS_LLM_BASE_URL or settings.DOUBAO_BASE_URL

    if not _api_key:
        raise RuntimeError("LLM API Key 未配置，请在大模型配置页面设置或在 .env 中配置 ANALYSIS_LLM_API_KEY")

    client = OpenAI(api_key=_api_key, base_url=_base_url or None)
    eff_temp = settings.ANALYSIS_LLM_TEMPERATURE if temperature is None else float(temperature)
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=eff_temp,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        logger.error("LLM 调用失败 (model=%s): %s", model, e)
        raise


def _call_llm_state(state: AnalysisState, system_prompt: str, user_content: str, max_tokens: int = 4096) -> str:
    """分析师调用（技术面/基本面/消息面）"""
    model = state.get("llm_model", "") or settings.ANALYSIS_LLM_FAST_MODEL or settings.DOUBAO_MODEL
    cap = state.get("llm_max_tokens")
    eff_tokens = min(int(max_tokens), int(cap)) if cap else int(max_tokens)
    return _call_llm(
        system_prompt, user_content, model, eff_tokens,
        api_key=state.get("llm_api_key", ""),
        base_url=state.get("llm_base_url", ""),
        temperature=state.get("llm_temperature"),
    )


def _deep_call_llm_state(state: AnalysisState, system_prompt: str, user_content: str, max_tokens: int = 4096) -> str:
    """研究总监调用：优先用 deep provider，fallback 到分析师模型"""
    deep_model = state.get("llm_deep_model", "")
    deep_api_key = state.get("llm_deep_api_key", "")
    deep_base_url = state.get("llm_deep_base_url", "")
    deep_cap = state.get("llm_deep_max_tokens") or state.get("llm_max_tokens")
    eff_tokens = min(int(max_tokens), int(deep_cap)) if deep_cap else int(max_tokens)
    if deep_model and deep_api_key:
        return _call_llm(system_prompt, user_content, deep_model, eff_tokens,
                         api_key=deep_api_key, base_url=deep_base_url,
                         temperature=state.get("llm_temperature"))
    model = (state.get("llm_model", "") or settings.ANALYSIS_LLM_DEEP_MODEL
             or settings.ANALYSIS_LLM_FAST_MODEL or settings.DOUBAO_MODEL)
    return _call_llm(
        system_prompt, user_content, model, eff_tokens,
        api_key=state.get("llm_api_key", ""),
        base_url=state.get("llm_base_url", ""),
        temperature=state.get("llm_temperature"),
    )


# ──────────────────────────────────────────────
# 调用 + 校验 + 修复
# ──────────────────────────────────────────────

def _better(a: tuple[dict, ValidationReport], b: tuple[dict, ValidationReport]) -> tuple[dict, ValidationReport]:
    """修复后的结果不一定更好：先比剩余问题数，再比保留下来的论断数。"""
    if len(a[1].errors) != len(b[1].errors):
        return a if len(a[1].errors) < len(b[1].errors) else b
    return a if a[1].stats.kept >= b[1].stats.kept else b


def _run_with_validation(
    state: AnalysisState,
    system_prompt: str,
    user_content: str,
    max_tokens: int,
    validate: Callable[[dict], tuple[dict, ValidationReport]],
    *,
    deep: bool = False,
) -> tuple[dict, ValidationReport, int]:
    """返回定稿、校验报告与实际调用模型的次数。解析失败会抛 ValueError，由节点记为该维度失败。"""
    call = _deep_call_llm_state if deep else _call_llm_state
    raw = call(state, system_prompt, user_content, max_tokens)
    calls = 1
    try:
        doc = parse_json(raw)
    except ValueError as exc:
        raw = call(state, system_prompt, (
            f"{user_content}\n\n注意：你上一次的输出不是合法的 JSON 对象（{exc}）。请重新输出，只输出一个 JSON 对象。"
        ), max_tokens)
        calls += 1
        doc = parse_json(raw)

    best = validate(doc)
    rounds = 0
    history: list[dict] = []
    while not best[1].ok and rounds < MAX_REPAIR_ROUNDS:
        rounds += 1
        history.append({"round": rounds, "errors": format_issues(best[1].issues)})
        fixed = call(state, system_prompt, (
            f"{user_content}\n\n{repair_prompt(format_issues(best[1].issues), rounds, MAX_REPAIR_ROUNDS)}"
            f"\n\n你上一次的输出如下：\n{raw}"
        ), max_tokens)
        calls += 1
        try:
            candidate = validate(parse_json(fixed))
        except ValueError:
            break   # 修复轮输出的 JSON 读不出来，沿用上一版
        if candidate is _better(best, candidate):
            best = candidate
            raw = fixed
    best[1].history = history
    return best[0], best[1], calls


# ──────────────────────────────────────────────
# 给模型的输入
# ──────────────────────────────────────────────

def _depth(state: AnalysisState) -> str:
    return state.get("analysis_depth") or "standard"


def _enabled_dimensions(state: AnalysisState) -> list[str]:
    wanted = state.get("analyst_types") or ANALYST_TYPES
    return [d for d in ANALYST_ORDER if d in wanted]


def _evidence_content(state: AnalysisState) -> str:
    pack = state["evidence"]
    anchors = "、".join(f"{name}={price:.2f}" for name, price in pack.anchors.items()) or "当前没有可用的价格锚点"
    return (
        f"分析对象：{state['stock_name']}（{state['ts_code']}）\n\n"
        f"可用价格锚点：{anchors}\n\n证据目录：\n\n{pack.to_prompt()}"
    )


def _cross_exam_content(state: AnalysisState) -> str:
    docs = {
        ANALYST_STEP_LABELS[d]: state[f"{d}_doc"]
        for d in _enabled_dimensions(state) if state.get(f"{d}_doc") and not state[f"{d}_doc"].get("failed")
    }
    return (
        f"{_evidence_content(state)}\n\n三位分析师已产出结论（供反方交叉质证与挑战，禁止调用任何外部工具，JSON）：\n"
        + json.dumps(docs, ensure_ascii=False)
    )


def _director_content(state: AnalysisState) -> str:
    docs = {
        ANALYST_STEP_LABELS[d]: state[f"{d}_doc"]
        for d in _enabled_dimensions(state) if state.get(f"{d}_doc") and not state[f"{d}_doc"].get("skipped")
    }
    base = (
        f"{_evidence_content(state)}\n\n各维度分析结果（已经过程序核对，JSON）：\n"
        + json.dumps(docs, ensure_ascii=False)
    )
    ce = state.get("cross_exam_doc")
    if isinstance(ce, dict) and not ce.get("skipped") and not ce.get("failed"):
        base += "\n\n深度交叉质证与反方挑战（无外部工具阶段隔离产出，JSON）：\n" + json.dumps(ce, ensure_ascii=False)
    return base


# ──────────────────────────────────────────────
# 分析师节点
# ──────────────────────────────────────────────

def _make_analyst_node(dimension: str):
    def node(state: AnalysisState) -> dict:
        task_id = state["task_id"]
        label = ANALYST_STEP_LABELS[dimension]
        total = max(1, len(_enabled_dimensions(state)))
        max_tokens = max(2048, DEPTH_MAX_TOKENS.get(_depth(state), 4096) // 2)
        try:
            doc, report, calls = _run_with_validation(
                state,
                analyst_prompt(dimension, _depth(state)),
                _evidence_content(state),
                max_tokens,
                lambda d: validate_analyst(d, state["evidence"].by_id, dimension),
            )
        except Exception as e:
            logger.exception("%s 分析失败 %s: %s", label, state["ts_code"], e)
            mark_analyst_done(task_id, dimension, total=total, failed=True)
            return {
                f"{dimension}_doc": {"dimension": dimension, "skipped": True, "failed": True, "stance": "neutral",
                                     "summary": "", "points": [], "risks": [], "gaps": []},
                f"{dimension}_report": f"## {label}：分析失败\n\n{clean_text(e)}",
                f"{dimension}_validation": None,
                "errors": [f"{dimension} analyst error: {e}"],
            }
        mark_analyst_done(task_id, dimension, total=total)
        return {
            f"{dimension}_doc": doc,
            f"{dimension}_report": render_analyst(doc),
            f"{dimension}_validation": report,
            "llm_calls": {dimension: calls},
        }

    node.__name__ = f"{dimension}_analyst_node"
    return node


market_analyst_node = _make_analyst_node("market")
fundamentals_analyst_node = _make_analyst_node("fundamentals")
news_analyst_node = _make_analyst_node("news")


# ──────────────────────────────────────────────
# 研究总监节点
# ──────────────────────────────────────────────

def _validation_record(state: AnalysisState, report: ValidationReport) -> dict:
    """随结果落库的校验记录：总监输出的核对情况，加上证据时效与缺口。

    这份记录会以 JSON 存库，所以日期在这里就转成字符串。
    """
    pack = state["evidence"]
    failed = [
        ANALYST_STEP_LABELS[d] for d in ANALYST_ORDER if (state.get(f"{d}_doc") or {}).get("failed")
    ]
    return {
        **report.to_dict(),
        "latest_trade_date": str(pack.latest_trade_date) if pack.latest_trade_date else None,
        "price_lag_days": pack.price_lag_days,
        "missing": list(pack.missing) + [f"{label}失败，本次结论未包含该维度" for label in failed],
        "failed_dimensions": failed,
    }


def cross_exam_node(state: AnalysisState) -> dict:
    """深度研判交叉质证节点：仅在 analysis_depth == 'deep' 时启用，严禁调用任何外部工具。"""
    if _depth(state) != "deep":
        return {
            "cross_exam_doc": {"skipped": True, "external_tools_allowed": False},
            "cross_exam_report": "",
            "cross_exam_validation": None,
            "llm_calls": {"cross_exam": 0},
        }

    has_any_analyst = any(
        state.get(f"{d}_doc") and not (state[f"{d}_doc"] or {}).get("failed")
        for d in _enabled_dimensions(state)
    )
    if not has_any_analyst:
        return {
            "cross_exam_doc": {"skipped": True, "external_tools_allowed": False, "reason": "no_analyst_output"},
            "cross_exam_report": "",
            "cross_exam_validation": None,
            "llm_calls": {"cross_exam": 0},
        }

    task_id = state["task_id"]
    update_progress(
        task_id,
        status="running",
        progress=PROGRESS_RANGES["research_manager"][0],
        step="research_manager",
        message="Deep 模式：阶段隔离反方交叉质证中（禁用外部工具）...",
    )
    try:
        doc, report, calls = _run_with_validation(
            state,
            cross_exam_prompt(),
            _cross_exam_content(state),
            max(2048, DEPTH_MAX_TOKENS["deep"] // 2),
            lambda d: validate_cross_exam(d, state["evidence"].by_id),
            deep=True,
        )
    except Exception as e:
        logger.exception("深度交叉质证失败 %s: %s", state["ts_code"], e)
        return {
            "cross_exam_doc": {"skipped": True, "failed": True, "external_tools_allowed": False},
            "cross_exam_report": f"## 交叉质证失败\n\n{clean_text(e)}",
            "cross_exam_validation": None,
            "errors": [f"cross_exam error: {e}"],
            "llm_calls": {"cross_exam": 1},
        }

    return {
        "cross_exam_doc": doc,
        "cross_exam_report": render_cross_exam(doc),
        "cross_exam_validation": report,
        "llm_calls": {"cross_exam": calls},
    }


def _render_context(record: dict, *, cross_exam: dict | None = None) -> dict:
    """综合报告里除总监结论之外的上下文：证据时效、缺口、校验记录与交叉质证摘要。"""
    return {
        "evidence_level": record.get("evidence_level", ""),
        "validation": record,
        "latest_trade_date": record.get("latest_trade_date"),
        "price_lag_days": record.get("price_lag_days", 0),
        "missing": record.get("missing") or [],
        "cross_exam": cross_exam,
    }


def research_manager_node(state: AnalysisState) -> dict:
    """研究总监：综合三位分析师的论断与证据目录，给出经过程序校验的研判"""
    task_id = state["task_id"]
    start, end = PROGRESS_RANGES["research_manager"]
    update_progress(task_id, status="running", progress=start, step="research_manager", message="研究总监综合研判中...")

    pack = state["evidence"]
    try:
        ce_val = state.get("cross_exam_validation")
        analyst_stats = merge_stats([
            *[state[f"{d}_validation"].stats if state.get(f"{d}_validation") else None for d in ANALYST_ORDER],
            ce_val.stats if ce_val else None,
        ])
        doc, report, calls = _run_with_validation(
            state, director_prompt(pack.anchors), _director_content(state),
            DEPTH_MAX_TOKENS.get(_depth(state), 4096),
            lambda d: validate_director(d, pack, analyst_stats),
            deep=True,
        )
    except Exception as e:
        logger.exception("研究总监研判失败 %s: %s", state["ts_code"], e)
        update_progress(task_id, status="running", progress=end, step="research_manager", message=f"综合研判失败: {e}")
        return {
            "director_doc": {},
            "director_validation": None,
            "validation": {},
            "final_report": f"## 综合结论\n\n综合研判失败：{clean_text(e)}",
            "recommendation": "无法判断",
            "errors": [f"research manager error: {e}"],
        }

    record = _validation_record(state, report)
    update_progress(task_id, status="running", progress=end, step="research_manager",
                    message="综合研判完成，引用核对通过" if report.ok else "综合研判完成，部分问题已按规则修正")
    return {
        "director_doc": doc,
        "director_validation": report,
        "validation": record,
        "final_report": render_final(doc, _render_context(record, cross_exam=state.get("cross_exam_doc"))),
        "recommendation": doc["decision"]["rating"],
        "llm_calls": {"research_manager": calls},
    }
