"""TaianQuant 只读 MCP（Model Context Protocol）服务端（JSON-RPC 2.0 over stdio）

为 Claude Desktop / Cursor / Antigravity 等外部 AI 客户端提供只读投研数据接口：
- 仅暴露只读查询工具（readOnlyHint=True），绝不修改数据库、不下单、不触发写任务；
- 启动方式：./venv/bin/python -m app.mcp_server
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, or_, select

from app.services.tool_contract import (
    ToolContract,
    ToolContractRegistry,
    get_readonly_tool_cache,
)

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "taianquant-readonly-mcp", "version": "0.1.0"}

_RAW_TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_stocks",
        "description": "按代码、简称或关键字搜索 A 股基础信息（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "股票代码或名称关键字，如 600519 或 茅台"},
                "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50},
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "get_stock_daily",
        "description": "获取指定股票最近 N 个交易日的日线 OHLCV 与涨跌幅（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "description": "TS 代码，如 600519.SH"},
                "days": {"type": "integer", "default": 60, "minimum": 1, "maximum": 250},
            },
            "required": ["ts_code"],
        },
    },
    {
        "name": "get_index_daily",
        "description": "获取主要指数最近 N 个交易日走势（默认上证指数 000001.SH）（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "default": "000001.SH"},
                "days": {"type": "integer", "default": 60, "minimum": 1, "maximum": 250},
            },
        },
    },
    {
        "name": "get_market_emotion_latest",
        "description": "获取最新交易日市场情绪总分、阶段、分组得分与核心因子（只读）",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_lianban_ladder",
        "description": "获取最新或指定交易日的涨跌停统计与连板梯队晋级率（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "trade_date": {"type": "string", "description": "可选 YYYYMMDD，默认最新"},
            },
        },
    },
    {
        "name": "get_national_team_etf_flow",
        "description": "获取核心 22 只宽基 ETF 近 N 日代理净申赎额与最新快照（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "default": 15, "minimum": 1, "maximum": 60},
            },
        },
    },
    {
        "name": "get_monitor_watchlist_and_events",
        "description": "获取监控池标的、启用的监控规则及近 N 日触发事件摘要（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "default": 7, "minimum": 1, "maximum": 30},
            },
        },
    },
    {
        "name": "list_strategies_and_signals",
        "description": "列出当前系统策略配置与统一自定义信号定义（只读）",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_backtest_result",
        "description": "查询指定回测任务的收益指标、风控指标与质量门槛结论（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "回测任务 ID"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "get_latest_stock_analysis",
        "description": "读取指定个股最近一次 AI 深度分析报告摘要与参考价（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "description": "TS 代码，如 600519.SH"},
            },
            "required": ["ts_code"],
        },
    },
    {
        "name": "get_stock_structure",
        "description": "计算并返回指定 A 股的因果价格结构、支撑/阻力帯、CYQ 筹码分布与日/周四态时间对账（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "description": "TS 代码，如 600519.SH"},
                "days": {"type": "integer", "default": 210, "minimum": 60, "maximum": 500},
                "risk_budget_yuan": {"type": "number", "default": 10000.0, "minimum": 1000.0},
            },
            "required": ["ts_code"],
        },
    },
    {
        "name": "get_stock_evidence_pack",
        "description": "构建并返回个股结构化投研证据包 [E01..]，含行情/结构/估值/资金/研报/事件与缺失项清单（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "description": "TS 代码，如 600519.SH"},
                "depth": {"type": "string", "enum": ["quick", "standard", "deep"], "default": "quick"},
            },
            "required": ["ts_code"],
        },
    },
    {
        "name": "get_thesis_reviews",
        "description": "查询已创建的盘前 7 要素交易计划及 1M/3M/6M 无后见超额兑现复核快照与策略健康状态（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ts_code": {"type": "string", "description": "可选 TS 代码过滤"},
                "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "get_paper_account_shadow",
        "description": "查询 Paper/Shadow 模拟盘账户、持仓、成交、DataSource 与影子净值偏离/跟踪误差（只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_id": {"type": "integer", "description": "可选模拟盘账户 ID；为空则返回全部账户摘要"},
            },
        },
    },
]

MCP_TOOL_REGISTRY = ToolContractRegistry()
for _raw_t in _RAW_TOOLS:
    MCP_TOOL_REGISTRY.register(
        ToolContract(
            name=_raw_t["name"],
            summary=_raw_t["description"].split("（")[0],
            description=_raw_t["description"],
            input_schema=_raw_t["inputSchema"],
            is_readonly=True,
            deterministic=True,
            invalidates_readonly_cache=False,
        )
    )

TOOLS: list[dict[str, Any]] = [MCP_TOOL_REGISTRY.load_schema(t["name"]) for t in _RAW_TOOLS]
READONLY_TOOL_NAMES = {t["name"] for t in TOOLS}


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


async def execute_readonly_tool(name: str, arguments: dict[str, Any], db) -> dict[str, Any]:
    """执行只读 MCP 工具并返回可 JSON 序列化结果。"""
    if name not in READONLY_TOOL_NAMES:
        raise ValueError(f"未知或非只读工具：{name}")

    args = arguments or {}

    if name == "search_stocks":
        from app.models.market import StockBasic

        kw = str(args.get("keyword") or "").strip()
        if not kw:
            return {"items": []}
        limit = max(1, min(int(args.get("limit") or 20), 50))
        rows = (
            await db.execute(
                select(StockBasic)
                .where(or_(StockBasic.ts_code.ilike(f"%{kw}%"), StockBasic.name.ilike(f"%{kw}%")))
                .limit(limit)
            )
        ).scalars().all()
        return {
            "items": [
                {"ts_code": r.ts_code, "name": r.name, "industry": r.industry, "market": r.market}
                for r in rows
            ]
        }

    if name == "get_stock_daily":
        from app.models.market import StockDaily

        ts_code = str(args.get("ts_code") or "").strip().upper()
        days = max(1, min(int(args.get("days") or 60), 250))
        rows = list(
            reversed(
                (
                    await db.execute(
                        select(StockDaily)
                        .where(StockDaily.ts_code == ts_code)
                        .order_by(desc(StockDaily.trade_date))
                        .limit(days)
                    )
                )
                .scalars()
                .all()
            )
        )
        return {
            "ts_code": ts_code,
            "bars": [
                {
                    "trade_date": str(r.trade_date),
                    "open": float(r.open or 0),
                    "high": float(r.high or 0),
                    "low": float(r.low or 0),
                    "close": float(r.close or 0),
                    "pct_chg": float(r.pct_chg) if r.pct_chg is not None else None,
                    "vol": float(r.vol or 0),
                    "amount": float(r.amount or 0),
                }
                for r in rows
            ],
        }

    if name == "get_index_daily":
        from app.models.market import IndexDaily

        ts_code = str(args.get("ts_code") or "000001.SH").strip().upper()
        days = max(1, min(int(args.get("days") or 60), 250))
        rows = list(
            reversed(
                (
                    await db.execute(
                        select(IndexDaily)
                        .where(IndexDaily.ts_code == ts_code)
                        .order_by(desc(IndexDaily.trade_date))
                        .limit(days)
                    )
                )
                .scalars()
                .all()
            )
        )
        return {
            "ts_code": ts_code,
            "bars": [
                {
                    "trade_date": str(r.trade_date),
                    "close": float(r.close or 0),
                    "pct_chg": float(r.pct_chg) if r.pct_chg is not None else None,
                    "amount": float(r.amount or 0),
                }
                for r in rows
            ],
        }

    if name == "get_market_emotion_latest":
        from app.models.short_term import MarketEmotionSnapshot
        from app.services.market_emotion import snapshot_to_dict

        row = (
            await db.execute(select(MarketEmotionSnapshot).order_by(desc(MarketEmotionSnapshot.trade_date)).limit(1))
        ).scalar_one_or_none()
        return snapshot_to_dict(row) if row else {"message": "尚无情绪快照"}

    if name == "get_lianban_ladder":
        from sqlalchemy import func
        from app.models.short_term import StockLimitPool
        from app.services import market_emotion
        from app.services.tushare_service import TushareService

        td_str = args.get("trade_date")
        if td_str:
            day = datetime.strptime(str(td_str), "%Y%m%d").date()
        else:
            day = (await db.execute(select(func.max(StockLimitPool.trade_date)))).scalar()
        if not day:
            return {"message": "尚无涨跌停数据"}
        prev = await TushareService().latest_trading_day(db, day - timedelta(days=1))
        inputs = await market_emotion.collect_inputs(db, day, prev)
        return market_emotion.build_ladder(inputs)

    if name == "get_national_team_etf_flow":
        from app.services.etf_observer_service import get_etf_flow_overview

        days = max(1, min(int(args.get("days") or 15), 60))
        return await get_etf_flow_overview(db, days=days)

    if name == "get_monitor_watchlist_and_events":
        from app.models.monitor import MonitorEvent, MonitorItem, MonitorRule

        days = max(1, min(int(args.get("days") or 7), 30))
        since = date.today() - timedelta(days=days)
        items = (await db.execute(select(MonitorItem).order_by(MonitorItem.sort_order, MonitorItem.id))).scalars().all()
        rules = (await db.execute(select(MonitorRule).where(MonitorRule.enabled.is_(True)))).scalars().all()
        events = (
            await db.execute(
                select(MonitorEvent)
                .where(MonitorEvent.trade_date >= since)
                .order_by(desc(MonitorEvent.trade_date), desc(MonitorEvent.id))
                .limit(50)
            )
        ).scalars().all()
        return {
            "items": [{"ts_code": i.ts_code, "name": i.name, "kind": i.kind, "enabled": bool(i.enabled)} for i in items],
            "active_rules": [{"id": r.id, "name": r.name, "signal": r.signal, "ts_code": r.ts_code} for r in rules],
            "recent_events": [
                {"trade_date": str(e.trade_date), "ts_code": e.ts_code, "title": e.title, "level": e.level}
                for e in events
            ],
        }

    if name == "list_strategies_and_signals":
        from app.models.strategy import CustomSignal, Strategy

        strategies = (await db.execute(select(Strategy).order_by(desc(Strategy.id)).limit(50))).scalars().all()
        signals = (await db.execute(select(CustomSignal).order_by(desc(CustomSignal.id)).limit(50))).scalars().all()
        return {
            "strategies": [
                {"id": s.id, "name": s.name, "strategy_type": s.strategy_type, "status": s.status, "params": s.params}
                for s in strategies
            ],
            "custom_signals": [
                {
                    "id": c.id,
                    "signal_key": c.signal_key,
                    "name": c.name,
                    "logic": c.logic,
                    "conditions": c.conditions,
                    "enabled": bool(c.enabled),
                }
                for c in signals
            ],
        }

    if name == "get_backtest_result":
        from app.models.strategy import BacktestResult, BacktestTask

        task_id = int(args["task_id"])
        task = (await db.execute(select(BacktestTask).where(BacktestTask.id == task_id))).scalar_one_or_none()
        res = (await db.execute(select(BacktestResult).where(BacktestResult.task_id == task_id))).scalar_one_or_none()
        if not task or not res:
            return {"message": f"未找到回测任务 {task_id} 的结果"}
        return {
            "task_id": task_id,
            "ts_code": task.ts_code,
            "period": f"{task.start_date}~{task.end_date}",
            "total_return": res.total_return,
            "annual_return": res.annual_return,
            "sharpe_ratio": res.sharpe_ratio,
            "max_drawdown": res.max_drawdown,
            "win_rate": res.win_rate,
            "trade_count": res.trade_count,
            "t_stat": res.t_stat,
            "quality_report": res.quality_report,
            "config_snapshot": res.config_snapshot,
        }

    if name == "get_latest_stock_analysis":
        from app.models.analysis import AnalysisTask

        ts_code = str(args.get("ts_code") or "").strip().upper()
        row = (
            await db.execute(
                select(AnalysisTask)
                .where(AnalysisTask.ts_code == ts_code, AnalysisTask.status == "done")
                .order_by(desc(AnalysisTask.id))
                .limit(1)
            )
        ).scalar_one_or_none()
        if not row:
            return {"message": f"暂无 {ts_code} 已完成的 AI 分析报告"}
        return {
            "task_id": row.id,
            "ts_code": row.ts_code,
            "created_at": row.created_at,
            "summary": row.result_summary if hasattr(row, "result_summary") else None,
            "result_json": row.result_json if hasattr(row, "result_json") else None,
        }

    if name == "get_stock_structure":
        from app.services.stock_analysis.research_tools import normalize_ts_code
        from app.services.structure_engine import (
            analyze_stock_structure,
            format_structure_summary,
            load_qfq_daily_frame,
        )

        ts_code = normalize_ts_code(str(args.get("ts_code") or ""))
        if not ts_code:
            return {"available": False, "reason": "无效股票代码"}
        days = max(60, min(int(args.get("days") or 210), 500))
        risk_budget = max(1000.0, float(args.get("risk_budget_yuan") or 10000.0))
        df = await load_qfq_daily_frame(db, ts_code, limit=days)
        snap = analyze_stock_structure(df, risk_budget_yuan=risk_budget)
        return {
            "ts_code": ts_code,
            "summary_text": format_structure_summary(snap, ts_code=ts_code),
            "structure": snap,
        }

    if name == "get_stock_evidence_pack":
        from app.models.market import StockBasic
        from app.services.stock_analysis.evidence import build_evidence
        from app.services.stock_analysis.research_tools import normalize_ts_code

        ts_code = normalize_ts_code(str(args.get("ts_code") or ""))
        if not ts_code:
            return {"error": "无效股票代码"}
        depth = str(args.get("depth") or "quick")
        if depth not in ("quick", "standard", "deep"):
            depth = "quick"
        sb = (await db.execute(select(StockBasic).where(StockBasic.ts_code == ts_code))).scalar_one_or_none()
        stock_name = sb.name if sb and sb.name else ts_code
        pack = await build_evidence(db, ts_code, stock_name, depth=depth)
        return {
            "ts_code": ts_code,
            "stock_name": stock_name,
            "depth": depth,
            "latest_trade_date": str(pack.latest_trade_date) if pack.latest_trade_date else None,
            "missing": pack.missing,
            "items": pack.to_dicts(),
            "prompt_digest": pack.to_prompt(),
        }

    if name == "get_thesis_reviews":
        from app.models.strategy import StockTradePlan, Strategy
        from app.services.stock_analysis.research_tools import normalize_ts_code

        ts_code = normalize_ts_code(str(args.get("ts_code") or ""))
        limit = max(1, min(int(args.get("limit") or 20), 50))
        stmt = select(StockTradePlan).order_by(desc(StockTradePlan.plan_date), desc(StockTradePlan.id)).limit(limit)
        if ts_code:
            stmt = stmt.where(StockTradePlan.ts_code == ts_code)
        plans = (await db.execute(stmt)).scalars().all()
        strategies = (await db.execute(select(Strategy).order_by(desc(Strategy.id)).limit(20))).scalars().all()
        return {
            "plans": [
                {
                    "id": p.id,
                    "ts_code": p.ts_code,
                    "name": p.name,
                    "plan_date": str(p.plan_date),
                    "benchmark_code": getattr(p, "benchmark_code", "000001.SH"),
                    "benchmark_entry_close": (
                        float(p.benchmark_entry_close) if getattr(p, "benchmark_entry_close", None) is not None else None
                    ),
                    "horizon_reviews": getattr(p, "horizon_reviews", None) or {},
                    "status": p.status,
                }
                for p in plans
            ],
            "strategy_health": [
                {
                    "id": s.id,
                    "name": s.name,
                    "health_state": getattr(s, "health_state", "active"),
                    "decay_streak": int(getattr(s, "decay_streak", 0) or 0),
                    "recovery_streak": int(getattr(s, "recovery_streak", 0) or 0),
                }
                for s in strategies
            ],
        }

    if name == "get_paper_account_shadow":
        from app.models.strategy import PaperAccount
        from app.services.paper_trading import get_paper_account_detail

        acc_id = args.get("account_id")
        if acc_id is not None:
            return await get_paper_account_detail(db, int(acc_id))
        accounts = (await db.execute(select(PaperAccount).order_by(desc(PaperAccount.id)).limit(20))).scalars().all()
        return {
            "accounts": [
                {
                    "id": a.id,
                    "name": a.name,
                    "bar_freq": a.bar_freq,
                    "initial_capital": float(a.initial_capital),
                    "cash": float(a.cash),
                    "total_equity": float(a.total_equity),
                    "nav": float(a.nav),
                    "shadow_benchmark_code": a.shadow_benchmark_code,
                    "status": a.status,
                    "last_step_time": a.last_step_time.isoformat() if a.last_step_time else None,
                }
                for a in accounts
            ]
        }

    raise ValueError(f"未实现的工具：{name}")


async def handle_mcp_message(msg: dict[str, Any], *, session_factory=None) -> dict[str, Any] | None:
    """处理单条 MCP JSON-RPC 2.0 消息；通知类消息（无 id）返回 None。"""
    msg_id = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or msg_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if session_factory is None:
            from app.core.database import task_session
            session_factory = task_session
        try:
            async def _run_mcp_tool(a: dict[str, Any]) -> dict[str, Any]:
                async with session_factory() as db:
                    return await execute_readonly_tool(tool_name, a, db)

            payload = await MCP_TOOL_REGISTRY.execute(
                tool_name,
                arguments,
                _run_mcp_tool,
                cache=get_readonly_tool_cache(),
            )
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(_json_safe(payload), ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"工具执行失败: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


async def run_stdio_server() -> None:
    """运行标准输入输出 MCP 服务循环。"""
    loop = asyncio.get_running_loop()
    while True:
        raw_line = await loop.run_in_executor(None, sys.stdin.readline)
        if not raw_line:
            break
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = await handle_mcp_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(run_stdio_server())
