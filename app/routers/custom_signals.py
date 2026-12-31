"""自定义信号 API — 选股器、回测与收盘监控三处共用的信号定义 CRUD"""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ReadableErrors, ok
from app.models.auth import User
from app.models.strategy import CustomSignal
from app.routers.auth import current_user
from app.services.custom_signal_service import (
    SIGNAL_FIELDS,
    SIGNAL_OPS,
    slugify_signal_key,
    validate_conditions,
)
from app.services.tool_contract import invalidate_readonly_tool_cache

router = APIRouter(prefix="/custom-signals", tags=["自定义信号"], route_class=ReadableErrors)


class CustomSignalIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    signal_key: str | None = Field(None, max_length=64)
    description: str | None = None
    direction: int = Field(1, ge=-1, le=1)
    logic: str = Field("AND", pattern="^(AND|OR|and|or)$")
    conditions: list[dict[str, Any]]
    sell_conditions: list[dict[str, Any]] | None = None
    enabled: bool = True


def _serialize(row: CustomSignal) -> dict[str, Any]:
    return {
        "id": row.id,
        "signal_key": row.signal_key,
        "name": row.name,
        "description": row.description,
        "direction": row.direction,
        "logic": row.logic,
        "conditions": row.conditions or [],
        "sell_conditions": row.sell_conditions or [],
        "enabled": bool(row.enabled),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/meta", summary="自定义信号可选字段与运算符白名单")
async def get_custom_signal_meta(user: User = Depends(current_user)):
    fields = [{"key": k, **v} for k, v in SIGNAL_FIELDS.items()]
    ops = [{"key": k, "label": label} for k, label in SIGNAL_OPS.items()]
    return ok({"fields": fields, "ops": ops})


@router.get("", summary="自定义信号列表")
async def list_custom_signals(
    enabled_only: bool = False,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    stmt = select(CustomSignal).order_by(desc(CustomSignal.id))
    if enabled_only:
        stmt = stmt.where(CustomSignal.enabled.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
    return ok([_serialize(r) for r in rows])


@router.post("", summary="创建自定义信号")
async def create_custom_signal(
    body: CustomSignalIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    try:
        conds = validate_conditions(body.conditions)
        sell_conds = validate_conditions(body.sell_conditions, allow_empty=True) if body.sell_conditions else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    base_key = (body.signal_key or "").strip() or slugify_signal_key(body.name)
    key = base_key
    suffix = 1
    while (await db.execute(select(CustomSignal.id).where(CustomSignal.signal_key == key))).scalar_one_or_none():
        suffix += 1
        key = f"{base_key[:56]}_{suffix}"

    row = CustomSignal(
        signal_key=key,
        name=body.name.strip(),
        description=body.description,
        direction=body.direction,
        logic=body.logic.upper(),
        conditions=conds,
        sell_conditions=sell_conds,
        enabled=body.enabled,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    invalidate_readonly_tool_cache()
    return ok(_serialize(row))


@router.put("/{signal_id}", summary="更新自定义信号")
async def update_custom_signal(
    signal_id: int,
    body: CustomSignalIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    row = (await db.execute(select(CustomSignal).where(CustomSignal.id == signal_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="自定义信号不存在")
    try:
        conds = validate_conditions(body.conditions)
        sell_conds = validate_conditions(body.sell_conditions, allow_empty=True) if body.sell_conditions else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    row.name = body.name.strip()
    row.description = body.description
    row.direction = body.direction
    row.logic = body.logic.upper()
    row.conditions = conds
    row.sell_conditions = sell_conds
    row.enabled = body.enabled
    await db.commit()
    await db.refresh(row)
    invalidate_readonly_tool_cache()
    return ok(_serialize(row))


@router.delete("/{signal_id}", summary="删除自定义信号")
async def delete_custom_signal(
    signal_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    row = (await db.execute(select(CustomSignal).where(CustomSignal.id == signal_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="自定义信号不存在")
    await db.delete(row)
    await db.commit()
    invalidate_readonly_tool_cache()
    return ok({"id": signal_id, "deleted": True})
