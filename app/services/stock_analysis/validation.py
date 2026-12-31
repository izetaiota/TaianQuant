"""程序校验 — 模型输出的每条论断都要对照证据核对

模型负责解读，程序负责把关。这里不调用任何模型，全部是确定性规则：

1. 引用的证据编号必须真实存在（带编号的证据只接受完全一致，不做模糊匹配——差一个数字就是另一份材料）。
2. 标成 fact 的论断必须引用事实类证据；只引用研报、帖子等观点类证据的，降为 opinion。
3. fact 论断里的具体数字必须能在所引证据中找到（允许末位舍入），否则降为 inference。
4. fact 论断附带的逐字引文必须确实出现在所引证据里，对不上的删除引文并降为 inference。
5. 价格方案只能用证据层给出的锚点加百分比偏移表达，由程序换算成价格，并检查 止损 < 入场 < 目标。
6. 有条件的方案必须带失效条件；禁止胜率、收益承诺一类表述。

「降级」和「删除」都是程序直接落到结果上的修改；标为 error 的问题需要模型再修一轮，
修完仍不通过的，按程序已做的修改定稿，并在结果里如实记录。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.services.stock_analysis.evidence import FACT_KINDS, Evidence, EvidencePack

ALLOWED_RATINGS = ("买入", "持有", "观望", "减仓", "卖出")
ALLOWED_STATUS = ("conditional", "observe", "no_plan")
ALLOWED_STANCE = ("bullish", "neutral", "bearish")
ALLOWED_WEIGHT = ("high", "medium", "low")
ALLOWED_PROBABILITY = ("high", "medium", "low")
ALLOWED_POSITIONS = ("轻仓", "半仓", "重仓")

# 各评级对应的倾向：评级与倾向矛盾说明结论本身没想清楚
_RATING_STANCE = {"买入": "bullish", "持有": "neutral", "观望": "neutral", "减仓": "bearish", "卖出": "bearish"}
# 模型可能写出的同义评级
_RATING_ALIASES = {
    "强烈买入": "买入", "强烈推荐": "买入", "增持": "买入", "逢低买入": "买入", "适度买入": "买入",
    "中性": "观望", "持有观望": "观望", "回避": "观望", "观望为主": "观望",
    "减持": "减仓", "卖出回避": "卖出", "强烈卖出": "卖出",
}

# 数字：带千分位的小数优先匹配，避免把 18,913.73 拆成两个数
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.,])(?P<num>-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)(?P<unit>\s*[%％亿万元倍成股])?"
)
# 只禁承诺与夸大的说法；「成交额翻倍」这类对已发生事实的描述不在此列
_BANNED_RE = re.compile(
    r"稳赚|必涨|必跌|保证收益|保证赚钱|保本|无风险|零风险|百分之百|稳赚不赔|十倍股|"
    r"(?:股价|价格|市值)\s*(?:有望|可能|将|会|预计|可以|能)?\s*(?:翻倍|翻番)|(?:有望|可能|将|会|预计|可以|能)\s*(?:翻倍|翻番)|"
    r"一定\s*(?:会|能)\s*(?:涨|赚|翻)|肯定\s*(?:会|能)\s*(?:涨|赚)|"
    r"(?:胜率|成功率|上涨概率|盈利概率)\s*[:：约大概为]?\s*\d+(?:\.\d+)?\s*[%％]|"
    r"(?:预期|预计|目标|保证)(?:收益|收益率|回报|涨幅|盈利)\s*[:：约达为]?\s*\d+(?:\.\d+)?\s*[%％]|"
    r"目标价[:：]?\s*\d"
)

_PUNCT_MAP = str.maketrans({"（": "(", "）": ")", "，": ",", "：": ":", "；": ";", "　": " "})


# ──────────────────────────────────────────────
# 基础工具
# ──────────────────────────────────────────────

def as_text(value) -> str:
    """把模型给的任意值收敛成一段干净的文字：非字符串返回空串。"""
    return value.strip() if isinstance(value, str) else ""


def as_str_list(value, *, limit: int = 12) -> list[str]:
    """把字符串或列表收敛成非空字符串列表。"""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        text = as_text(item)
        if text and text not in out:
            out.append(text)
    return out[:limit]


def normalize_for_match(text: str) -> str:
    """引文比对用的归一化：去掉全部空白，全角标点转半角。"""
    return "".join(text.translate(_PUNCT_MAP).split())


def parse_json(text: str) -> dict:
    """从模型输出里取出 JSON 对象，容忍代码围栏与尾随逗号。失败时抛 ValueError。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("模型没有返回内容")
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.MULTILINE).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型输出里没有找到 JSON 对象")
    body = cleaned[start:end + 1]
    body = re.sub(r",\s*([}\]])", r"\1", body)   # 尾随逗号
    import json
    try:
        doc = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败: {exc.msg}（位置 {exc.pos}）") from exc
    if not isinstance(doc, dict):
        raise ValueError("模型输出的 JSON 不是对象")
    return doc


