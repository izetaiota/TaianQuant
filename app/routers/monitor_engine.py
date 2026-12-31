"""监控评估 API — 监控池、规则、收盘评估、信号可靠性、通知与持仓巡检

全部需要登录。评估与巡检只读行情并写事件与快照，不涉及下单。
"""
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.models.auth import User
from app.models.monitor import InspectionSnapshot, MonitorEvent, MonitorItem, MonitorRule, NotifyLog
from app.models.market import StockBasic
from app.routers.auth import current_user
from app.services import monitor_engine
from app.services.tushare_service import TushareService

# route_class：校验错误按前端能显示提示的格式返回（HTTP 200 + 业务码）
router = APIRouter(prefix="/monitor-engine", tags=["监控评估"], route_class=ReadableErrors)


# ──────────────────────────────────────────────
# 入参模型
# ──────────────────────────────────────────────

class ItemIn(BaseModel):
    ts_code: str = Field(..., description="TS代码，如 002226.SZ")
    name: str | None = None
    kind: str = Field("watch", description="watch 自选 / position 持仓")
    cost_price: float | None = Field(None, description="持仓成本价")
    shares: int | None = Field(None, ge=0, description="持仓股数")
    note: str | None = Field(None, max_length=255)
    enabled: bool = True


class RuleIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    signal: str
    ts_code: str | None = Field(None, description="作用的标的，为空表示整个监控池")
    params: dict | None = None
    level: str = Field("warning", description="info/warning/critical")
    enabled: bool = True
    notify: bool = True
    cooldown_days: int = Field(1, ge=0, le=60)


class NotifyConfigIn(BaseModel):
    feishu: dict | None = None
    dingtalk: dict | None = None
    events: dict | None = None


class InspectionIn(BaseModel):
    profile: str = Field("balanced", description="aggressive 进取 / balanced 稳健 / steady 保守")
    cash_amount: float = Field(0.0, ge=0, description="现金金额（元），用来计算仓位比例")
    holdings: list[dict] | None = Field(None, description="临时试算用的持仓；不传则取监控池里的持仓")
    save: bool = Field(False, description="是否保存快照（只对监控池持仓生效）")


def _code(value: str) -> str:
    code = value.strip().upper()
    if not code or "." not in code:
        raise HTTPException(status_code=400, detail="股票代码应形如 002226.SZ")
    return code


async def _resolve_day(db: AsyncSession, trade_date: str | None) -> date:
    """把入参解析成交易日：为空时取最近一个已收盘的交易日。"""
    day = await TushareService().resolve_trade_date(db, trade_date)
    if day is None:
        raise HTTPException(status_code=404, detail="无法确定交易日，请先执行「同步交易日历」")
    return day


def _num(value) -> float | None:
    return None if value is None else float(value)


def _item_view(row: MonitorItem) -> dict:
    return {
        "id": row.id, "ts_code": row.ts_code, "name": row.name, "kind": row.kind,
        "cost_price": _num(row.cost_price), "shares": row.shares, "note": row.note,
        "enabled": bool(row.enabled), "sort_order": row.sort_order,
    }


def _rule_view(row: MonitorRule) -> dict:
    return {
        "id": row.id, "name": row.name, "signal": row.signal, "ts_code": row.ts_code, "params": row.params or {},
        "level": row.level, "enabled": bool(row.enabled), "notify": bool(row.notify),
        "cooldown_days": row.cooldown_days, "last_fired_date": row.last_fired_date,
    }


# ──────────────────────────────────────────────
# 监控池
# ──────────────────────────────────────────────

