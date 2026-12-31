"""结构化结果 → 前端可渲染的 Markdown

前端的 Markdown 渲染器只认标题、粗体和「- 」列表，并且不做 HTML 转义（结果直接进 v-html）。
所以这里：
- 不输出表格，也不输出单个星号；
- 模型给的文字一律转义并压成一行，不能让它自带标题、列表或标签；
- 价格只写程序按锚点换算出来的数。
"""
from __future__ import annotations

import html
import re

KIND_LABEL = {"fact": "事实", "opinion": "观点", "inference": "推断"}
STANCE_LABEL = {"bullish": "偏多", "neutral": "中性", "bearish": "偏空"}
WEIGHT_LABEL = {"high": "重要", "medium": "一般", "low": "次要"}
STATUS_LABEL = {"conditional": "有条件方案", "observe": "仅观察", "no_plan": "暂无方案"}
LEVEL_LABEL = {"strong": "较充分", "moderate": "一般", "weak": "较薄弱"}
DIRECTION_LABEL = {"positive": "利多", "negative": "利空", "uncertain": "不确定"}
PROBABILITY_LABEL = {"high": "可能性较高", "medium": "可能性中等", "low": "可能性较低"}
CONDITION_LABEL = {"trigger": "触发条件", "invalidation": "失效条件", "early_exit": "提前离场", "trailing_stop": "追踪止盈"}
DIMENSION_TITLE = {"market": "技术面", "fundamentals": "基本面", "news": "消息面"}
ANCHOR_LABEL = {
    "last_close": "最新收盘价", "ma20": "20 日均线", "ma60": "60 日均线",
    "range_high_60": "60 日最高价", "range_low_60": "60 日最低价",
}
_MAX_LISTED_ISSUES = 8


def clean_text(text) -> str:
    """模型给的文字压成一行并转义：它不能自带 Markdown 结构，更不能带标签。"""
    text = " ".join(str(text or "").split())
    text = re.sub(r"^[>\-\s]+", "", text)          # 行首的引用符、列表符
    text = html.escape(text, quote=False)
    # 星号、反引号、井号会被 Markdown 渲染器当成强调或标题，模型文字里没有必须保留它们的场景
    return re.sub(r"[*`#]", "", text).strip()


def _lines(items, formatter) -> list[str]:
    return [f"- {formatter(item)}" for item in items]


def _claims(points: list[dict]) -> list[str]:
    """论点列表。被程序降级过的论点在行内标明原因，不让它看起来和有据的事实一样。"""
    out: list[str] = []
    for point in points:
        tags = [KIND_LABEL.get(point.get("kind", ""), "推断")]
        if point.get("direction") in DIRECTION_LABEL:
            tags.append(DIRECTION_LABEL[point["direction"]])
        if point.get("weight") in WEIGHT_LABEL:
            tags.append(WEIGHT_LABEL[point["weight"]])
        sources = point.get("source_ids") or []
        cite = f"（出处：{'、'.join(clean_text(s) for s in sources)}）" if sources else "（未引用证据）"
        mark = f"〔{point['note']}〕" if point.get("note") else ""
        out.append(f"- **{' · '.join(tags)}**：{clean_text(point.get('claim'))}{mark}{cite}")
    return out


def render_analyst(doc: dict) -> str:
    """一位分析师的结构化结果 → Markdown。"""
    if not doc or doc.get("skipped"):
        return "（本次分析未启用该维度）"
    title = DIMENSION_TITLE.get(doc.get("dimension", ""), "分析")
    stance = STANCE_LABEL.get(doc.get("stance", ""), "中性")
    parts = [f"## {title}：{stance}", "", clean_text(doc.get("summary")), ""]
    points = doc.get("points") or []
    if points:
        parts += ["### 主要论点", *_claims(points), ""]
    if doc.get("risks"):
        parts += ["### 风险", *_lines(doc["risks"], clean_text), ""]
    if doc.get("gaps"):
        parts += ["### 证据缺口", *_lines(doc["gaps"], clean_text), ""]
    return "\n".join(parts).strip()