def banned_phrases(text: str) -> list[str]:
    return sorted(set(match.group(0).strip() for match in _BANNED_RE.finditer(text or "")))


def strip_banned(text: str) -> str:
    """最后一道保险：修复后仍残留的违规表述直接替换掉。"""
    return _BANNED_RE.sub("〔违规表述已删除〕", text or "")


def _within_one_edit(a: str, b: str) -> bool:
    """两个字符串是否只差一个字符的增、删或改。"""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = 0
    differed = False
    while i < len(a) and j < len(b):
        if a[i] != b[j]:
            if differed:
                return False
            differed = True
            if len(a) == len(b):
                i += 1
        else:
            i += 1
        j += 1
    return True


def _fix_source_id(source_id: str, known: set[str]) -> str | None:
    """把模型写的证据编号对回真实编号。

    带编号的证据（如 e-report-3）只接受完全一致：差一个数字就是另一份材料，不能猜。
    不带编号的证据（如 m-price）容忍一处笔误，但有多个候选时同样不猜。
    """
    if source_id in known:
        return source_id
    lowered = source_id.strip().lower()
    for candidate in known:
        if candidate.lower() == lowered:
            return candidate
    unnumbered = [k for k in known if not k.rsplit("-", 1)[-1].isdigit()]
    hits = [k for k in unnumbered if _within_one_edit(k.lower(), lowered)]
    return hits[0] if len(hits) == 1 else None


def _number_value(num: str) -> float:
    return float(num.replace(",", ""))


def _decimals(num: str) -> int:
    return len(num.split(".", 1)[1]) if "." in num else 0


def _needs_check(num: str, unit: str | None) -> bool:
    """是否属于必须核对的「具体数字」。

    小整数多半是条数、天数这类计数（如「近 5 日」「3 连板」），在证据里到处都有，核对没有意义；
    带小数点的、三位数以上的、带单位（% 亿 万元）的才是可能被编造的数值。
    """
    digits = num.replace(",", "").lstrip("-")
    value = float(digits)
    return "." in num or len(digits) >= 3 or value > 100 or bool(unit)


def _number_index(text: str) -> tuple[list[float], list[float]]:
    """证据里出现的数字，分两份：全部数字，以及其中处于百分比语境的数字。

    百分比语境指紧跟 % 的数字，或所在表格列的表头含 % 的数字（证据里的财务表把单位写在表头）。
    """
    values: list[float] = []
    percents: list[float] = []
    header: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", stripped):
            continue                           # 表头与数据之间的分隔线（一串短横线），不影响表头
        if " | " not in line:
            header = []                       # 表格结束
            cells = [line]
        elif not _NUM_RE.search(line):
            header = [cell.strip() for cell in line.split(" | ")]   # 表头行：分栏且不含数字
            continue
        else:
            cells = line.split(" | ")
        for idx, cell in enumerate(cells):
            in_percent_column = bool(header) and idx < len(header) and "%" in header[idx]
            for match in _NUM_RE.finditer(cell):
                value = abs(_number_value(match.group("num")))
                values.append(value)
                if in_percent_column or (match.group("unit") or "").strip() in ("%", "％"):
                    percents.append(value)
    return values, percents


def _number_found(value: float, pool: list[float], decimals: int) -> bool:
    """按论断自身的精度比较：证据数字四舍五入到同样的小数位后必须恰好等于论断里的数。

    1.9 能对上 1.89，1458.7 能对上 1458.68；3.5 对不上 3.38，1465 对不上 1458.68。
    """
    half_unit = 0.5 * 10 ** (-decimals)
    return any(abs(value - other) <= half_unit + 1e-9 for other in pool)


def unsupported_numbers(claim: str, evidence_text: str) -> list[float]:
    """返回论断中在证据里找不到依据的具体数字。

    论断里带 % 的数字只在证据的百分比语境里找：一张几十行的行情表里几乎任何小数都能碰上，
    不分语境的话这条核对等于没有。
    """
    values, percents = _number_index(evidence_text)
    missing = []
    for match in _NUM_RE.finditer(claim):
        num, unit = match.group("num"), (match.group("unit") or "").strip()
        if not _needs_check(num, unit):
            continue
        value = abs(_number_value(num))
        pool = percents if unit in ("%", "％") else values
        if not _number_found(value, pool, _decimals(num)):
            missing.append(value)
    return missing


