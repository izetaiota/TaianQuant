"""AI 策略草稿生成、有界迭代优化与对抗式审查服务

参考设计：
- tick-stock-panel：生成受约束的参数化/JSON 信号草稿 + 严格白名单校验 + 有界迭代（<=4 轮），
  每轮先拿回测真实指标再诊断，一次只改一个主题，产物不自动上线。
- awesome-claude-trading（CC BY 4.0 @RitOnchain）：对抗式 fund-manager `/critique` 审查，
  从数据窥探、样本外衰减、t 值、滑点成本与回撤给出 PASS/REVISE/REJECT 判定，禁止编造未测结果。
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.backtest_service import BacktestEngine
from app.services.custom_signal_service import SIGNAL_FIELDS, SIGNAL_OPS, validate_conditions
from app.services.llm_config import chat_json, load_llm_config

logger = logging.getLogger(__name__)

_FORBIDDEN_TEXT_RE = re.compile(r"(__import__|eval\s*\(|exec\s*\(|open\s*\(|os\.system|subprocess)", re.I)
_ALLOWED_TYPES = ("ma_cross", "rsi", "macd", "custom")


def _check_safe_text(text: str | None) -> str:
    s = str(text or "").strip()
    if _FORBIDDEN_TEXT_RE.search(s):
        raise ValueError("策略描述中包含不允许的代码执行关键字")
    return s


def validate_strategy_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """严格校验并规范化 AI 或用户生成的受约束策略草稿（不允许任意 Python 代码）。"""
    if not isinstance(draft, dict):
        raise ValueError("策略草稿必须为 JSON 对象")

    stype = str(draft.get("strategy_type") or "").strip()
    if stype not in _ALLOWED_TYPES:
        raise ValueError(f"不支持的 strategy_type: {stype}，仅支持 {_ALLOWED_TYPES}")

    name = _check_safe_text(draft.get("name") or f"AI_{stype}_草稿")[:120]
    desc = _check_safe_text(draft.get("description") or "")[:500]
    raw_params = dict(draft.get("params") or {})

    fill_mode = str(raw_params.get("fill_mode") or "next_open")
    if fill_mode not in ("next_open", "close"):
        fill_mode = "next_open"

    clean_params: dict[str, Any] = {"fill_mode": fill_mode}
    if raw_params.get("stop_loss_pct") is not None:
        sl = float(raw_params["stop_loss_pct"])
        if sl < 0.01 or sl > 0.35:
            raise ValueError("stop_loss_pct 须在 0.01~0.35 之间")
        clean_params["stop_loss_pct"] = round(sl, 4)

    if stype == "ma_cross":
        fast = int(raw_params.get("fast", 5))
        slow = int(raw_params.get("slow", 20))
        if not (2 <= fast < slow <= 250):
            raise ValueError("ma_cross 须满足 2 <= fast < slow <= 250")
        clean_params.update({"fast": fast, "slow": slow})
    elif stype == "rsi":
        period = int(raw_params.get("period", 14))
        oversold = float(raw_params.get("oversold", 30))
        overbought = float(raw_params.get("overbought", 70))
        if not (4 <= period <= 30) or not (5 <= oversold < overbought <= 95):
            raise ValueError("rsi 参数超出合理范围")
        clean_params.update({"period": period, "oversold": oversold, "overbought": overbought})
    elif stype == "macd":
        fast = int(raw_params.get("fast", 12))
        slow = int(raw_params.get("slow", 26))
        signal = int(raw_params.get("signal", 9))
        if not (4 <= fast < slow <= 60) or not (3 <= signal <= 30):
            raise ValueError("macd 参数超出合理范围")
        clean_params.update({"fast": fast, "slow": slow, "signal": signal})
    elif stype == "custom":
        conds = raw_params.get("conditions") or raw_params.get("entry_conditions") or []
        sell_conds = raw_params.get("sell_conditions") or []
        logic = str(raw_params.get("logic") or "AND").upper()
        if logic not in ("AND", "OR"):
            logic = "AND"
        clean_params["logic"] = logic
        clean_params["conditions"] = validate_conditions(conds)
        if sell_conds:
            clean_params["sell_conditions"] = validate_conditions(sell_conds, allow_empty=True)

    return {
        "name": name,
        "strategy_type": stype,
        "description": desc,
        "params": clean_params,
    }


def _heuristic_initial_draft(goal: str) -> tuple[dict[str, Any], str, str]:
    """无可用大模型或接口异常时，按目标描述生成可解释的初始约束草稿。"""
    g = (goal or "").lower()
    if "rsi" in g or "超跌" in g or "超卖" in g:
        return (
            validate_strategy_draft({
                "name": "AI_RSI均值回归草稿",
                "strategy_type": "rsi",
                "description": f"基于目标「{goal[:80]}」生成的 RSI 超跌反弹策略草稿",
                "params": {"period": 14, "oversold": 30, "overbought": 70, "fill_mode": "next_open", "stop_loss_pct": 0.08},
            }),
            "使用标准 14 日 RSI（30 超卖买入 / 70 超买卖出）+ 8% 止损作为基准",
            "建立均值回归基准统计，观察交易次数与样本外稳定性",
        )
    if "macd" in g or "动能" in g:
        return (
            validate_strategy_draft({
                "name": "AI_MACD动量草稿",
                "strategy_type": "macd",
                "description": f"基于目标「{goal[:80]}」生成的 MACD 趋势动量草稿",
                "params": {"fast": 12, "slow": 26, "signal": 9, "fill_mode": "next_open", "stop_loss_pct": 0.08},
            }),
            "以经典 MACD(12,26,9) 金叉/死叉作为基准信号",
            "观察趋势动量在目标标的上的回撤与 t 值表现",
        )
    if any(k in g for k in ("布林", "boll", "突破", "放量", "自定义")):
        return (
            validate_strategy_draft({
                "name": "AI_量价突破自定义草稿",
                "strategy_type": "custom",
                "description": f"基于目标「{goal[:80]}」生成的自定义信号策略草稿",
                "params": {
                    "logic": "AND",
                    "conditions": [
                        {"field": "close", "op": "gt", "right_field": "ma20", "offset_days": 0},
                        {"field": "vol_ratio_5", "op": "gte", "value": 1.3, "offset_days": 0},
                    ],
                    "sell_conditions": [
                        {"field": "close", "op": "lt", "right_field": "ma20", "offset_days": 0},
                    ],
                    "fill_mode": "next_open",
                    "stop_loss_pct": 0.08,
                },
            }),
            "收盘站上 MA20 且量比 >= 1.3 入场，跌破 MA20 离场",
            "先验证放量突破在目标标的上的交易频率与净收益表现",
        )
    return (
        validate_strategy_draft({
            "name": "AI_双均线趋势草稿",
            "strategy_type": "ma_cross",
            "description": f"基于目标「{goal[:80]}」生成的双均线趋势跟踪草稿",
            "params": {"fast": 5, "slow": 20, "fill_mode": "next_open", "stop_loss_pct": 0.08},
        }),
        "采用 MA5/MA20 双均线配合次日开盘成交与 8% 止损作为基准",
        "建立趋势策略基线并检验样本外夏普与交易成本拖累",
    )


def _heuristic_refine_draft(prev_draft: dict[str, Any], metrics: dict, quality: dict, rnd: int) -> tuple[dict[str, Any], str, str]:
    """根据上一轮真实回测指标做单主题有界调整。"""
    draft = {
        "name": f"{prev_draft['name'].split('_R')[0]}_R{rnd}",
        "strategy_type": prev_draft["strategy_type"],
        "description": prev_draft.get("description", ""),
        "params": dict(prev_draft.get("params") or {}),
    }
    stype = draft["strategy_type"]
    p = draft["params"]
    trades = int(metrics.get("trade_count") or 0)
    dd = float(metrics.get("max_drawdown") or 0)
    oos = quality.get("oos_sharpe")

    if stype == "ma_cross":
        fast, slow = int(p.get("fast", 5)), int(p.get("slow", 20))
        if trades < 6:
            p["fast"] = max(3, fast - 1)
            p["slow"] = max(p["fast"] + 5, slow - 4)
            hyp = "交易次数偏少，适度缩短均线周期以增加有效样本"
            exp = "预期交易次数增加，提升 t 统计量检验样本数"
        elif dd > 20 or (oos is not None and oos < 0):
            p["fast"] = min(20, fast + 3)
            p["slow"] = min(90, slow + 15)
            p["stop_loss_pct"] = 0.06
            hyp = "最大回撤或样本外表现偏弱，拉长趋势周期并收紧止损至 6%"
            exp = "预期降低震荡假信号换手与最大回撤"
        else:
            p["slow"] = min(60, slow + 5)
            hyp = "微调慢线平滑窗口验证邻域参数稳定性（平台 vs 尖峰）"
            exp = "检查相邻参数收益是否保持稳健平台"
    elif stype == "rsi":
        if trades < 6:
            p["oversold"] = min(40, float(p.get("oversold", 30)) + 5)
            hyp = "RSI 触发偏少，放宽超卖阈值至更贴近常态回调"
            exp = "提升样本量以改善统计显著性"
        else:
            p["stop_loss_pct"] = 0.06
            p["overbought"] = min(85, float(p.get("overbought", 70)) + 5)
            hyp = "提高止盈阈值并收紧止损，改善盈亏比"
            exp = "预期放大单笔盈利空间并控制尾部回撤"
    elif stype == "macd":
        if dd > 20:
            p["stop_loss_pct"] = 0.06
            hyp = "回撤偏大，将止损比例收紧至 6%"
            exp = "预期限制单次趋势反转回撤"
        else:
            p["signal"] = max(5, int(p.get("signal", 9)) - 2)
            hyp = "缩短信号线周期以降低入场/离场滞后"
            exp = "预期提前捕捉动能拐点"
    else:
        conds = [dict(c) for c in (p.get("conditions") or [])]
        if trades < 5 and conds:
            for c in conds:
                if c.get("field") == "vol_ratio_5" and c.get("value") is not None:
                    c["value"] = max(1.0, round(float(c["value"]) - 0.2, 2))
            p["conditions"] = conds
            hyp = "放宽量比门槛以增加有效信号触发数"
            exp = "提高样本充分度"
        else:
            p["stop_loss_pct"] = 0.06 if float(p.get("stop_loss_pct") or 0.08) > 0.06 else 0.05
            hyp = "收紧止损保护并微调入场阈值"
            exp = "压缩最大回撤并测试成本后稳定性"

    return validate_strategy_draft(draft), hyp, exp


def rule_based_critique(
    *,
    strategy_name: str,
    strategy_type: str,
    params: dict[str, Any],
    metrics: dict[str, Any],
    quality_report: dict[str, Any],
    min_trades: int = 8,
    min_t_stat: float = 2.0,
    max_drawdown_pct: float = 25.0,
) -> dict[str, Any]:
    """对抗式定量审查（基于真实指标做客观风险清单判定，不编造结论）。"""
    issues: list[dict[str, str]] = []
    trades = int(metrics.get("trade_count") or 0)
    t_stat = float(metrics.get("t_stat") or 0)
    sharpe = float(metrics.get("sharpe_ratio") or 0)
    dd = abs(float(metrics.get("max_drawdown") or 0))
    oos_sharpe = quality_report.get("oos_sharpe")
    stress_ret = quality_report.get("stress_return")
    rand_sharpe = quality_report.get("random_sharpe")

    if trades < min_trades:
        issues.append({
            "severity": "critical",
            "title": "有效交易样本严重不足",
            "detail": f"全区间仅成交 {trades} 笔（建议至少 {min_trades} 笔），当前收益极易受单次行情偶然性主导。",
            "fix": "延长回测区间、放宽过严过滤条件或扩展到多只标的交叉验证。",
        })
    if t_stat < min_t_stat:
        issues.append({
            "severity": "high",
            "title": f"收益统计 t 值未过 {min_t_stat:.2f} 门槛",
            "detail": f"当前 t 统计量为 {t_stat:.2f}（要求 >= {min_t_stat:.2f}），尚不足以排除随机运气。",
            "fix": "检查是否存在特定月份贡献全部收益，避免继续微调参数刷高样本内夏普。",
        })
    if oos_sharpe is not None and oos_sharpe <= 0:
        issues.append({
            "severity": "high",
            "title": "样本外（后 30% 区间）夏普转负",
            "detail": f"样本外夏普为 {oos_sharpe:.2f}，而全样本夏普为 {sharpe:.2f}，存在明显样本内过拟合或风格切换失效风险。",
            "fix": "检查样本外市况是否与样本内不同，避免在样本外再反复拟合参数。",
        })
    if rand_sharpe is not None and sharpe <= float(rand_sharpe):
        issues.append({
            "severity": "critical",
            "title": "未显著跑赢随机安慰剂基线",
            "detail": f"策略夏普 {sharpe:.2f} 未高于随机打乱信号基线 {float(rand_sharpe):.2f}。",
            "fix": "策略择时信号缺少实际 Alpha，建议更换核心假设而不是继续调参。",
        })
    if dd > max_drawdown_pct:
        issues.append({
            "severity": "medium",
            "title": f"历史最大回撤偏高（>{max_drawdown_pct:.1f}%）",
            "detail": f"最大回撤达 {dd:.2f}%，实际持有期间承受心理与风控压力较大。",
            "fix": "增加止损纪律或结合市场情绪阶段过滤低胜率环境。",
        })
    if stress_ret is not None and float(metrics.get("total_return") or 0) > 0 and float(stress_ret) <= 0:
        issues.append({
            "severity": "medium",
            "title": "成本翻倍压力测试下收益转负",
            "detail": f"双倍手续费与滑点下总收益降至 {float(stress_ret):.2f}%，高换手正在侵蚀微弱优势。",
            "fix": "降低无效换手频率，适当延长持仓周期。",
        })

    severities = {it["severity"] for it in issues}
    if "critical" in severities or len([i for i in issues if i["severity"] == "high"]) >= 2:
        verdict = "REJECT"
        verdict_label = "否决（REJECT）"
    elif issues:
        verdict = "REVISE"
        verdict_label = "需修正（REVISE）"
    else:
        verdict = "PASS"
        verdict_label = "有条件通过（PASS）"

    next_tests = [
        "在相邻 ±20% 参数网格上重跑，确认收益呈平坦平台而非孤立尖峰",
        "跨行业选取 3~5 只同特征标的检验策略迁移性，避免单股数据窥探",
        "保持当前规则冻结，用未来新交易日观察信号实际滑点与胜率",
    ]
    return {
        "verdict": verdict,
        "verdict_label": verdict_label,
        "strategy_name": strategy_name,
        "strategy_type": strategy_type,
        "issues": issues,
        "next_tests": next_tests,
        "attribution": "审查框架参考 awesome-claude-trading（CC BY 4.0 @RitOnchain）并结合 A 股实库质量门槛执行",
    }


async def critique_strategy_result(
    db: AsyncSession,
    *,
    strategy_name: str,
    strategy_type: str,
    params: dict[str, Any],
    ts_code: str,
    start_date: str,
    end_date: str,
    metrics: dict[str, Any],
    quality_report: dict[str, Any],
) -> dict[str, Any]:
    """结合程序客观风控红线与大模型对抗式基金经理视角输出审查报告。"""
    from app.services.system_rules import load_strategy_config

    scfg = await load_strategy_config(db)
    base = rule_based_critique(
        strategy_name=strategy_name,
        strategy_type=strategy_type,
        params=params,
        metrics=metrics,
        quality_report=quality_report,
        min_trades=int(scfg.get("min_trades", 30)),
        min_t_stat=float(scfg.get("min_t_stat", 2.0)),
        max_drawdown_pct=float(scfg.get("max_drawdown_limit", 0.25)) * 100.0,
    )
    cfg = await load_llm_config(db)
    if not cfg.available:
        base["summary"] = (
            f"基金经理审查结论：{base['verdict_label']}。共发现 {len(base['issues'])} 项风险/样本问题。"
            if base["issues"]
            else f"基金经理审查结论：{base['verdict_label']}，当前样本与质量门槛通过，建议按下列步骤继续稳健验证。"
        )
        base["used_llm"] = False
        return base

    sys_prompt = (
        "你是一位见过大量回测过拟合与实盘翻车的严格基金经理（对抗式审查员）。"
        "只能依据输入的真实回测指标与质量检查结果下结论，绝不编造任何未测数字。"
        "输出严格 JSON 对象，字段：summary (不超过120字的犀利总评), extra_concerns (字符串数组，最多3条补充疑虑)。"
    )
    user_payload = (
        f"策略：{strategy_name} ({strategy_type}), 参数={params}, 标的={ts_code}, 区间={start_date}~{end_date}\n"
        f"指标：总收益={metrics.get('total_return')}%, 夏普={metrics.get('sharpe_ratio')}, "
        f"最大回撤={metrics.get('max_drawdown')}%, t值={metrics.get('t_stat')}, 交易数={metrics.get('trade_count')}, "
        f"胜率={metrics.get('win_rate')}%\n"
        f"质量检查：{quality_report}\n"
        f"程序基线问题：{base['issues']}"
    )
    try:
        llm_out = await chat_json(cfg, sys_prompt, user_payload, max_tokens=600)
        base["summary"] = str(llm_out.get("summary") or "")[:300] or f"基金经理审查：{base['verdict_label']}"
        extra = [str(x)[:160] for x in (llm_out.get("extra_concerns") or []) if x]
        for item in extra[:3]:
            base["issues"].append({"severity": "info", "title": "基金经理补充质询", "detail": item, "fix": "请在冻结参数下验证"})
        base["used_llm"] = True
    except Exception as exc:
        logger.warning("[ai_strategy] LLM critique 降级为程序审查: %s", exc)
        base["summary"] = f"基金经理审查结论：{base['verdict_label']}（大模型调用降级，已按客观统计门槛完成检查）。"
        base["used_llm"] = False
    return base


async def iterate_strategy_with_llm(
    db: AsyncSession,
    *,
    goal: str,
    ts_code: str,
    start_date: date,
    end_date: date,
    max_rounds: int | None = None,
    initial_capital: float | None = None,
) -> dict[str, Any]:
    """执行受约束 AI 策略生成 -> 回测 -> 诊断 -> 单主题修改的有界迭代（轮次读取策略配置）。"""
    from app.services.system_rules import load_strategy_config

    scfg = await load_strategy_config(db)
    eff_rounds = int(max_rounds if max_rounds is not None else scfg.get("ai_max_rounds", 4))
    max_rounds = max(1, min(eff_rounds, 4))
    eff_capital = float(initial_capital if initial_capital is not None else scfg.get("initial_capital", 1_000_000.0))

    engine = BacktestEngine()
    df = await engine._load_price(
        db, ts_code, start_date, end_date, adjust_mode=str(scfg.get("adjust_mode", "qfq"))
    )
    if df.empty:
        raise ValueError(f"{ts_code} 在 {start_date}~{end_date} 内无价格数据，请先同步日线")

    cfg = await load_llm_config(db)
    used_llm = False
    rounds_out: list[dict[str, Any]] = []
    best_round: dict[str, Any] | None = None

    fields_hint = ", ".join(k for k, m in SIGNAL_FIELDS.items() if "bars" in m["scopes"])
    ops_hint = ", ".join(SIGNAL_OPS.keys())

    for rnd in range(1, max_rounds + 1):
        draft: dict[str, Any] | None = None
        hypothesis = ""
        expected_impact = ""

        if cfg.available:
            sys_prompt = (
                "你是严格遵循定量纪律的 A 股策略研究员。每轮只输出 JSON 对象："
                "{hypothesis, expected_impact, draft: {name, strategy_type, description, params}}。\n"
                f"strategy_type 仅支持 {list(_ALLOWED_TYPES)}。"
                f"若使用 custom，conditions 只能用字段 [{fields_hint}] 和运算符 [{ops_hint}]。\n"
                "纪律：第一轮先建基线；后续每轮必须严格根据上一轮真实回测指标，一次只改一个主题，不得编造结果。"
            )
            if not rounds_out:
                user_msg = f"研究目标：{goal}\n回测标的：{ts_code}，区间：{start_date}~{end_date}。请输出第 1 轮初始草稿。"
            else:
                last = rounds_out[-1]
                user_msg = (
                    f"研究目标：{goal}\n上一轮(R{rnd - 1})草稿={last['draft']}\n"
                    f"真实指标={last['metrics']}\n质量检查={last['quality_summary']}\n"
                    f"请诊断问题并只做一个主题的改进，输出第 {rnd} 轮草稿。"
                )
            try:
                resp = await chat_json(cfg, sys_prompt, user_msg, max_tokens=1000)
                draft = validate_strategy_draft(resp.get("draft") or resp)
                hypothesis = str(resp.get("hypothesis") or "")[:200]
                expected_impact = str(resp.get("expected_impact") or "")[:200]
                used_llm = True
            except Exception as exc:
                logger.warning("[ai_strategy] R%d LLM 输出无效，切换为程序基线迭代: %s", rnd, exc)
                draft = None

        if draft is None:
            if not rounds_out:
                draft, hypothesis, expected_impact = _heuristic_initial_draft(goal)
            else:
                prev = rounds_out[-1]
                draft, hypothesis, expected_impact = _heuristic_refine_draft(
                    prev["draft"], prev["metrics"], prev["quality_report"], rnd
                )

        params = draft["params"]
        fill_mode = str(params.get("fill_mode") or scfg.get("fill_mode") or "next_open")
        comm_rate = float(scfg.get("commission_rate", 0.00025))
        duty_rate = float(scfg.get("stamp_duty_rate", 0.0005))
        slip_rate = float(scfg.get("slippage", 0.001))
        stop_loss_pct = float(params["stop_loss_pct"]) if params.get("stop_loss_pct") else None
        signals = engine._get_signals(df, draft["strategy_type"], params)
        metrics = engine._run_backtest(
            df,
            signals,
            eff_capital,
            commission_rate=comm_rate,
            stamp_duty_rate=duty_rate,
            slippage=slip_rate,
            fill_mode=fill_mode,
            stop_loss_pct=stop_loss_pct,
        )
        quality = engine.evaluate_quality(
            df,
            draft["strategy_type"],
            params,
            eff_capital,
            metrics,
            commission_rate=comm_rate,
            stamp_duty_rate=duty_rate,
            slippage=slip_rate,
            fill_mode=fill_mode,
            min_trades=int(scfg.get("min_trades", 30)),
            min_t_stat=float(scfg.get("min_t_stat", 2.0)),
            min_sharpe=float(scfg.get("min_sharpe", 0.8)),
            max_drawdown_limit=float(scfg.get("max_drawdown_limit", 0.25)),
            oos_ratio=float(scfg.get("oos_ratio", 0.20)),
        )
        slim_metrics = {k: v for k, v in metrics.items() if k not in ("equity_curve", "trades")}
        round_rec = {
            "round": rnd,
            "hypothesis": hypothesis,
            "expected_impact": expected_impact,
            "draft": draft,
            "metrics": slim_metrics,
            "quality_report": quality,
            "quality_summary": quality["summary"],
            "passed_quality": bool(quality["passed"]),
        }
        rounds_out.append(round_rec)

        def _score(r: dict[str, Any]) -> tuple[int, float, float]:
            m = r["metrics"]
            oos = r["quality_report"].get("oos_sharpe")
            return (
                1 if r["passed_quality"] else 0,
                float(oos) if oos is not None else -99.0,
                float(m.get("sharpe_ratio") or -99.0),
            )

        if best_round is None or _score(round_rec) > _score(best_round):
            best_round = round_rec

    assert best_round is not None
    critique = await critique_strategy_result(
        db,
        strategy_name=best_round["draft"]["name"],
        strategy_type=best_round["draft"]["strategy_type"],
        params=best_round["draft"]["params"],
        ts_code=ts_code,
        start_date=str(start_date),
        end_date=str(end_date),
        metrics=best_round["metrics"],
        quality_report=best_round["quality_report"],
    )

    return {
        "goal": goal,
        "ts_code": ts_code,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "used_llm": used_llm,
        "rounds": rounds_out,
        "best_round": best_round["round"],
        "best_draft": best_round["draft"],
        "critique": critique,
        "note": "候选草稿经有界迭代与对抗审查产生，未自动上线；需由人工确认后保存为正式策略。",
    }
