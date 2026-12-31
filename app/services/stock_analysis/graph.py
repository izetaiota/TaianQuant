"""LangGraph 编排图 — 三位分析师并行 → 研究总监

三位分析师互不依赖，同一时间各自运行；全部结束后进入研究总监。
并行节点各自写各自的字段，只有 errors 用追加方式合并。
"""
import logging

from app.services.stock_analysis.agents import (
    ANALYST_TYPES,
    AnalysisState,
    cross_exam_node,
    fundamentals_analyst_node,
    market_analyst_node,
    news_analyst_node,
    research_manager_node,
)

logger = logging.getLogger(__name__)

_NODES = {
    "market": market_analyst_node,
    "fundamentals": fundamentals_analyst_node,
    "news": news_analyst_node,
}


def build_analysis_graph():
    """构建并编译 LangGraph 分析图"""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        raise RuntimeError("请安装 langgraph: pip install langgraph>=0.2.0")

    graph = StateGraph(AnalysisState)
    for dimension, node in _NODES.items():
        graph.add_node(f"{dimension}_analyst", node)
    graph.add_node("cross_exam", cross_exam_node)
    graph.add_node("research_manager", research_manager_node)

    for dimension in ANALYST_TYPES:
        graph.add_edge(START, f"{dimension}_analyst")
        graph.add_edge(f"{dimension}_analyst", "cross_exam")
    graph.add_edge("cross_exam", "research_manager")
    graph.add_edge("research_manager", END)
    return graph.compile()


# 单例编译（懒加载，避免 import 时就加载）
_compiled_graph = None


def get_analysis_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_analysis_graph()
    return _compiled_graph