# ──────────────────────────────────────────────
# 校验结果
# ──────────────────────────────────────────────

@dataclass
class Issue:
    code: str
    severity: str      # error = 需要模型修复；fixed = 程序已自动修正；warning = 仅提示
    location: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ClaimStats:
    total: int = 0
    kept: int = 0
    downgraded: int = 0
    dropped: int = 0
    unknown_sources: int = 0
    bad_quotes: int = 0
    bad_numbers: int = 0
    kinds: dict[str, int] = field(default_factory=dict)
    cited_ids: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        return {
            **asdict(self), "cited_ids": sorted(self.cited_ids),
        }


@dataclass
class ValidationReport:
    ok: bool
    issues: list[Issue]
    stats: ClaimStats
    evidence_level: str = ""
    # 修复历史：每一轮修复之前模型输出里的问题。定稿里已经看不到这些，但事后要知道模型出过什么错
    history: list[dict] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "evidence_level": self.evidence_level,
            "stats": self.stats.to_dict(),
            "issues": [i.to_dict() for i in self.issues],
            "history": self.history,
        }


# ──────────────────────────────────────────────
# 论断校验
# ──────────────────────────────────────────────

def validate_claims(
    claims,
    by_id: dict[str, Evidence],
    location: str,
    issues: list[Issue],
    stats: ClaimStats,
    *,
    carry: tuple[str, ...] = (),
) -> list[dict]:
    """逐条核对论断，返回保留下来的论断（已应用降级与修正）。

    carry 列出需要原样带到结果里的附加字段（如驱动因素的方向），取值为空时丢弃该字段。
    """
    kept: list[dict] = []
    known = set(by_id)
    if not isinstance(claims, list):
        if claims is not None:
            issues.append(Issue("shape", "error", location, "该字段应为数组"))
        return kept

    for idx, raw in enumerate(claims):
        where = f"{location}[{idx}]"
        if not isinstance(raw, dict):
            issues.append(Issue("shape", "error", where, "论断应为对象"))
            continue
        claim = as_text(raw.get("claim"))
        stats.total += 1
        if not claim:
            issues.append(Issue("empty_claim", "error", where, "论断文字为空"))
            stats.dropped += 1
            continue
        claim = _clean_text(claim, where, issues)
        if not claim:
            stats.dropped += 1
            continue

        # 1. 证据编号必须真实存在
        fixed_ids: list[str] = []
        unknown: list[str] = []
        for source_id in as_str_list(raw.get("source_ids")):
            real = _fix_source_id(source_id, known)
            if real is None:
                unknown.append(source_id)
            elif real not in fixed_ids:
                fixed_ids.append(real)
            if real and real != source_id:
                issues.append(Issue("source_typo", "fixed", where, f"证据编号 {source_id} 更正为 {real}"))
        if unknown:
            stats.unknown_sources += len(unknown)
            issues.append(Issue(
                "unknown_source", "error", where,
                f"引用了不存在的证据编号 {'、'.join(unknown)}，该论断已删除",
            ))
            stats.dropped += 1
            continue

        kind = as_text(raw.get("kind")) or "inference"
        if kind not in ("fact", "opinion", "inference"):
            issues.append(Issue("bad_kind", "fixed", where, f"未知的论断性质「{kind}」，按 inference 处理"))
            kind = "inference"

        if not fixed_ids:
            if kind == "fact":
                # 没有出处的事实不能成立，降为推断而不是删除：内容本身可能只是漏写了编号
                issues.append(Issue("no_source", "fixed", where, "fact 论断没有引用任何证据，已降为 inference"))
                kind = "inference"
                stats.downgraded += 1
            stats.kinds[kind] = stats.kinds.get(kind, 0) + 1
            kept.append(_entry(raw, claim, kind, [], None, where, issues, carry, note=_NOTE_NO_SOURCE))
            stats.kept += 1
            continue

        stats.cited_ids.update(fixed_ids)
        cited_text = "\n".join(by_id[s].content for s in fixed_ids)
        cited_kinds = {by_id[s].kind for s in fixed_ids}
        quote = as_text(raw.get("quote")) or None

        note = None
        # 2. fact 必须有事实类证据支撑
        if kind == "fact" and not (cited_kinds & FACT_KINDS):
            issues.append(Issue(
                "fact_on_opinion", "fixed", where,
                f"该论断只引用了观点类证据（{'、'.join(fixed_ids)}），已由 fact 降为 opinion",
            ))
            kind, quote, note = "opinion", None, _NOTE_OPINION_ONLY
            stats.downgraded += 1

        # 3. fact 里的具体数字必须来自证据
        if kind == "fact":
            missing = unsupported_numbers(claim, cited_text)
            if missing:
                stats.bad_numbers += len(missing)
                issues.append(Issue(
                    "number_mismatch", "fixed", where,
                    "数字 " + "、".join(f"{v:g}" for v in missing) + f" 不在所引证据（{'、'.join(fixed_ids)}）中，已由 fact 降为 inference",
                ))
                kind, quote, note = "inference", None, _NOTE_NUMBER
                stats.downgraded += 1

        # 4. 引文必须逐字出现
        if quote:
            wanted = normalize_for_match(quote)
            if not any(wanted in normalize_for_match(by_id[s].content) for s in fixed_ids):
                stats.bad_quotes += 1
                issues.append(Issue("quote_mismatch", "fixed", where, "引文与所引证据原文对不上，已删除引文"))
                quote = None
                if kind == "fact":
                    kind, note = "inference", _NOTE_QUOTE
                    stats.downgraded += 1

        stats.kinds[kind] = stats.kinds.get(kind, 0) + 1
        stats.kept += 1
        kept.append(_entry(raw, claim, kind, fixed_ids, quote, where, issues, carry, note=note))
    return kept


