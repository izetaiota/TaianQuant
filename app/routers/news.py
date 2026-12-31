"""新闻中心 — 抖音视频采集与分析 API"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.response import ok, fail
from app.models.news import DouyinVideo, DouyinWatchUser, CctvNewsItem, XPost, XWatchUser
from app.routers.auth import current_user
from app.services.douyin_service import DouyinService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/news", tags=["新闻中心"], dependencies=[Depends(current_user)])

_dy = DouyinService()


# ------------------------------------------------------------------ #
#  Schemas
# ------------------------------------------------------------------ #

class SubmitVideoReq(BaseModel):
    url: str
    source: str = "manual"


class WatchUserReq(BaseModel):
    user_id: str
    nickname: str | None = None
    homepage_url: str | None = None


# ------------------------------------------------------------------ #
#  后台处理流程
# ------------------------------------------------------------------ #

async def _process_video(video_db_id: int):
    """后台任务: 采集元数据 → 下载 → ASR → AI 分析"""
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        video = await db.get(DouyinVideo, video_db_id)
        if not video:
            return

        try:
            # Step 1: 获取视频详情
            video.status = "fetching"
            await db.commit()

            detail = await _dy.get_video_detail(video.video_id)
            if not detail:
                video.status = "failed"
                video.error_msg = "无法获取视频详情，请检查链接或Cookie"
                await db.commit()
                return

            video.title = detail.get("title")
            video.desc = detail.get("desc")
            video.author = detail.get("author")
            video.author_id = detail.get("author_id")
            video.cover_url = detail.get("cover_url")
            video.duration = detail.get("duration")
            video.play_count = detail.get("play_count")
            video.like_count = detail.get("like_count")
            video.comment_count = detail.get("comment_count")
            video.share_count = detail.get("share_count")
            video.publish_time = detail.get("publish_time")
            await db.commit()

            # Step 2: 尝试 ASR 转写 (如果文案内容不够丰富)
            text_for_analysis = video.desc or ""
            if len(text_for_analysis) < 50 and video.duration and video.duration > 5:
                video.status = "transcribing"
                await db.commit()
                try:
                    from app.services.asr_service import transcribe_video
                    video_path = await _dy.download_video(video.video_id)
                    if video_path:
                        transcript = await transcribe_video(video_path)
                        if transcript:
                            video.transcript = transcript
                            text_for_analysis = transcript
                            await db.commit()
                except Exception as e:
                    logger.warning("ASR 转写跳过: %s", e)

            # Step 3: AI 语义分析
            if text_for_analysis and len(text_for_analysis) >= 10:
                video.status = "analyzing"
                await db.commit()
                try:
                    from app.services.ai_analysis_service import analyze_text
                    analysis = await analyze_text(
                        text=text_for_analysis,
                        title=video.title or "",
                        author=video.author or "",
                    )
                    if analysis:
                        video.analysis = analysis
                        await db.commit()
                except Exception as e:
                    logger.warning("AI 分析跳过: %s", e)

            video.status = "done"
            video.error_msg = None
            await db.commit()
            logger.info("视频处理完成: [%s] %s", video.video_id, video.title)

        except Exception as e:
            logger.error("视频处理异常 [%s]: %s", video.video_id, e)
            video.status = "failed"
            video.error_msg = str(e)[:500]
            await db.commit()


# ------------------------------------------------------------------ #
#  API 端点
# ------------------------------------------------------------------ #

@router.post("/submit", summary="提交抖音视频链接")
async def submit_video(
    req: SubmitVideoReq,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    # 解析 video_id
    video_id = await _dy.extract_video_id(req.url)
    if not video_id:
        return fail("无法识别抖音视频链接，请检查URL格式")

    # 去重
    existing = (await db.execute(
        select(DouyinVideo).where(DouyinVideo.video_id == video_id)
    )).scalar_one_or_none()

    if existing:
        return ok({
            "id": existing.id,
            "video_id": existing.video_id,
            "status": existing.status,
            "duplicate": True,
        }, msg="该视频已存在")

    # 创建记录
    video = DouyinVideo(
        video_id=video_id,
        url=req.url,
        source=req.source,
        status="pending",
    )
    db.add(video)
    await db.commit()
    await db.refresh(video)

    # 异步处理
    bg.add_task(_process_video, video.id)

    return ok({
        "id": video.id,
        "video_id": video_id,
        "status": "pending",
        "duplicate": False,
    }, msg="已提交，正在后台处理")


@router.get("/videos", summary="视频列表 (分页)")
async def list_videos(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None, description="按状态筛选"),
    keyword: str | None = Query(None, description="搜索标题/描述/作者"),
    db: AsyncSession = Depends(get_db),
):
    q = select(DouyinVideo)

    if status:
        q = q.where(DouyinVideo.status == status)
    if keyword:
        like = f"%{keyword}%"
        q = q.where(
            DouyinVideo.title.ilike(like)
            | DouyinVideo.desc.ilike(like)
            | DouyinVideo.author.ilike(like)
        )

    # 总数
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0

    # 分页
    rows = (await db.execute(
        q.order_by(desc(DouyinVideo.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()

    items = []
    for v in rows:
        items.append({
            "id": v.id,
            "video_id": v.video_id,
            "url": v.url,
            "title": v.title,
            "desc": (v.desc or "")[:200],
            "author": v.author,
            "author_id": v.author_id,
            "cover_url": v.cover_url,
            "duration": v.duration,
            "play_count": v.play_count,
            "like_count": v.like_count,
            "comment_count": v.comment_count,
            "share_count": v.share_count,
            "publish_time": v.publish_time.isoformat() if v.publish_time else None,
            "status": v.status,
            "source": v.source,
            "has_transcript": bool(v.transcript),
            "analysis": v.analysis,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        })

    return ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    })


@router.get("/videos/{video_db_id}", summary="视频详情")
async def get_video_detail(
    video_db_id: int,
    db: AsyncSession = Depends(get_db),
):
    video = await db.get(DouyinVideo, video_db_id)
    if not video:
        return fail("视频不存在", code=404)

    return ok({
        "id": video.id,
        "video_id": video.video_id,
        "url": video.url,
        "share_url": video.share_url,
        "title": video.title,
        "desc": video.desc,
        "author": video.author,
        "author_id": video.author_id,
        "cover_url": video.cover_url,
        "duration": video.duration,
        "play_count": video.play_count,
        "like_count": video.like_count,
        "comment_count": video.comment_count,
        "share_count": video.share_count,
        "publish_time": video.publish_time.isoformat() if video.publish_time else None,
        "transcript": video.transcript,
        "analysis": video.analysis,
        "status": video.status,
        "error_msg": video.error_msg,
        "source": video.source,
        "created_at": video.created_at.isoformat() if video.created_at else None,
        "updated_at": video.updated_at.isoformat() if video.updated_at else None,
    })


@router.post("/videos/{video_db_id}/reanalyze", summary="重新分析视频")
async def reanalyze_video(
    video_db_id: int,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    video = await db.get(DouyinVideo, video_db_id)
    if not video:
        return fail("视频不存在", code=404)

    video.status = "pending"
    video.error_msg = None
    await db.commit()

    bg.add_task(_process_video, video.id)
    return ok({"id": video.id, "status": "pending"}, msg="已重新提交分析")


@router.delete("/videos/{video_db_id}", summary="删除视频记录")
async def delete_video(
    video_db_id: int,
    db: AsyncSession = Depends(get_db),
):
    video = await db.get(DouyinVideo, video_db_id)
    if not video:
        return fail("视频不存在", code=404)

    await db.delete(video)
    await db.commit()
    return ok(msg="删除成功")


# ------------------------------------------------------------------ #
#  关注用户管理
# ------------------------------------------------------------------ #

@router.get("/watch-users", summary="关注用户列表")
async def list_watch_users(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(DouyinWatchUser).order_by(DouyinWatchUser.created_at)
    )).scalars().all()

    return ok([{
        "id": u.id,
        "user_id": u.user_id,
        "nickname": u.nickname,
        "homepage_url": u.homepage_url,
        "is_active": u.is_active,
        "last_scan_at": u.last_scan_at.isoformat() if u.last_scan_at else None,
    } for u in rows])


@router.post("/watch-users", summary="添加关注用户")
async def add_watch_user(
    req: WatchUserReq,
    db: AsyncSession = Depends(get_db),
):
    existing = (await db.execute(
        select(DouyinWatchUser).where(DouyinWatchUser.user_id == req.user_id)
    )).scalar_one_or_none()

    if existing:
        return fail("该用户已在关注列表中")

    user = DouyinWatchUser(
        user_id=req.user_id,
        nickname=req.nickname,
        homepage_url=req.homepage_url,
    )
    db.add(user)
    await db.commit()
    return ok(msg="添加成功")


@router.delete("/watch-users/{user_db_id}", summary="移除关注用户")
async def remove_watch_user(
    user_db_id: int,
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(DouyinWatchUser, user_db_id)
    if not user:
        return fail("用户不存在", code=404)
    await db.delete(user)
    await db.commit()
    return ok(msg="移除成功")


# ================================================================== #
#  新闻联播 (CCTV News) — Tushare 主 + AkShare 备
# ================================================================== #

class CctvSyncReq(BaseModel):
    date: str | None = None          # YYYYMMDD，默认今天
    provider: str | None = None      # 指定大模型 provider，留空用 active


class CctvBackfillReq(BaseModel):
    start: str                        # YYYYMMDD
    end: str                          # YYYYMMDD
    analyze: bool = True


async def _process_cctv_sync(date_str: str, provider: str | None):
    """后台：拉取 + 落库 + 分析单日新闻联播（自建 session）。"""
    from app.core.database import AsyncSessionLocal
    from app.services.cctv_news_service import sync_and_analyze
    async with AsyncSessionLocal() as db:
        try:
            result = await sync_and_analyze(db, date_str, provider)
            logger.info("新闻联播处理完成: %s", result)
        except Exception as e:
            logger.error("新闻联播处理失败 [%s]: %s", date_str, e)


async def _process_cctv_backfill(start: str, end: str, analyze: bool, provider: str | None):
    from app.core.database import AsyncSessionLocal
    from app.services.cctv_news_service import sync_cctv_news_range, analyze_pending_items
    async with AsyncSessionLocal() as db:
        try:
            synced = await sync_cctv_news_range(db, start, end)
            if analyze:
                await analyze_pending_items(db, provider_id=provider)
            logger.info("新闻联播回补完成: %s~%s 共 %d 条", start, end, synced)
        except Exception as e:
            logger.error("新闻联播回补失败 [%s~%s]: %s", start, end, e)


@router.post("/cctv/sync", summary="手动拉取新闻联播 (默认今天)")
async def sync_cctv(req: CctvSyncReq, bg: BackgroundTasks):
    date_str = req.date or datetime.now().strftime("%Y%m%d")
    try:
        datetime.strptime(date_str, "%Y%m%d")
    except ValueError:
        return fail("日期格式错误，应为 YYYYMMDD")
    bg.add_task(_process_cctv_sync, date_str, req.provider)
    return ok({"date": date_str, "status": "processing"}, msg="已提交，正在后台拉取与分析")


@router.post("/cctv/backfill", summary="区间回补历史新闻联播")
async def backfill_cctv(req: CctvBackfillReq, bg: BackgroundTasks):
    try:
        datetime.strptime(req.start, "%Y%m%d")
        datetime.strptime(req.end, "%Y%m%d")
    except ValueError:
        return fail("日期格式错误，应为 YYYYMMDD")
    bg.add_task(_process_cctv_backfill, req.start, req.end, req.analyze, req.provider if hasattr(req, "provider") else None)
    return ok({"start": req.start, "end": req.end, "status": "processing"}, msg="已提交，正在后台回补")


@router.get("/cctv/dates", summary="新闻联播日期汇总 (含条数)")
async def cctv_dates(
    limit: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(
            CctvNewsItem.news_date,
            func.count().label("cnt"),
            func.count(CctvNewsItem.analysis).label("analyzed"),
        )
        .group_by(CctvNewsItem.news_date)
        .order_by(desc(CctvNewsItem.news_date))
        .limit(limit)
    )).all()
    return ok([
        {"news_date": r.news_date.isoformat(), "count": r.cnt, "analyzed": r.analyzed}
        for r in rows
    ])


@router.get("/cctv", summary="新闻联播条目列表 (分页)")
async def list_cctv(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    news_date: str | None = Query(None, description="按日期筛选 YYYY-MM-DD"),
    status: str | None = Query(None, description="pending/analyzing/done/failed"),
    keyword: str | None = Query(None, description="搜索标题/正文"),
    db: AsyncSession = Depends(get_db),
):
    q = select(CctvNewsItem)
    if news_date:
        try:
            d = datetime.strptime(news_date, "%Y-%m-%d").date()
            q = q.where(CctvNewsItem.news_date == d)
        except ValueError:
            return fail("日期格式错误，应为 YYYY-MM-DD")
    if status:
        q = q.where(CctvNewsItem.status == status)
    if keyword:
        like = f"%{keyword}%"
        q = q.where(CctvNewsItem.title.ilike(like) | CctvNewsItem.content.ilike(like))

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0
    rows = (await db.execute(
        q.order_by(desc(CctvNewsItem.news_date), CctvNewsItem.seq.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()

    return ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [{
            "id": r.id,
            "news_date": r.news_date.isoformat(),
            "seq": r.seq,
            "title": r.title,
            "content": (r.content or "")[:300],
            "source": r.source,
            "analysis": r.analysis,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
    })


@router.get("/cctv/items/{item_id}", summary="新闻联播条目详情")
async def get_cctv_item(item_id: int, db: AsyncSession = Depends(get_db)):
    item = await db.get(CctvNewsItem, item_id)
    if not item:
        return fail("条目不存在", code=404)
    return ok({
        "id": item.id,
        "news_date": item.news_date.isoformat(),
        "seq": item.seq,
        "title": item.title,
        "content": item.content,
        "source": item.source,
        "analysis": item.analysis,
        "status": item.status,
        "error_msg": item.error_msg,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    })


@router.post("/cctv/items/{item_id}/reanalyze", summary="重新分析新闻联播条目")
async def reanalyze_cctv_item(
    item_id: int,
    bg: BackgroundTasks,
    provider: str | None = Query(None, description="指定大模型 provider"),
    db: AsyncSession = Depends(get_db),
):
    item = await db.get(CctvNewsItem, item_id)
    if not item:
        return fail("条目不存在", code=404)
    item.status = "pending"
    item.error_msg = None
    await db.commit()

    async def _reanalyze(news_date, prov):
        from app.core.database import AsyncSessionLocal
        from app.services.cctv_news_service import analyze_pending_items
        async with AsyncSessionLocal() as _db:
            await analyze_pending_items(_db, news_date=news_date, provider_id=prov)

    bg.add_task(_reanalyze, item.news_date, provider)
    return ok({"id": item.id, "status": "pending"}, msg="已重新提交分析")


@router.delete("/cctv/{news_date}", summary="删除某日新闻联播")
async def delete_cctv_day(news_date: str, db: AsyncSession = Depends(get_db)):
    try:
        d = datetime.strptime(news_date, "%Y-%m-%d").date()
    except ValueError:
        return fail("日期格式错误，应为 YYYY-MM-DD")
    from sqlalchemy import delete as sa_delete
    await db.execute(sa_delete(CctvNewsItem).where(CctvNewsItem.news_date == d))
    await db.commit()
    return ok(msg="删除成功")


# ================================================================== #
#  X（推特）动态 — twitterapi.io 指定博主拉取 + 美股→A股映射分析
# ================================================================== #

class XWatchUserReq(BaseModel):
    screen_name: str                  # X 用户名(@后handle)
    display_name: str | None = None


async def _process_x_sync(screen_name: str, provider: str | None):
    """后台：拉取 + 落库 + 分析单个 X 博主（自建 session）。"""
    from app.core.database import AsyncSessionLocal
    from app.services.x_service import sync_and_analyze_user
    async with AsyncSessionLocal() as db:
        try:
            result = await sync_and_analyze_user(db, screen_name, provider)
            logger.info("X 博主处理完成: %s", result)
        except Exception as e:
            logger.error("X 博主处理失败 [%s]: %s", screen_name, e)


async def _process_x_scan_all(provider: str | None):
    from app.core.database import AsyncSessionLocal
    from app.services.x_service import scan_all_watch_users
    async with AsyncSessionLocal() as db:
        try:
            result = await scan_all_watch_users(db, provider)
            logger.info("X 全量扫描完成: %s", result)
        except Exception as e:
            logger.error("X 全量扫描失败: %s", e)


# ---- 关注博主管理 ---- #

@router.get("/x/watch-users", summary="X 关注博主列表")
async def list_x_watch_users(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(XWatchUser).order_by(XWatchUser.created_at)
    )).scalars().all()
    return ok([{
        "id": u.id,
        "screen_name": u.screen_name,
        "user_id": u.user_id,
        "display_name": u.display_name,
        "avatar_url": u.avatar_url,
        "is_active": u.is_active,
        "last_tweet_id": u.last_tweet_id,
        "last_scan_at": u.last_scan_at.isoformat() if u.last_scan_at else None,
    } for u in rows])


@router.post("/x/watch-users", summary="添加 X 关注博主")
async def add_x_watch_user(req: XWatchUserReq, db: AsyncSession = Depends(get_db)):
    screen_name = req.screen_name.strip().lstrip("@")
    if not screen_name:
        return fail("请输入有效的 X 用户名")
    existing = (await db.execute(
        select(XWatchUser).where(XWatchUser.screen_name == screen_name)
    )).scalar_one_or_none()
    if existing:
        return fail("该博主已在关注列表中")
    user = XWatchUser(screen_name=screen_name, display_name=req.display_name)
    db.add(user)
    await db.commit()
    return ok(msg="添加成功")


@router.patch("/x/watch-users/{user_db_id}", summary="启用/停用 X 关注博主")
async def toggle_x_watch_user(user_db_id: int, db: AsyncSession = Depends(get_db)):
    user = await db.get(XWatchUser, user_db_id)
    if not user:
        return fail("博主不存在", code=404)
    user.is_active = not user.is_active
    await db.commit()
    return ok({"id": user.id, "is_active": user.is_active}, msg="已更新")


@router.delete("/x/watch-users/{user_db_id}", summary="移除 X 关注博主")
async def remove_x_watch_user(user_db_id: int, db: AsyncSession = Depends(get_db)):
    user = await db.get(XWatchUser, user_db_id)
    if not user:
        return fail("博主不存在", code=404)
    await db.delete(user)
    await db.commit()
    return ok(msg="移除成功")


@router.post("/x/watch-users/{user_db_id}/sync", summary="手动拉取某 X 博主最新推文")
async def sync_x_user(
    user_db_id: int,
    bg: BackgroundTasks,
    provider: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(XWatchUser, user_db_id)
    if not user:
        return fail("博主不存在", code=404)
    bg.add_task(_process_x_sync, user.screen_name, provider)
    return ok({"screen_name": user.screen_name, "status": "processing"}, msg="已提交，正在后台拉取与分析")


@router.post("/x/sync-all", summary="手动全量扫描所有 X 博主")
async def sync_x_all(bg: BackgroundTasks, provider: str | None = Query(None)):
    bg.add_task(_process_x_scan_all, provider)
    return ok({"status": "processing"}, msg="已提交，正在后台全量扫描")


# ---- 推文列表/详情 ---- #

@router.get("/x/posts", summary="X 推文列表 (分页)")
async def list_x_posts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    screen_name: str | None = Query(None, description="按博主筛选"),
    status: str | None = Query(None, description="pending/analyzing/done/failed"),
    keyword: str | None = Query(None, description="搜索正文/作者"),
    db: AsyncSession = Depends(get_db),
):
    q = select(XPost)
    if screen_name:
        q = q.where(XPost.screen_name == screen_name.lstrip("@"))
    if status:
        q = q.where(XPost.status == status)
    if keyword:
        like = f"%{keyword}%"
        q = q.where(XPost.content.ilike(like) | XPost.author_name.ilike(like) | XPost.screen_name.ilike(like))

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0
    rows = (await db.execute(
        q.order_by(desc(XPost.tweet_time), desc(XPost.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()

    return ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [{
            "id": r.id,
            "tweet_id": r.tweet_id,
            "screen_name": r.screen_name,
            "author_name": r.author_name,
            "content": (r.content or "")[:500],
            "lang": r.lang,
            "media": r.media,
            "url": r.url,
            "like_count": r.like_count,
            "retweet_count": r.retweet_count,
            "reply_count": r.reply_count,
            "view_count": r.view_count,
            "tweet_time": r.tweet_time.isoformat() if r.tweet_time else None,
            "analysis": r.analysis,
            "status": r.status,
            "source": r.source,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
    })


@router.get("/x/posts/{post_id}", summary="X 推文详情")
async def get_x_post(post_id: int, db: AsyncSession = Depends(get_db)):
    post = await db.get(XPost, post_id)
    if not post:
        return fail("推文不存在", code=404)
    return ok({
        "id": post.id,
        "tweet_id": post.tweet_id,
        "screen_name": post.screen_name,
        "author_name": post.author_name,
        "content": post.content,
        "lang": post.lang,
        "media": post.media,
        "url": post.url,
        "like_count": post.like_count,
        "retweet_count": post.retweet_count,
        "reply_count": post.reply_count,
        "view_count": post.view_count,
        "tweet_time": post.tweet_time.isoformat() if post.tweet_time else None,
        "analysis": post.analysis,
        "status": post.status,
        "error_msg": post.error_msg,
        "source": post.source,
        "created_at": post.created_at.isoformat() if post.created_at else None,
        "updated_at": post.updated_at.isoformat() if post.updated_at else None,
    })


@router.post("/x/posts/{post_id}/reanalyze", summary="重新分析 X 推文")
async def reanalyze_x_post(
    post_id: int,
    bg: BackgroundTasks,
    provider: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    post = await db.get(XPost, post_id)
    if not post:
        return fail("推文不存在", code=404)
    post.status = "pending"
    post.error_msg = None
    await db.commit()

    async def _reanalyze(sn, prov):
        from app.core.database import AsyncSessionLocal
        from app.services.x_service import analyze_pending_posts
        async with AsyncSessionLocal() as _db:
            await analyze_pending_posts(_db, screen_name=sn, provider_id=prov)

    bg.add_task(_reanalyze, post.screen_name, provider)
    return ok({"id": post.id, "status": "pending"}, msg="已重新提交分析")


@router.delete("/x/posts/{post_id}", summary="删除 X 推文")
async def delete_x_post(post_id: int, db: AsyncSession = Depends(get_db)):
    post = await db.get(XPost, post_id)
    if not post:
        return fail("推文不存在", code=404)
    await db.delete(post)
    await db.commit()
    return ok(msg="删除成功")