def render_cross_exam(doc: dict) -> str:
    """深度研判阶段隔离的交叉质证输出 → Markdown。"""
    if not doc or doc.get("skipped"):
        return ""
    parts = ["## 交叉质证（反方挑战·禁用外部工具）", "", clean_text(doc.get("summary")), ""]
    divs = doc.get("major_divergences") or []
    if divs:
        parts.append("### 最大分歧点")
        for d in divs:
            sids = "、".join(clean_text(s) for s in (d.get("source_ids") or []))
            cite = f"（依据：{sids}）" if sids else ""
            parts.append(
                f"- **{clean_text(d.get('topic'))}**：看多={clean_text(d.get('bull_case'))}；"
                f"质疑={clean_text(d.get('bear_case'))}{cite}"
            )
        parts.append("")
    challenges = doc.get("key_challenges") or []
    if challenges:
        parts += ["### 反方质证论点", *_claims(challenges), ""]
    falsifications = doc.get("falsification_conditions") or []
    if falsifications:
        parts += ["### 证伪条件", *_lines(falsifications, clean_text), ""]
    blind_spots = doc.get("blind_spots") or []
    if blind_spots:
        parts += ["### 信息盲区", *_lines(blind_spots, clean_text), ""]
    return "\n".join(parts).strip()


def _plan_section(doc: dict, lines: list[str]) -> None:
    plan = doc.get("price_plan")
    decision = doc["decision"]
    lines += ["## 价格方案"]
    if plan:
        lines.append("以下价格由程序按证据层给出的锚点换算，是方案的参考价位，不是对股价的预测。")
        for leg, label in (("entry", "入场参考"), ("target", "目标参考"), ("stop", "止损参考")):
            spec = plan[leg]
            offset = spec["offset_pct"]
            sign = "+" if offset >= 0 else ""
            anchor = ANCHOR_LABEL.get(spec["anchor"], spec["anchor"])
            note = plan.get("notes", {}).get(leg)
            lines.append(
                f"- {label}：{spec['price']:.2f}（{anchor} {spec['anchor_price']:.2f}，偏移 {sign}{offset:g}%）"
                + (f"　{clean_text(note)}" if note else "")
            )
        ratio = plan["reward_risk"]
        comment = "，潜在风险大于潜在收益" if ratio < 1 else "，盈亏比偏低" if ratio < 1.5 else ""
        lines.append(f"- 参考盈亏比：{ratio:.2f} : 1（由程序计算{comment}）　建议仓位：{plan['position']}")
        sizing = plan.get("sizing")
        if isinstance(sizing, dict):
            cap_wan = sizing.get("capital", 100_000.0) / 10_000.0
            rp_pct = sizing.get("risk_pct", 0.01) * 100.0
            shares = int(sizing.get("suggested_shares") or 0)
            if shares > 0:
                limit_note = "，受单标的 20% 上限约束" if sizing.get("capped_by_limit") else ""
                lines.append(
                    f"- 仓位测算（按 {cap_wan:g} 万参考资金、单笔风险 {rp_pct:g}%）：建议 {shares} 股"
                    f"（约 {sizing['position_amount']:,.0f} 元，占资金 {sizing['position_pct']:.1f}%{limit_note}），"
                    f"触发止损预计亏损 {sizing['max_loss_amount']:,.0f} 元"
                )
            else:
                lines.append(
                    f"- 仓位测算（按 {cap_wan:g} 万参考资金、单笔风险 {rp_pct:g}%）："
                    "1 手（100 股）止损风险或占用资金超出风控限额，建议观望或缩窄止损区间"
                )
    elif decision["rating"] in ("减仓", "卖出"):
        lines.append("减仓与卖出评级不提供做多的入场方案。")
    elif decision["status"] == "conditional":
        lines.append("模型给出的价格方案没有通过程序校验，已撤下。请只参考上方的观察条件。")
    else:
        lines.append("当前状态不提供价格方案。")
    lines.append("")


def _validation_section(validation: dict, lines: list[str]) -> None:
    stats = validation.get("stats") or {}
    issues = validation.get("issues") or []
    kinds = stats.get("kinds") or {}
    lines += ["## 程序校验"]
    kind_text = "、".join(f"{KIND_LABEL[k]} {n} 条" for k, n in kinds.items() if k in KIND_LABEL)
    lines.append(f"- 论断共 {stats.get('kept', 0)} 条（{kind_text or '无'}），其中降级 {stats.get('downgraded', 0)} 条、删除 {stats.get('dropped', 0)} 条。")
    downgraded = stats.get("downgraded", 0)
    if validation.get("ok") and not downgraded:
        lines.append("- 全部论断的引用、数字与引文都已对照证据核对通过。")
    elif validation.get("ok"):
        lines.append(f"- 引用编号全部真实存在；其中 {downgraded} 条论断与证据对不上，已降级并在行内标明原因。")
    else:
        failed = [i for i in issues if i.get("severity") == "error"]
        lines.append(f"- 有 {len(failed)} 处问题在修复后仍未通过，结果已按程序规则修正：")
        for item in failed[:_MAX_LISTED_ISSUES]:
            lines.append(f"- {clean_text(item['location'])}：{clean_text(item['message'])}")
        if len(failed) > _MAX_LISTED_ISSUES:
            lines.append(f"- 其余 {len(failed) - _MAX_LISTED_ISSUES} 处从略")
    lines.append("- 以上核对由程序完成，只保证引用有据，不保证判断正确。本报告不构成投资建议。")
    lines.append("")