# 降级原因：随论断保存并展示，读者要能看出哪条论断与证据对不上
_NOTE_NO_SOURCE = "未引用证据"
_NOTE_OPINION_ONLY = "只有观点类证据支持"
_NOTE_NUMBER = "数字未在所引证据中找到"
_NOTE_QUOTE = "引文与原文不符"


def _entry(raw: dict, claim: str, kind: str, source_ids: list[str], quote: str | None,
           where: str, issues: list[Issue], carry: tuple[str, ...], note: str | None = None) -> dict:
    entry = {"claim": claim, "kind": kind, "source_ids": source_ids, "quote": quote,
             "weight": _weight(raw, where, issues)}
    if note:
        entry["note"] = note
    for name in carry:
        value = as_text(raw.get(name))
        if value:
            entry[name] = value
    return entry


def _weight(raw: dict, where: str, issues: list[Issue]) -> str:
    weight = as_text(raw.get("weight")) or "medium"
    if weight not in ALLOWED_WEIGHT:
        issues.append(Issue("bad_weight", "fixed", where, f"未知的权重「{weight}」，按 medium 处理"))
        return "medium"
    return weight


def _clean_text(text: str, where: str, issues: list[Issue]) -> str:
    """先检查违规表述（记 error，交给修复轮），再去掉残留的。

    顺序不能反：先清洗再检查，等于什么都没查到。
    """
    for phrase in banned_phrases(text):
        issues.append(Issue("banned_phrase", "error", where, f"包含不允许的表述「{phrase}」"))
    return strip_banned(text)


def _clean_list(values, where: str, issues: list[Issue]) -> list[str]:
    return [_clean_text(t, f"{where}[{idx}]", issues) for idx, t in enumerate(as_str_list(values))]


# ──────────────────────────────────────────────
# 分析师输出
# ──────────────────────────────────────────────

DIMENSION_TITLES = {"market": "技术面", "fundamentals": "基本面", "news": "消息面"}


def validate_analyst(doc: dict, by_id: dict[str, Evidence], dimension: str) -> tuple[dict, ValidationReport]:
    issues: list[Issue] = []
    stats = ClaimStats()

    stance = as_text(doc.get("stance")) or "neutral"
    if stance not in ALLOWED_STANCE:
        issues.append(Issue("bad_stance", "fixed", "stance", f"未知的倾向「{stance}」，按 neutral 处理"))
        stance = "neutral"
    summary = _clean_text(as_text(doc.get("summary")), "summary", issues)
    if not summary:
        issues.append(Issue("empty_summary", "error", "summary", "缺少一句话结论"))

    points = validate_claims(doc.get("points"), by_id, "points", issues, stats)
    if not points:
        issues.append(Issue("no_points", "error", "points", "没有任何可核实的论断"))
    elif stats.kinds.get("fact", 0) < 2:
        issues.append(Issue("few_facts", "error", "points", "fact 论断少于 2 条，结论缺乏事实支撑"))

    risks = _clean_list(doc.get("risks"), "risks", issues)
    if not risks:
        issues.append(Issue("no_risks", "error", "risks", "没有列出任何风险"))
    gaps = as_str_list(doc.get("gaps"))

    clean = {
        "dimension": dimension, "stance": stance, "summary": summary,
        "points": points, "risks": risks, "gaps": gaps,
    }
    return clean, ValidationReport(ok=not any(i.severity == "error" for i in issues), issues=issues, stats=stats)


