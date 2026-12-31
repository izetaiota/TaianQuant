"""附件管理路由"""
from fastapi import APIRouter, Depends, UploadFile, File, Query, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok
from app.core.utils import fmt_dt
from app.models.attachment import Attachment, AttachmentCategory
from app.models.auth import User
from app.routers.auth import current_user
from app.services.storage.factory import get_storage_async

router = APIRouter(tags=["附件管理"])


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    else:
        return f"{size / 1024 / 1024:.1f} MB"


# ------------------------------------------------------------------ #
# 附件分类
# ------------------------------------------------------------------ #

class CategoryCreate(BaseModel):
    name: str
    parent_id: int | None = None
    sort: int = 0


@router.get("/api/attachment/categories", summary="附件分类列表")
async def list_categories(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    rows = (await db.execute(select(AttachmentCategory).order_by(AttachmentCategory.sort))).scalars().all()
    return ok([{"id": r.id, "name": r.name, "parent_id": r.parent_id, "sort": r.sort} for r in rows])


@router.post("/api/attachment/categories", summary="创建附件分类")
async def create_category(
    body: CategoryCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    existing = (await db.execute(
        select(AttachmentCategory).where(AttachmentCategory.name == body.name.strip())
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail=f"分类「{body.name.strip()}」已存在")
    cat = AttachmentCategory(name=body.name.strip(), parent_id=body.parent_id, sort=body.sort)
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return ok({"id": cat.id, "name": cat.name})


@router.delete("/api/attachment/categories/{cat_id}", summary="删除附件分类")
async def delete_category(
    cat_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
):
    await db.execute(delete(AttachmentCategory).where(AttachmentCategory.id == cat_id))
    await db.commit()
    return ok({"ok": True})


# ------------------------------------------------------------------ #
# 附件列表
# ------------------------------------------------------------------ #

@router.get("/api/attachment/list", summary="附件列表")
async def list_attachments(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category_id: int | None = Query(None),
    keyword: str | None = Query(None),
    mime_prefix: str | None = Query(None),
):
    q = select(Attachment)
    count_q = select(func.count()).select_from(Attachment)

    if category_id is not None:
        q = q.where(Attachment.category_id == category_id)
        count_q = count_q.where(Attachment.category_id == category_id)
    if keyword:
        q = q.where(Attachment.original_name.ilike(f"%{keyword}%"))
        count_q = count_q.where(Attachment.original_name.ilike(f"%{keyword}%"))
    if mime_prefix:
        q = q.where(Attachment.mime_type.startswith(mime_prefix))
        count_q = count_q.where(Attachment.mime_type.startswith(mime_prefix))

    total = (await db.execute(count_q)).scalar_one()
    rows = (await db.execute(q.order_by(Attachment.created_at.desc()).offset((page - 1) * page_size).limit(page_size))).scalars().all()

    items = [
        {
            "id": r.id,
            "filename": r.filename,
            "original_name": r.original_name,
            "file_path": r.file_path,
            "file_size": _format_size(r.file_size),
            "file_size_raw": r.file_size,
            "mime_type": r.mime_type or "",
            "category_id": r.category_id,
            "storage_type": r.storage_type,
            "uploader_name": r.uploader_name or "",
            "remark": r.remark or "",
            "created_at": fmt_dt(r.created_at),
            "is_image": (r.mime_type or "").startswith("image/"),
        }
        for r in rows
    ]
    return ok({"total": total, "items": items})


# ------------------------------------------------------------------ #
# 上传
# ------------------------------------------------------------------ #

_MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024  # 20 MB
_ALLOWED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".pdf", ".txt", ".md", ".csv", ".json",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".tar", ".gz",
}


def _is_admin(user: User) -> bool:
    return bool(user.is_superuser or any(r.code == "R_SUPER" for r in user.roles))


@router.post("/api/attachment/upload", summary="上传附件")
async def upload_attachment(
    file: UploadFile = File(...),
    category_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    from pathlib import Path

    original_name = file.filename or "unknown"
    ext = Path(original_name).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型：{ext or '无后缀'}")

    content = await file.read(_MAX_ATTACHMENT_BYTES + 1)
    if len(content) > _MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=413, detail="附件大小不能超过 20MB")

    storage = await get_storage_async(db)
    result = await storage.upload(
        data=content,
        filename=original_name,
        content_type=file.content_type or "application/octet-stream",
    )

    att = Attachment(
        filename=result.file_path.rsplit("/", 1)[-1],
        original_name=original_name,
        file_path=result.access_url,
        file_size=len(content),
        mime_type=file.content_type,
        storage_type=result.storage_type,
        category_id=category_id,
        uploader_id=user.id,
        uploader_name=user.username,
    )
    db.add(att)
    await db.commit()
    await db.refresh(att)

    return ok({
        "id": att.id,
        "original_name": att.original_name,
        "file_path": att.file_path,
        "file_size": _format_size(att.file_size),
        "mime_type": att.mime_type,
        "storage_type": att.storage_type,
        "created_at": fmt_dt(att.created_at),
    })


# ------------------------------------------------------------------ #
# 删除
# ------------------------------------------------------------------ #

class DeleteRequest(BaseModel):
    ids: list[int]


@router.delete("/api/attachment/delete", summary="删除附件")
async def delete_attachments(
    body: DeleteRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    rows = (await db.execute(select(Attachment).where(Attachment.id.in_(body.ids)))).scalars().all()
    if not _is_admin(user):
        for r in rows:
            if r.uploader_id != user.id:
                raise HTTPException(status_code=403, detail="无权删除他人上传的附件")
    storage = await get_storage_async(db)
    prefix = getattr(storage, "_prefix", "uploads")
    for r in rows:
        await storage.delete(f"{prefix}/{r.filename}")
        await db.delete(r)
    await db.commit()
    return ok({"deleted": len(rows)})


# ------------------------------------------------------------------ #
# 更新备注
# ------------------------------------------------------------------ #

class UpdateRemarkRequest(BaseModel):
    remark: str


@router.put("/api/attachment/{att_id}/remark", summary="更新附件备注")
async def update_remark(
    att_id: int,
    body: UpdateRemarkRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    row = (await db.execute(select(Attachment).where(Attachment.id == att_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="附件不存在")
    if not _is_admin(user) and row.uploader_id != user.id:
        raise HTTPException(status_code=403, detail="无权修改他人上传的附件")
    row.remark = body.remark
    await db.commit()
    return ok({"ok": True})