def render_final(doc: dict, context: dict) -> str:
    """研究总监的结构化结果 → 展示在详情页顶部的综合报告。

    context: stock_name / ts_code / evidence_level / validation / latest_trade_date / price_lag_days
    """
    decision = doc["decision"]
    lines: list[str] = ["## 综合结论"]
    meta = [
        f"**投资评级**：{decision['rating']}",
        f"**方案状态**：{STATUS_LABEL.get(decision['status'], decision['status'])}",
        f"**证据等级**：{LEVEL_LABEL.get(context.get('evidence_level', ''), '一般')}",
    ]
    if decision.get("horizon"):
        meta.append(f"**适用周期**：{clean_text(decision['horizon'])}")
    lines.append("　".join(meta))
    as_of = f"行情截至 {context.get('latest_trade_date') or '未知日期'}"
    if context.get("price_lag_days"):
        as_of += f"（落后最近交易日 {context['price_lag_days']} 天，结论的时效性受限）"
    lines += [as_of, "", clean_text(decision.get("thesis")), ""]

    factors = doc.get("factors") or []
    if factors:
        lines += ["## 核心驱动因素", *_claims(factors), ""]
    if doc.get("conflicts"):
        lines += ["## 多空分歧", *_lines(doc["conflicts"], clean_text), ""]
    cross_exam = context.get("cross_exam")
    if isinstance(cross_exam, dict) and not cross_exam.get("skipped"):
        lines.append("## 交叉质证与证伪条件（Deep 模式阶段隔离）")
        if cross_exam.get("summary"):
            lines.append(f"- **质证结论**：{clean_text(cross_exam['summary'])}")
        for d in (cross_exam.get("major_divergences") or [])[:3]:
            lines.append(
                f"- **分歧·{clean_text(d.get('topic'))}**：多方[{clean_text(d.get('bull_case'))}] vs 反方[{clean_text(d.get('bear_case'))}]"
            )
        for fcond in (cross_exam.get("falsification_conditions") or [])[:4]:
            lines.append(f"- **证伪条件**：{clean_text(fcond)}")
        lines.append("")
    conditions = doc.get("conditions") or []
    if conditions:
        lines += ["## 观察条件"]
        lines += [f"- **{CONDITION_LABEL.get(c['type'], c['type'])}**：{clean_text(c['text'])}" for c in conditions]
        lines.append("")
    scenarios = doc.get("scenarios") or []
    if scenarios:
        lines += ["## 情景推演"]
        for s in scenarios:
            basis = s.get("basis") or []
            cite = f"（依据：{'、'.join(basis)}）" if basis else ""
            lines.append(
                f"- **{clean_text(s['name'])}**（{PROBABILITY_LABEL.get(s['probability'], '可能性中等')}）："
                f"{clean_text(s['description'])}{cite}"
            )
        lines.append("")
    _plan_section(doc, lines)
    if doc.get("risks"):
        lines += ["## 风险提示", *_lines(doc["risks"], clean_text), ""]
    gaps = list(doc.get("gaps") or []) + list(context.get("missing") or [])
    if gaps:
        lines += ["## 证据缺口", *_lines(dict.fromkeys(gaps), clean_text), ""]
    _validation_section(context.get("validation") or {}, lines)
    return "\n".join(lines).strip()


def _md_to_safe_html(content: str | None) -> str:
    """将结构化报告 Markdown 确定性转换为安全 HTML（先行 HTML 转义，防 XSS）。"""
    if not content:
        return "<p class=\"muted\">暂无内容</p>"

    def _inline(text: str) -> str:
        esc = html.escape(text, quote=False)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        return re.sub(r"\*(.+?)\*", r"<em>\1</em>", esc)

    blocks: list[str] = []
    list_items: list[str] = []

    def _flush() -> None:
        if list_items:
            blocks.append("<ul>" + "".join(list_items) + "</ul>")
            list_items.clear()

    for line in str(content).splitlines():
        m_h = re.match(r"^(#{1,3})\s+(.+)$", line)
        if m_h:
            _flush()
            lvl = len(m_h.group(1))
            blocks.append(f"<h{lvl}>{_inline(m_h.group(2))}</h{lvl}>")
            continue
        m_li = re.match(r"^-\s+(.*)$", line)
        if m_li:
            list_items.append(f"<li>{_inline(m_li.group(1))}</li>")
            continue
        _flush()
        if line.strip():
            blocks.append(f"<p>{_inline(line)}</p>")
    _flush()
    return "\n".join(blocks)