# ──────────────────────────────────────────────
# 研究总监输出
# ──────────────────────────────────────────────

def compute_position_sizing(
    entry: float,
    stop: float,
    *,
    capital: float = 100_000.0,
    risk_pct: float = 0.01,
    max_position_pct: float = 0.20,
) -> dict[str, Any]:
    """固定比例风险仓位测算（A 股按 100 股整手向下取整，单标的上限 20%）。"""
    risk_per_share = max(entry - stop, 0.0)
    if entry <= 0 or risk_per_share <= 0 or capital <= 0:
        return {
            "capital": capital,
            "risk_pct": risk_pct,
            "max_position_pct": max_position_pct,
            "suggested_shares": 0,
            "position_amount": 0.0,
            "position_pct": 0.0,
            "max_loss_amount": 0.0,
            "capped_by_limit": False,
        }
    risk_budget = capital * risk_pct
    raw_by_risk = risk_budget / risk_per_share
    raw_by_cap = (capital * max_position_pct) / entry
    capped = raw_by_risk > raw_by_cap
    shares = int(min(raw_by_risk, raw_by_cap) // 100) * 100
    pos_amt = round(shares * entry, 2)
    return {
        "capital": round(capital, 2),
        "risk_pct": risk_pct,
        "max_position_pct": max_position_pct,
        "suggested_shares": shares,
        "position_amount": pos_amt,
        "position_pct": round(pos_amt / capital * 100, 1),
        "max_loss_amount": round(shares * risk_per_share, 2),
        "capped_by_limit": capped,
    }


def resolve_price_plan(
    plan,
    anchors: dict[str, float],
    issues: list[Issue],
    *,
    capital: float = 100_000.0,
    risk_pct: float = 0.01,
) -> dict | None:
    """把「锚点 + 偏移」换算成价格，并检查 止损 < 入场 < 目标。任何一项不成立返回 None。"""
    if not isinstance(plan, dict):
        issues.append(Issue("plan_shape", "error", "price_plan", "价格方案应为对象"))
        return None
    legs: dict[str, dict] = {}
    for leg, label in (("entry", "入场参考"), ("target", "目标参考"), ("stop", "止损参考")):
        spec = plan.get(leg)
        if not isinstance(spec, dict):
            issues.append(Issue("plan_leg_missing", "error", f"price_plan.{leg}", f"缺少{label}"))
            return None
        anchor = as_text(spec.get("anchor"))
        if anchor not in anchors:
            issues.append(Issue(
                "plan_anchor", "error", f"price_plan.{leg}",
                f"{label}使用的锚点「{anchor or '空'}」不可用，只能用：{'、'.join(anchors)}",
            ))
            return None
        try:
            offset = float(spec.get("offset_pct", 0) or 0)
        except (TypeError, ValueError):
            offset = 0.0
            issues.append(Issue("plan_offset", "fixed", f"price_plan.{leg}", "偏移不是数字，按 0 处理"))
        if abs(offset) > 30:
            issues.append(Issue("plan_offset_range", "error", f"price_plan.{leg}", "偏移幅度超过 ±30%，不合常理"))
            return None
        price = round(anchors[anchor] * (1 + offset / 100), 2)
        legs[leg] = {"anchor": anchor, "anchor_price": anchors[anchor], "offset_pct": offset, "price": price}

    if not legs["stop"]["price"] < legs["entry"]["price"] < legs["target"]["price"]:
        issues.append(Issue(
            "plan_order", "error", "price_plan",
            f"价格方案不成立（止损 {legs['stop']['price']}、入场 {legs['entry']['price']}、目标 {legs['target']['price']}）："
            "止损价必须低于入场价，目标价必须高于入场价",
        ))
        return None
    risk = legs["entry"]["price"] - legs["stop"]["price"]
    position = as_text(plan.get("position")) or "轻仓"
    if position not in ALLOWED_POSITIONS:
        position = "轻仓"
    notes = {leg: _clean_text(as_text((plan.get(leg) or {}).get("note")), f"price_plan.{leg}.note", issues) for leg in legs}
    sizing = compute_position_sizing(
        legs["entry"]["price"], legs["stop"]["price"], capital=capital, risk_pct=risk_pct,
    )
    out_plan: dict[str, Any] = {
        **legs,
        "reward_risk": round((legs["target"]["price"] - legs["entry"]["price"]) / risk, 2),
        "position": position,
        "notes": notes,
        "sizing": sizing,
    }
    # 可选第 7 要素扩展：追高上限 max_entry（未传或不可用时温和降级为提示或由 Space/Risk 反推）
    raw_max_entry = plan.get("max_entry")
    if isinstance(raw_max_entry, dict) and as_text(raw_max_entry.get("anchor")) in anchors:
        try:
            me_offset = float(raw_max_entry.get("offset_pct", 0) or 0)
            if abs(me_offset) <= 30:
                me_anchor = as_text(raw_max_entry.get("anchor"))
                me_price = round(anchors[me_anchor] * (1 + me_offset / 100), 2)
                if me_price >= legs["entry"]["price"]:
                    out_plan["max_entry"] = {
                        "anchor": me_anchor,
                        "anchor_price": anchors[me_anchor],
                        "offset_pct": me_offset,
                        "price": me_price,
                        "note": _clean_text(as_text(raw_max_entry.get("note")), "price_plan.max_entry.note", issues),
                    }
        except (TypeError, ValueError):
            pass
    elif legs["target"]["price"] > legs["stop"]["price"]:
        out_plan["max_entry_k2"] = round((legs["target"]["price"] + 2.0 * legs["stop"]["price"]) / 3.0, 2)
    return out_plan


def _normalize_condition_type(raw: str, text: str = "") -> str | None:
    """判断条件类型：trigger / invalidation / early_exit / trailing_stop。"""
    lowered = raw.lower().strip()
    if any(k in lowered for k in ("early_exit", "提前离场", "大盘转坏")):
        return "early_exit"
    if any(k in lowered for k in ("trailing", "保护", "止盈上移")):
        return "trailing_stop"
    if any(k in lowered for k in ("invalid", "失效", "止损", "否定")) or raw in ("卖出", "离场", "认错"):
        return "invalidation"
    if any(k in lowered for k in ("trigger", "confirm", "触发", "确认", "成立", "满足")) or raw in ("买入", "入场"):
        return "trigger"
    if raw.strip():
        return None   # 写了 type 但看不懂，不猜
    if any(k in text for k in ("提前离场", "大盘转坏", "大盘先坏")):
        return "early_exit"
    if any(k in text for k in ("保护位", "上移止盈", "移动止盈")):
        return "trailing_stop"
    if any(k in text for k in ("失效", "止损", "跌破", "跌穿", "下破")):
        return "invalidation"
    return "trigger" if text.strip() else None


def merge_stats(parts: list[ClaimStats | None]) -> ClaimStats:
    """把多位分析师与总监各自的引用统计合成一份，用于评定整体证据等级。"""
    merged = ClaimStats()
    for part in parts:
        if part is None:
            continue
        for name in ("total", "kept", "downgraded", "dropped", "unknown_sources", "bad_quotes", "bad_numbers"):
            setattr(merged, name, getattr(merged, name) + getattr(part, name))
        for kind, n in part.kinds.items():
            merged.kinds[kind] = merged.kinds.get(kind, 0) + n
        merged.cited_ids |= part.cited_ids
    return merged


def compute_evidence_level(stats: ClaimStats, pack: EvidencePack, *, plan_valid: bool | None) -> str:
    """证据等级由程序评定，不让模型自评。

    两部分：数据覆盖（六个方面各占一份：行情、估值、财务、资金行为、第三方观点、公司事件）
    与引用质量（保留下来的论断里有多少没被降级）。没有行情数据、或行情明显滞后，一律评为 weak。
    """
    if not pack.latest_trade_date:
        return "weak"
    have = {item.id for item in pack.items}
    groups = (
        ("m-price",), ("f-valuation",), ("f-fina", "f-cashflow", "f-statement"),
        ("m-flow", "m-limit", "e-lhb"), ("m-report-summary", "e-report", "e-douyin", "e-x"),
        ("e-holder", "e-unlock", "e-forecast", "e-notice", "e-dzjy", "e-dividend"),
    )
    coverage = sum(
        1 for group in groups
        if any(any(h == g or h.startswith(g + "-") for h in have) for g in group)
    )
    quality = (stats.kept - stats.downgraded) / stats.kept if stats.kept else 0.0
    score = coverage / len(groups) * 60 + quality * 40
    if plan_valid is False:
        score -= 10
    if stats.kept == 0 or pack.price_lag_days >= 5:
        return "weak"
    if score >= 75 and stats.downgraded == 0 and pack.price_lag_days == 0:
        return "strong"
    return "moderate" if score >= 45 else "weak"


def validate_director(
    doc: dict, pack: EvidencePack, analyst_stats: ClaimStats | None = None,
) -> tuple[dict, ValidationReport]:
    issues: list[Issue] = []
    stats = ClaimStats()
    by_id = pack.by_id

    # ── 结论 ──────────────────────────────────────
    decision = doc.get("decision") if isinstance(doc.get("decision"), dict) else {}
    rating = as_text(decision.get("rating"))
    rating = _RATING_ALIASES.get(rating, rating)
    if rating not in ALLOWED_RATINGS:
        issues.append(Issue("bad_rating", "error", "decision.rating",
                            f"投资评级「{rating or '空'}」不在可选范围内（{'/'.join(ALLOWED_RATINGS)}）"))
        rating = "观望"
    stance = as_text(decision.get("stance")) or _RATING_STANCE[rating]
    if stance not in ALLOWED_STANCE:
        stance = _RATING_STANCE[rating]
        issues.append(Issue("bad_stance", "fixed", "decision.stance", "未知的倾向，按评级推定"))
    elif stance != _RATING_STANCE[rating] and rating != "持有":
        issues.append(Issue(
            "stance_conflict", "error", "decision.stance",
            f"评级「{rating}」与倾向「{stance}」相互矛盾",
        ))
    status = as_text(decision.get("status"))
    if status not in ALLOWED_STATUS:
        status = "conditional" if doc.get("price_plan") else "observe"
        issues.append(Issue("bad_status", "fixed", "decision.status", f"未知的方案状态，按 {status} 处理"))
    if rating == "买入" and status != "conditional":
        issues.append(Issue("buy_without_plan", "error", "decision",
                            "买入评级必须同时给出有条件的方案（status = conditional）"))
    thesis = _clean_text(as_text(decision.get("thesis")), "decision.thesis", issues)
    if not thesis:
        issues.append(Issue("empty_thesis", "error", "decision.thesis", "缺少核心判断"))
    horizon = _clean_text(as_text(decision.get("horizon")), "decision.horizon", issues)

    # ── 驱动因素 ──────────────────────────────────
    factors = validate_claims(doc.get("factors"), by_id, "factors", issues, stats, carry=("direction",))
    if not factors:
        issues.append(Issue("no_factors", "error", "factors", "没有列出任何核心驱动因素"))
    for f in factors:
        if f.get("direction") not in ("positive", "negative", "uncertain"):
            f["direction"] = "uncertain"
    conflicts = _clean_list(doc.get("conflicts"), "conflicts", issues)

    # ── 观察条件 ──────────────────────────────────
    conditions: list[dict] = []
    raw_conditions = doc.get("conditions")
    for idx, raw in enumerate(raw_conditions if isinstance(raw_conditions, list) else []):
        where = f"conditions[{idx}]"
        text = _clean_text(as_text(raw.get("text") if isinstance(raw, dict) else raw), where, issues)
        if not text:
            continue
        raw_type = as_text(raw.get("type")) if isinstance(raw, dict) else ""
        ctype = _normalize_condition_type(raw_type, text)
        if ctype is None:
            ctype = "trigger"
            issues.append(Issue("bad_condition_type", "fixed", where, "无法判断条件的类型，按触发条件处理"))
        elif not raw_type.strip():
            issues.append(Issue("condition_type_inferred", "warning", where,
                                f"未写 type，按条件文字推断为{'失效' if ctype == 'invalidation' else '触发'}条件"))
        conditions.append({"type": ctype, "text": text})
    has_trigger = any(c["type"] == "trigger" for c in conditions)
    has_invalidation = any(c["type"] == "invalidation" for c in conditions)
    if status == "conditional":
        if not has_invalidation:
            issues.append(Issue("no_invalidation", "error", "conditions", "有条件的方案必须写明什么情况下方案失效"))
        if not has_trigger:
            issues.append(Issue("no_trigger", "error", "conditions", "有条件的方案必须写明什么信号出现时才行动"))
    elif status == "observe" and not conditions:
        issues.append(Issue("no_condition", "error", "conditions", "观察状态也应说明观察什么"))

    # ── 情景推演 ──────────────────────────────────
    scenarios: list[dict] = []
    raw_scenarios = doc.get("scenarios")
    for idx, raw in enumerate(raw_scenarios if isinstance(raw_scenarios, list) else []):
        where = f"scenarios[{idx}]"
        if not isinstance(raw, dict):
            continue
        description = _clean_text(as_text(raw.get("description")), f"{where}.description", issues)
        if not description:
            continue
        name = _clean_text(as_text(raw.get("name")), f"{where}.name", issues) or f"情景 {idx + 1}"
        probability = as_text(raw.get("probability")) or "medium"
        if probability not in ALLOWED_PROBABILITY:
            probability = "medium"
            issues.append(Issue("bad_probability", "fixed", f"{where}.probability",
                                "可能性只能是 high / medium / low，按 medium 处理"))
        basis = [s for s in as_str_list(raw.get("basis")) if s in by_id]
        scenarios.append({"name": name, "probability": probability, "description": description, "basis": basis})
    if len(scenarios) < 2:
        issues.append(Issue("few_scenarios", "error", "scenarios", "情景推演少于 2 种，没有覆盖不利情形"))

    # ── 价格方案：只有有条件的做多方案才能有 ──────
    plan: dict | None = None
    raw_plan = doc.get("price_plan")
    plan_requested = status == "conditional" and rating not in ("减仓", "卖出")
    if not plan_requested:
        if raw_plan:
            reason = ("减仓与卖出评级不提供做多入场方案" if status == "conditional"
                      else "只有有条件的方案才能带价格方案")
            issues.append(Issue("plan_not_allowed", "fixed", "price_plan", f"{reason}，已忽略"))
    else:
        plan = resolve_price_plan(raw_plan, pack.anchors, issues) if raw_plan else None
        if plan is None and not any(i.code.startswith("plan_") for i in issues):
            issues.append(Issue("plan_missing", "error", "price_plan", "有条件的方案必须给出价格方案"))
    plan_valid = (plan is not None) if plan_requested else None

    risks = _clean_list(doc.get("risks"), "risks", issues)
    if not risks:
        issues.append(Issue("no_risks", "error", "risks", "没有列出任何风险"))
    gaps = as_str_list(doc.get("gaps"))

    clean = {
        "decision": {"status": status, "rating": rating, "stance": stance, "horizon": horizon, "thesis": thesis},
        "factors": factors, "conflicts": conflicts, "conditions": conditions,
        "scenarios": scenarios, "price_plan": plan, "risks": risks, "gaps": gaps,
    }

    # 证据等级综合三位分析师与总监自己的引用质量
    merged = merge_stats([stats, analyst_stats])
    level = compute_evidence_level(merged, pack, plan_valid=plan_valid)
    errors = [i for i in issues if i.severity == "error"]
    return clean, ValidationReport(ok=not errors, issues=issues, stats=merged, evidence_level=level)


def validate_cross_exam(doc: dict, by_id: dict[str, Any]) -> tuple[dict, ValidationReport]:
    """校验深度研判阶段隔离的交叉质证输出（去重分歧点 + 反方论断引用核对 + 强制证伪条件）。"""
    issues: list[Issue] = []
    stats = ClaimStats()

    summary = _clean_text(as_text(doc.get("summary")), "cross_exam.summary", issues)

    divergences: list[dict] = []
    seen_topics: set[str] = set()
    raw_divs = doc.get("major_divergences")
    for idx, raw in enumerate(raw_divs if isinstance(raw_divs, list) else []):
        if not isinstance(raw, dict):
            continue
        where = f"major_divergences[{idx}]"
        topic = _clean_text(as_text(raw.get("topic")), f"{where}.topic", issues)
        bull = _clean_text(as_text(raw.get("bull_case")), f"{where}.bull_case", issues)
        bear = _clean_text(as_text(raw.get("bear_case")), f"{where}.bear_case", issues)
        if not topic or topic in seen_topics or (not bull and not bear):
            continue
        seen_topics.add(topic)
        sids = [s for s in as_str_list(raw.get("source_ids")) if s in by_id]
        divergences.append({
            "topic": topic,
            "bull_case": bull or "—",
            "bear_case": bear or "—",
            "source_ids": sids,
        })
        if len(divergences) >= 4:
            break

    challenges = validate_claims(
        doc.get("key_challenges"),
        by_id,
        "key_challenges",
        issues,
        stats,
        carry=("target_dimension",),
    )
    for ch in challenges:
        if ch.get("target_dimension") not in ("market", "fundamentals", "news"):
            ch["target_dimension"] = "market"

    falsifications = list(dict.fromkeys(_clean_list(doc.get("falsification_conditions"), "falsification_conditions", issues)))[:4]
    if not falsifications:
        issues.append(Issue("no_falsification", "error", "falsification_conditions", "交叉质证必须给出至少 1 条可观测的证伪条件"))

    blind_spots = list(dict.fromkeys(_clean_list(doc.get("blind_spots"), "blind_spots", issues)))[:4]
    if not divergences and not challenges:
        issues.append(Issue("empty_cross_exam", "error", "cross_exam", "交叉质证未产出任何分歧点或反方挑战论断"))

    clean = {
        "skipped": False,
        "external_tools_allowed": False,
        "summary": summary or "已完成多维度反方交叉质证",
        "major_divergences": divergences,
        "key_challenges": challenges,
        "falsification_conditions": falsifications,
        "blind_spots": blind_spots,
    }
    errors = [i for i in issues if i.severity == "error"]
    return clean, ValidationReport(ok=not errors, issues=issues, stats=stats)
