"""AI 股票分析 — 常量与配置"""
from typing import Final

# 分析深度 → 模型单次输出的最大 Token 数
DEPTH_MAX_TOKENS: dict[str, int] = {
    "quick": 2048,
    "standard": 4096,
    "deep": 8192,
}

# 分析深度 → 冻结证据预算（参考 easy-stock：提交时冻结预算，控制日线行数、研报条数与总字符预算）
DEPTH_EVIDENCE_BUDGET: dict[str, dict[str, int]] = {
    "quick": {
        "daily_bars": 60,
        "table_rows": 15,
        "max_reports": 4,
        "max_posts": 2,
        "item_chars": 2200,
        "max_total_chars": 4000,
    },
    "standard": {
        "daily_bars": 100,
        "table_rows": 35,
        "max_reports": 8,
        "max_posts": 4,
        "item_chars": 4500,
        "max_total_chars": 12000,
    },
    "deep": {
        "daily_bars": 300,
        "table_rows": 50,
        "max_reports": 12,
        "max_posts": 6,
        "item_chars": 6000,
        "max_total_chars": 24000,
    },
}


def get_depth_budget(depth: str | None) -> dict[str, int]:
    """返回指定深度档位的只读冻结预算副本。"""
    key = depth if depth in DEPTH_EVIDENCE_BUDGET else "standard"
    return dict(DEPTH_EVIDENCE_BUDGET[key])

# 支持的分析师维度
ANALYST_TYPES: Final[list[str]] = ["market", "fundamentals", "news"]

# 并行分析时进度条上各维度的先后顺序
ANALYST_ORDER: Final[list[str]] = ["market", "fundamentals", "news"]

# 各维度标签（用于进度与报告标题）
ANALYST_STEP_LABELS: dict[str, str] = {
    "market": "技术面分析",
    "fundamentals": "基本面分析",
    "news": "消息面分析",
    "cross_exam": "交叉质证",
    "research_manager": "综合研判",
}

# 输出不合规时，最多让模型修复几次
MAX_REPAIR_ROUNDS: Final[int] = 1

# 各步骤进度区间。
# 键名必须是前端认识的那几个（init / data_fetch / market / fundamentals / news / research_manager / done）：
# 前端按步骤顺序号判断「是否已完成」，出现未知步骤名会让整个步骤条显示异常。
# 三位分析师并行执行，共用 analysts 这一段区间。
PROGRESS_RANGES: dict[str, tuple[int, int]] = {
    "init": (0, 5),
    "data_fetch": (5, 35),
    "analysts": (35, 70),
    "market": (35, 70),
    "fundamentals": (35, 70),
    "news": (35, 70),
    "research_manager": (70, 92),
    "finalize": (92, 100),
}