@router.get("/items", summary="监控池（自选与持仓）")
async def list_items(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    rows = (await db.execute(select(MonitorItem).order_by(MonitorItem.sort_order, MonitorItem.id))).scalars().all()
    return ok([_item_view(r) for r in rows])


@router.post("/items", summary="加入监控池")
async def add_item(body: ItemIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    ts_code = _code(body.ts_code)
    exists = (await db.execute(select(MonitorItem.id).where(MonitorItem.ts_code == ts_code))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=400, detail=f"{ts_code} 已在监控池中")
    if body.kind not in ("watch", "position"):
        raise HTTPException(status_code=400, detail="kind 只能是 watch 或 position")
    name = body.name or (await db.execute(select(StockBasic.name).where(StockBasic.ts_code == ts_code))).scalar_one_or_none()
    row = MonitorItem(ts_code=ts_code, name=name, kind=body.kind, note=body.note, enabled=body.enabled,
                      cost_price=Decimal(str(body.cost_price)) if body.cost_price is not None else None,
                      shares=body.shares if body.kind == "position" else None)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ok(_item_view(row))


@router.put("/items/{item_id}", summary="修改监控池条目")
async def update_item(item_id: int, body: ItemIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(select(MonitorItem).where(MonitorItem.id == item_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="条目不存在")
    other = (await db.execute(select(MonitorItem.id).where(MonitorItem.ts_code == body.ts_code, MonitorItem.id != item_id))).scalar_one_or_none()
    if other:
        raise HTTPException(status_code=400, detail=f"{body.ts_code} 已在监控池中")
    if body.kind not in ("watch", "position"):
        raise HTTPException(status_code=400, detail="kind 只能是 watch 或 position")
    row.ts_code = _code(body.ts_code)
    row.name = body.name or (await db.execute(select(StockBasic.name).where(StockBasic.ts_code == row.ts_code))).scalar_one_or_none()
    row.kind, row.note, row.enabled = body.kind, body.note, body.enabled
    row.cost_price = Decimal(str(body.cost_price)) if body.cost_price is not None else None
    row.shares = body.shares if body.kind == "position" else None
    await db.commit()
    await db.refresh(row)
    return ok(_item_view(row))


@router.delete("/items/{item_id}", summary="移出监控池")
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(select(MonitorItem).where(MonitorItem.id == item_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="条目不存在")
    await db.delete(row)
    await db.commit()
    return ok({"id": item_id, "deleted": True})


# ──────────────────────────────────────────────
# 信号目录与可靠性
# ──────────────────────────────────────────────

@router.get("/catalog", summary="信号目录与可用的条件规则")
async def catalog(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    from app.models.strategy import CustomSignal

    custom_rows = (
        await db.execute(select(CustomSignal).where(CustomSignal.enabled.is_(True)).order_by(CustomSignal.id))
    ).scalars().all()
    signals = [{"key": key, **meta} for key, meta in monitor_engine.SIGNALS.items()]
    for cs in custom_rows:
        signals.append({
            "key": cs.signal_key,
            "name": cs.name,
            "group": "自定义信号",
            "direction": cs.direction,
            "weight": 1.0,
            "desc": cs.description or f"{len(cs.conditions or [])} 条自定义规则",
        })
    return ok({
        "signals": signals,
        "threshold_rules": [{"key": key, **meta} for key, meta in monitor_engine.THRESHOLD_RULES.items()],
        "grades": list(monitor_engine.GRADES), "levels": list(monitor_engine.LEVELS),
        "radar_min": monitor_engine.RADAR_MIN, "min_bars": monitor_engine.MIN_BARS,
        # 收盘评估判断「本地历史是否支持信号方向」所用的口径，信号可靠性页面默认按同一口径展示
        "support_horizon": monitor_engine.SUPPORT_HORIZON, "support_days": monitor_engine.SUPPORT_DAYS,
        "note": "技术信号按收盘后的日线计算；权重是经验值，分级结论由程序汇总，不构成买卖建议。",
    })


@router.get("/reliability", summary="信号可靠性：出现后 N 个交易日的表现（本地历史统计）")
async def reliability(
    horizon: int = Query(monitor_engine.SUPPORT_HORIZON, ge=1, le=20, description="出现后第几个交易日"),
    days: int = Query(monitor_engine.SUPPORT_DAYS, ge=20, le=250, description="回看多少个交易日"),
    ts_code: str | None = Query(None, description="只统计某一只标的；不传则统计全市场"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    code = _code(ts_code) if ts_code else None
    if not code:            # 全市场统计要几秒钟，按「截止交易日 + 口径」缓存；收盘评估每天会刷新其中一份
        cached = await monitor_engine.cached_reliability(db, horizon, days)
        if cached is not None:
            return ok(cached)
    result = await monitor_engine.signal_reliability(db, horizon=horizon, days=days, ts_code=code)
    if not code:
        await monitor_engine.remember_reliability(db, horizon, days, result)
    return ok(result)


# ──────────────────────────────────────────────
# 规则
# ──────────────────────────────────────────────

async def _validate_rule(body: RuleIn, db: AsyncSession) -> None:
    if body.signal not in monitor_engine.SIGNALS and body.signal not in monitor_engine.THRESHOLD_RULES:
        from app.models.strategy import CustomSignal

        cs_exists = (
            await db.execute(select(CustomSignal.id).where(CustomSignal.signal_key == body.signal))
        ).scalar_one_or_none()
        if not cs_exists:
            raise HTTPException(status_code=400, detail=f"未知信号：{body.signal}")
    if body.level not in monitor_engine.LEVELS:
        raise HTTPException(status_code=400, detail="level 只能是 info / warning / critical")
    if body.signal in monitor_engine.THRESHOLD_RULES:
        value = (body.params or {}).get("value")
        try:
            float(value)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="带阈值的规则需要在 params.value 里填一个数字") from None
    if body.ts_code:
        _code(body.ts_code)


@router.get("/rules", summary="监控规则列表")
async def list_rules(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    rows = (await db.execute(select(MonitorRule).order_by(MonitorRule.id))).scalars().all()
    return ok([_rule_view(r) for r in rows])


@router.post("/rules", summary="新建监控规则")
async def add_rule(body: RuleIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    await _validate_rule(body, db)
    row = MonitorRule(name=body.name, signal=body.signal, ts_code=_code(body.ts_code) if body.ts_code else None,
                      params=body.params or {}, level=body.level, enabled=body.enabled, notify=body.notify,
                      cooldown_days=body.cooldown_days)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ok(_rule_view(row))


@router.put("/rules/{rule_id}", summary="修改监控规则")
async def update_rule(rule_id: int, body: RuleIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(select(MonitorRule).where(MonitorRule.id == rule_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="规则不存在")
    await _validate_rule(body, db)
    condition_changed = (row.signal, row.params, row.ts_code) != (body.signal, body.params or {}, _code(body.ts_code) if body.ts_code else None)
    row.name, row.signal, row.params = body.name, body.signal, body.params or {}
    row.ts_code = _code(body.ts_code) if body.ts_code else None
    row.level, row.enabled, row.notify, row.cooldown_days = body.level, body.enabled, body.notify, body.cooldown_days
    if condition_changed:
        row.last_fired_date = None         # 冷却期跟着条件走：换了条件或范围，就不该被旧条件的触发压着
    await db.commit()
    await db.refresh(row)
    return ok(_rule_view(row))


@router.delete("/rules/{rule_id}", summary="删除监控规则")
async def delete_rule(rule_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(select(MonitorRule).where(MonitorRule.id == rule_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="规则不存在")
    await db.delete(row)
    await db.commit()
    return ok({"id": rule_id, "deleted": True})


@router.post("/rules/test", summary="试算一条规则：不落事件、不发通知，只看最近一个交易日会不会触发")
async def test_rule(body: RuleIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    await _validate_rule(body, db)
    day = await _resolve_day(db, None)
    result = await monitor_engine.evaluate_day(db, day)
    hits = []
    code = _code(body.ts_code) if body.ts_code else None
    for finding in result["findings"]:
        if code and finding["ts_code"] != code:
            continue
        hit = monitor_engine.rule_hit(body.signal, body.params, finding["facts"], finding["signals"])
        if hit:
            hits.append({"ts_code": finding["ts_code"], "name": finding["name"], "title": f"{finding['name']}：{hit['title']}（{hit['value']}）"})
    return ok({
        "trade_date": day, "signal": body.signal, "params": body.params or {}, "would_fire": len(hits), "samples": hits[:10],
        "total": len(result["findings"]),
        "note": "换手率、量比、成交额等阈值只在当天有每日指标数据时才能判断；数据缺失的标的按未触发处理。",
    })


# ──────────────────────────────────────────────
# 评估与事件
# ──────────────────────────────────────────────

@router.get("/scan", summary="评估监控池在某交易日的情况（只读）")
async def scan(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最近一个已收盘的交易日"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    day = await _resolve_day(db, trade_date)
    result = await monitor_engine.evaluate_day(db, day)
    context, change = await monitor_engine.emotion_context(db, day)
    return ok({
        **result, "context": context, "phase_change": change,
        "digest": monitor_engine.digest_text(day, result["findings"], result["events"], context),
    })


@router.post("/run", summary="立即执行收盘评估（落事件并按配置发通知）")
async def run(
    trade_date: str | None = Query(None, description="交易日 YYYYMMDD，默认最近一个已收盘的交易日"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    day = await _resolve_day(db, trade_date)
    result = await monitor_engine.run_daily(db, day)
    if result.get("skipped"):
        return ok({"trade_date": day, "skipped": result["skipped"]})
    return ok({"trade_date": day, "grades": {g: sum(1 for f in result["findings"] if f["grade"] == g) for g in monitor_engine.GRADES},
               "events": len(result["events"]), "phase_change": result["phase_change"], "notifications": result["notifications"]})


@router.get("/events", summary="规则触发记录")
async def events(
    days: int = Query(20, ge=1, le=120, description="最近多少个自然日"),
    limit: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    latest = await _resolve_day(db, None)
    since = date.fromordinal(latest.toordinal() - days)
    rows = (await db.execute(
        select(MonitorEvent).where(MonitorEvent.trade_date > since).order_by(desc(MonitorEvent.trade_date), desc(MonitorEvent.id)).limit(limit)
    )).scalars().all()
    return ok({"items": [{
        "id": r.id, "rule_id": r.rule_id, "trade_date": r.trade_date, "ts_code": r.ts_code, "name": r.name,
        "signal": r.signal, "level": r.level, "title": r.title, "detail": r.detail or {}, "created_at": r.created_at,
    } for r in rows], "count": len(rows)})


# ──────────────────────────────────────────────
# 通知
# ──────────────────────────────────────────────

@router.get("/notify/config", summary="通知配置（密钥不回传）")
async def get_notify_config(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    from app.services import notify_service

    return ok(notify_service.public_config(await notify_service.load_config(db)))


@router.put("/notify/config", summary="保存通知配置")
async def save_notify_config(body: NotifyConfigIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    from app.services import notify_service

    incoming = {key: dict(getattr(body, key) or {}) for key in ("feishu", "dingtalk")}
    for item in incoming.values():
        item.setdefault("secret", notify_service.SECRET_MASK)      # 没带密钥字段表示不修改；传空字符串才是清除
    incoming["events"] = body.events
    merged, error = notify_service.normalize_config(await notify_service.load_config(db), incoming)
    if error:
        raise HTTPException(status_code=400, detail=error)
    await notify_service.save_config(db, merged)
    return ok(notify_service.public_config(merged))


@router.post("/notify/test", summary="发送测试消息")
async def test_notify(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    from app.services import notify_service

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    results = await notify_service.dispatch(db, "test", "泰安量化通知测试", f"这是一条测试消息（{now}）。收到说明机器人配置正确。", force=True)
    return ok({"results": results, "sent": any(r["status"] == "sent" for r in results)})


@router.get("/notify/logs", summary="通知记录")
async def notify_logs(
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    rows = (await db.execute(select(NotifyLog).order_by(desc(NotifyLog.id)).limit(limit))).scalars().all()
    from app.services.notify_service import EVENTS
    return ok({"items": [{
        "id": r.id, "event_type": r.event_type, "event_label": EVENTS.get(r.event_type, "测试消息"), "event_key": r.event_key,
        "channel": r.channel, "title": r.title, "status": r.status, "error": r.error, "created_at": r.created_at,
    } for r in rows], "count": len(rows)})


# ──────────────────────────────────────────────
# 持仓巡检
# ──────────────────────────────────────────────

def _snapshot_view(row: InspectionSnapshot) -> dict:
    """把快照还原成与「开始巡检」同一形状的结果，页面两种来源不用区分。"""
    from app.services.inspection_service import PROFILES, result_text

    view = {
        "id": row.id, "trade_date": row.trade_date, "profile": row.profile,
        "profile_label": PROFILES.get(row.profile, {}).get("label", row.profile),
        "holdings": row.holdings or [], "skipped": row.skipped or [], "metrics": row.metrics or {}, "scores": row.scores or {},
        "warnings": row.warnings or [], "notes": row.notes or [], "created_at": row.created_at,
    }
    view["text"] = result_text(view, row.trade_date)
    return view


@router.get("/inspection/profiles", summary="风格参考值")
async def inspection_profiles(user: User = Depends(current_user)):
    from app.services.inspection_service import DIMENSION_LABELS, PROFILES, SCORE_WEIGHTS

    return ok({"profiles": PROFILES, "weights": SCORE_WEIGHTS, "labels": DIMENSION_LABELS,
               "note": "风格参考值是经验值，只作为对照的标尺；评分由程序按固定规则计算，不构成投资建议。"})


@router.post("/inspection/run", summary="持仓巡检：四维评分并复算总分")
async def run_inspection(body: InspectionIn, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    from app.services.inspection_service import inspect, save_snapshot

    day = await _resolve_day(db, None)
    try:
        result = await inspect(db, day, profile=body.profile, cash_amount=body.cash_amount, positions=body.holdings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if body.save and body.holdings is None and result["metrics"]["holdings"]:
        await save_snapshot(db, result)
    result.pop("fingerprint", None)
    return ok(result)


@router.get("/inspection/latest", summary="最近一次巡检快照")
async def latest_inspection(db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    row = (await db.execute(select(InspectionSnapshot).order_by(desc(InspectionSnapshot.trade_date), desc(InspectionSnapshot.id)).limit(1))).scalar_one_or_none()
    if not row:
        return ok(None)
    return ok(_snapshot_view(row))


@router.get("/inspection/history", summary="巡检总分历史")
async def inspection_history(
    limit: int = Query(30, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    rows = (await db.execute(
        select(InspectionSnapshot).order_by(desc(InspectionSnapshot.trade_date), desc(InspectionSnapshot.id)).limit(limit)
    )).scalars().all()
    return ok({"items": [{
        "trade_date": r.trade_date, "profile": r.profile, "scores": r.scores or {},
        "position_pct": (r.metrics or {}).get("position_pct"), "holdings": (r.metrics or {}).get("holdings"),
    } for r in rows], "count": len(rows)})