def render_report_html(task_data: dict) -> str:
    """将已校验完成的股票分析任务渲染为离线可分享静态单页 HTML（零 LLM 调用）。"""
    stock_name = html.escape(str(task_data.get("stock_name") or task_data.get("ts_code") or "未知标的"))
    ts_code = html.escape(str(task_data.get("ts_code") or ""))
    depth_map = {"quick": "快速", "standard": "标准", "deep": "深度"}
    depth = html.escape(depth_map.get(str(task_data.get("analysis_depth") or ""), str(task_data.get("analysis_depth") or "")))
    created_at = html.escape(str(task_data.get("created_at") or ""))
    finished_at = html.escape(str(task_data.get("finished_at") or ""))

    result = task_data.get("result") or {}
    reports = task_data.get("agent_reports") or {}
    rec = str(result.get("recommendation") or "—")
    rec_esc = html.escape(rec)
    if any(k in rec for k in ("买入", "增持")):
        rec_bg, rec_fg = "#dcfce7", "#166534"
    elif any(k in rec for k in ("卖出", "减仓")):
        rec_bg, rec_fg = "#fee2e2", "#991b1b"
    else:
        rec_bg, rec_fg = "#fef3c7", "#92400e"

    final_html = _md_to_safe_html(result.get("final_report"))
    market_html = _md_to_safe_html(reports.get("market"))
    fund_html = _md_to_safe_html(reports.get("fundamentals"))
    news_html = _md_to_safe_html(reports.get("news"))
    cross_raw = reports.get("cross_exam")
    cross_section = f'<div class="section"><h2>交叉质证分析</h2>{_md_to_safe_html(cross_raw)}</div>' if cross_raw else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{stock_name}（{ts_code}）TaianQuant AI 投研报告</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'PingFang SC', 'Microsoft YaHei', -apple-system, sans-serif; color: #0f172a; background: #f8fafc; line-height: 1.75; padding: 28px 16px; }}
  .sheet {{ max-width: 960px; margin: 0 auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 36px 40px; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.05); }}
  .head {{ border-bottom: 2px solid #2563eb; padding-bottom: 14px; margin-bottom: 20px; }}
  h1 {{ font-size: 22px; font-weight: 700; color: #0f172a; }}
  .meta {{ font-size: 12px; color: #64748b; margin-top: 6px; display: flex; flex-wrap: wrap; gap: 14px; }}
  .badge {{ display: inline-block; padding: 5px 18px; border-radius: 999px; font-size: 15px; font-weight: 700; background: {rec_bg}; color: {rec_fg}; margin: 8px 0 14px; }}
  h2 {{ font-size: 17px; font-weight: 700; color: #1d4ed8; margin: 26px 0 10px; border-left: 4px solid #2563eb; padding-left: 10px; }}
  h3 {{ font-size: 14.5px; font-weight: 600; color: #1e293b; margin: 14px 0 6px; }}
  p {{ margin: 6px 0; font-size: 13.5px; color: #1e293b; }}
  ul {{ margin: 6px 0 10px 20px; font-size: 13.5px; }}
  li {{ margin: 4px 0; }}
  .section {{ border-top: 1px solid #e2e8f0; margin-top: 24px; padding-top: 8px; }}
  .muted {{ color: #94a3b8; font-style: italic; }}
  .foot {{ margin-top: 28px; padding-top: 12px; border-top: 1px dashed #cbd5e1; font-size: 11.5px; color: #64748b; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ border: none; box-shadow: none; padding: 12px; }} }}
</style>
</head>
<body>
<div class="sheet">
  <div class="head">
    <h1>{stock_name}（{ts_code}）AI 投研分析报告</h1>
    <div class="meta">
      <span>分析深度：{depth}</span>
      <span>提交时间：{created_at}</span>
      <span>完成时间：{finished_at or '—'}</span>
      <span>生成口径：TaianQuant 程序校验静态导出</span>
    </div>
  </div>
  <div class="badge">综合评级：{rec_esc}</div>
  <div>{final_html}</div>
  <div class="section"><h2>技术面分析</h2>{market_html}</div>
  <div class="section"><h2>基本面分析</h2>{fund_html}</div>
  <div class="section"><h2>消息面分析</h2>{news_html}</div>
  {cross_section}
  <div class="foot">免责声明：本报告由 TaianQuant 依据本地结构化行情与财务公告证据程序校验生成，仅作投研参考，不构成投资建议。</div>
</div>
</body>
</html>"""
