"""观点共识、次日验证与盘前盘后简报

把一个时间窗口内已分析的抖音 / X / 新闻联播内容汇总成「市场在说什么」（观点共识），
等下一个交易日收盘后，再用实际涨跌检验其中看多、看空个股的命中率（次日验证），
并把情绪快照、连板梯队、题材热度、龙虎榜与共识拼成盘前 / 盘后简报。

共识只是对舆情的统计，不是投资建议；验证记录是对「这批声音有没有参考价值」的客观留痕，
样本少的时候命中率波动很大，所以接口里始终带着样本数。

时间口径：X 的发文时间按 UTC 存（解析时去掉了时区），抖音按本机本地时间存，新闻联播只有日期。
这里统一换算成北京时间（UTC + 8 小时）后再切窗口；新闻联播按当天 19:30 播出计。
"""
from __future__ import annotations

import logging
import re
import statistics
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Sequence

from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

SOURCES = ("douyin", "x", "cctv")
SOURCE_LABELS = {"douyin": "抖音", "x": "X", "cctv": "新闻联播"}
SENTIMENTS = ("positive", "negative", "neutral")
SENTIMENT_LABELS = {"positive": "看多", "negative": "看空", "neutral": "中性"}
STANCE_LABELS = {"偏多": "偏多", "偏空": "偏空", "分歧": "多空分歧", "样本不足": "样本不足"}
PERIODS = ("pre_market", "post_market")
PERIOD_LABELS = {"pre_market": "盘前", "post_market": "盘后"}

UTC_OFFSET = timedelta(hours=8)          # 北京时间 = UTC + 8
CCTV_AIR_TIME = (19, 30)                 # 新闻联播按 19:30 播出计
MIN_MENTION_FOR_STANCE = 2               # 至少被提到两次才给个股定性
MIN_BREADTH_ROWS = 1000                  # 全市场涨跌条数达到这个数才算当日行情已就绪


# ──────────────────────────────────────────────
# 纯函数：清洗与归类
# ──────────────────────────────────────────────

def clean_stock_name(name: str) -> str:
    return (name or "").replace(" ", "").replace("*", "").strip()


def usable_stock_names(names: Iterable[str]) -> list[str]:
    """能拿来在文本里匹配的股票简称。

    过短的名称（如两字简称）在正常文本里太容易撞上别的意思；带 XD / XR / DR 前缀的是除权除息日的临时写法。
    """
    out = set()
    for raw in names:
        name = clean_stock_name(raw)
        if len(name) >= 3 and not re.match(r"^(XD|XR|DR)", name):
            out.add(name)
    return sorted(out)


def find_mentions(text: str, names: Sequence[str]) -> list[str]:
    return [name for name in names if name in text]


def normalize_sentiment(value: Any) -> str:
    """不同来源、不同模型写法不一，收敛到三种取值；认不出的算中性，不猜方向。"""
    text = str(value or "").strip().lower()
    if text in SENTIMENTS:
        return text
    if text in ("bullish", "optimistic", "积极", "看多", "利好", "正面"):
        return "positive"
    if text in ("bearish", "pessimistic", "消极", "看空", "利空", "负面"):
        return "negative"
    return "neutral"


_RELATED_FLAG = {"douyin": "finance_related", "x": "is_a_share_related", "cctv": "market_related"}
_RELATED_KEYS = {
    "douyin": ("finance_topics", "keywords"),
    "x": ("related_sectors", "keywords"),
    "cctv": ("related_industries", "related_concepts", "keywords"),
}


def is_market_related(source: str, analysis: dict) -> bool:
    flag = analysis.get(_RELATED_FLAG.get(source, ""))
    if isinstance(flag, bool):
        return flag
    if isinstance(flag, str):
        return flag.strip().lower() in ("true", "1", "yes")
    return True   # 分析结果里没有这个字段时，按与市场相关处理


def related_terms(source: str, analysis: dict) -> list[str]:
    """分析结果给出的板块、题材、关键词。自由文本，只做长度过滤，不做归并。"""
    terms: list[str] = []
    for key in _RELATED_KEYS.get(source, ()):
        value = analysis.get(key)
        items = value if isinstance(value, list) else [value] if isinstance(value, str) else []
        for item in items:
            text = str(item or "").strip()
            if 2 <= len(text) <= 12:
                terms.append(text)
    return terms


def related_stock_names(source: str, analysis: dict, names: Sequence[str]) -> list[str]:
    """X 的分析结果直接给出了相关个股，用股票简称表去对；对不上的不硬凑。"""
    values = analysis.get("related_stocks") if source == "x" else None
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for value in values:
        text = str(value or "").replace(" ", "")
        hits = [n for n in names if n == text]
        out += hits or [n for n in names if len(n) >= 3 and n in text]
    return sorted(set(out))


def stance_of(entry: dict) -> str:
    """一只个股在这批内容里被看多还是看空。提得太少、或多空差不多，就不下结论。"""
    pos, neg, mentions = entry["positive"], entry["negative"], entry["mentions"]
    if mentions < MIN_MENTION_FOR_STANCE or pos + neg == 0:
        return "样本不足"
    if pos >= 2 and pos > neg * 1.5:
        return "偏多"
    if neg >= 2 and neg > pos * 1.5:
        return "偏空"
    return "分歧"


# ──────────────────────────────────────────────
# 纯函数：共识
# ──────────────────────────────────────────────

def build_consensus(posts: Sequence[dict], stock_names: Sequence[str], *, top_posts: int = 8) -> dict:
    """把窗口内的内容汇总成共识。

    每条内容：source（douyin / x / cctv）、title、content、author、time、url、engagement、analysis。
    """
    by_source = {s: {"total": 0, "related": 0, "positive": 0, "negative": 0, "neutral": 0} for s in SOURCES}
    sentiment = {key: 0 for key in SENTIMENTS}
    stocks: dict[str, dict] = {}
    themes: dict[str, dict] = {}
    candidates: list[dict] = []

    for post in posts:
        source = post.get("source")
        analysis = post.get("analysis") or {}
        if source not in by_source:
            continue
        by_source[source]["total"] += 1
        if not is_market_related(source, analysis):
            continue
        stance = normalize_sentiment(analysis.get("sentiment"))
        by_source[source]["related"] += 1
        by_source[source][stance] += 1
        sentiment[stance] += 1

        text = " ".join(str(post.get(key) or "") for key in ("title", "content"))
        for name in set(find_mentions(text, stock_names)) | set(related_stock_names(source, analysis, stock_names)):
            entry = stocks.setdefault(name, {"name": name, "mentions": 0, "positive": 0, "negative": 0, "neutral": 0})
            entry["mentions"] += 1
            entry[stance] += 1
        for term in related_terms(source, analysis):
            entry = themes.setdefault(term, {"term": term, "mentions": 0, "positive": 0, "negative": 0, "neutral": 0})
            entry["mentions"] += 1
            entry[stance] += 1

        candidates.append({
            "source": source, "source_label": SOURCE_LABELS[source], "title": (post.get("title") or "")[:60],
            "author": post.get("author") or "", "time": post.get("time"), "url": post.get("url") or "",
            "sentiment": stance, "sentiment_label": SENTIMENT_LABELS[stance],
            "summary": str(analysis.get("summary") or "")[:120],
            "signal": str(analysis.get("investment_signal") or analysis.get("policy_signal") or "")[:120],
            "engagement": post.get("engagement") or 0,
        })

    stock_list = sorted(stocks.values(), key=lambda e: (-e["mentions"], e["name"]))
    for entry in stock_list:
        entry["stance"] = stance_of(entry)
    related = sum(sentiment.values())
    return {
        "total": sum(item["total"] for item in by_source.values()),
        "related": related,
        "by_source": by_source,
        "sentiment": sentiment,
        "bull_share": round(sentiment["positive"] / related * 100, 1) if related else None,
        "stocks": stock_list[:60],
        "themes": sorted(themes.values(), key=lambda e: (-e["mentions"], e["term"]))[:30],
        "top_posts": sorted(candidates, key=lambda p: -p["engagement"])[:top_posts],
    }


def summarize(consensus: dict) -> str:
    related, sentiment = consensus["related"], consensus["sentiment"]
    if not related:
        return f"窗口内共 {consensus['total']} 条已分析内容，没有与市场相关的。"
    share = lambda key: sentiment[key] / related * 100   # noqa: E731
    parts = [f"窗口内共 {consensus['total']} 条已分析内容，其中与市场相关 {related} 条："
             f"看多 {share('positive'):.0f}%、看空 {share('negative'):.0f}%、中性 {share('neutral'):.0f}%"]
    named = [e for e in consensus["stocks"] if e["mentions"] >= MIN_MENTION_FOR_STANCE]
    if named:
        parts.append("被提及较多：" + "、".join(
            f"{e['name']}（{e['mentions']} 次，{STANCE_LABELS[e['stance']]}）" for e in named[:6]))
    themes = [t["term"] for t in consensus["themes"][:6]]
    if themes:
        parts.append("提到较多的板块或题材：" + "、".join(themes))
    return "；".join(parts) + "。"


# ──────────────────────────────────────────────
# 纯函数：验证
# ──────────────────────────────────────────────

def verify_consensus(stocks: Sequence[dict], returns: dict[str, float], market_returns: Sequence[float]) -> dict:
    """用目标交易日的涨跌检验共识里的个股。

    returns 是「股票简称 → 当日涨跌幅」，market_returns 是当日全市场涨跌幅，用作基准。
    """
    rows = []
    for entry in stocks:
        if entry.get("stance") not in ("偏多", "偏空", "分歧"):
            continue
        change = returns.get(entry["name"])
        if change is None:
            continue
        rows.append({"name": entry["name"], "stance": entry["stance"], "mentions": entry["mentions"],
                     "next_return": round(float(change), 2)})
    bull = [r for r in rows if r["stance"] == "偏多"]
    bear = [r for r in rows if r["stance"] == "偏空"]

    def rate(items: list[dict], up: bool) -> float | None:
        if not items:
            return None
        hits = sum(1 for r in items if (r["next_return"] > 0 if up else r["next_return"] < 0))
        return round(hits / len(items) * 100, 1)

    baseline = round(sum(1 for r in market_returns if r > 0) / len(market_returns) * 100, 1) if market_returns else None
    samples = len(bull) + len(bear)
    return {
        "bull_samples": len(bull), "bear_samples": len(bear),
        "bull_hit_rate": rate(bull, True), "bear_hit_rate": rate(bear, False),
        "baseline_up_ratio": baseline,
        "market_median": round(statistics.median(market_returns), 2) if market_returns else None,
        "stocks": rows,
        "verdict": _verdict(len(bull), rate(bull, True), len(bear), rate(bear, False), baseline, samples),
        "note": ("样本很少，命中率波动极大，不能据此判断这批声音有没有参考价值" if samples < 10
                 else "命中率是事后统计，不代表今后的表现"),
    }


def _verdict(n_bull: int, bull: float | None, n_bear: int, bear: float | None, baseline: float | None, samples: int) -> str:
    if samples == 0:
        return "共识里没有提到两次以上、且能对上行情的个股，无法验证。"
    parts = []
    if n_bull:
        base = f"，全市场上涨占比 {baseline:.0f}%" if baseline is not None else ""
        parts.append(f"被看多的 {n_bull} 只个股次日上涨的占 {bull:.0f}%{base}")
    if n_bear:
        parts.append(f"被看空的 {n_bear} 只个股次日下跌的占 {bear:.0f}%")
    return "；".join(parts) + "。"


# ──────────────────────────────────────────────
# 读库
# ──────────────────────────────────────────────

async def load_stock_names(db: AsyncSession) -> list[str]:
    from app.models.market import StockBasic

    names = (await db.execute(select(StockBasic.name).where(StockBasic.list_status == "L"))).scalars().all()
    return usable_stock_names(names)


def _engagement(source: str, row) -> int:
    num = lambda v: int(v or 0)   # noqa: E731
    if source == "douyin":
        return num(row.play_count) + num(row.like_count) * 5 + num(row.comment_count) * 10 + num(row.share_count) * 20
    if source == "x":
        return num(row.like_count) + num(row.retweet_count) * 3 + num(row.reply_count) * 2 + num(row.view_count) // 100
    return {"high": 100, "medium": 50}.get(str((row.analysis or {}).get("importance")), 10)


async def load_posts(db: AsyncSession, start: datetime, end: datetime) -> list[dict]:
    """读取窗口 [start, end) 内已分析的内容，时间统一换算成北京时间。"""
    from app.models.news import CctvNewsItem, DouyinVideo, XPost

    posts: list[dict] = []
    videos = (await db.execute(
        select(DouyinVideo).where(
            DouyinVideo.status == "done",
            func.coalesce(DouyinVideo.publish_time, DouyinVideo.created_at) >= start,
            func.coalesce(DouyinVideo.publish_time, DouyinVideo.created_at) < end,
        )
    )).scalars().all()
    for v in videos:
        posts.append({
            "source": "douyin", "title": v.title or "", "content": v.desc or "", "author": v.author or "",
            "time": v.publish_time or v.created_at, "url": v.share_url or v.url or "",
            "engagement": _engagement("douyin", v), "analysis": v.analysis or {},
        })
    posts_x = (await db.execute(
        select(XPost).where(XPost.status == "done", XPost.tweet_time >= start - UTC_OFFSET, XPost.tweet_time < end - UTC_OFFSET)
    )).scalars().all()
    for p in posts_x:
        posts.append({
            "source": "x", "title": "", "content": p.content or "", "author": p.author_name or p.screen_name or "",
            "time": (p.tweet_time + UTC_OFFSET) if p.tweet_time else None, "url": p.url or "",
            "engagement": _engagement("x", p), "analysis": p.analysis or {},
        })
    items = (await db.execute(
        select(CctvNewsItem).where(
            CctvNewsItem.status == "done",
            CctvNewsItem.news_date >= start.date() - timedelta(days=1),
            CctvNewsItem.news_date <= end.date(),
        )
    )).scalars().all()
    for item in items:
        aired = datetime.combine(item.news_date, datetime.min.time()).replace(hour=CCTV_AIR_TIME[0], minute=CCTV_AIR_TIME[1])
        if not start <= aired < end:
            continue
        posts.append({
            "source": "cctv", "title": item.title or "", "content": item.content or "", "author": "新闻联播",
            "time": aired, "url": "", "engagement": _engagement("cctv", item), "analysis": item.analysis or {},
        })
    return posts


async def day_returns(db: AsyncSession, day: date) -> tuple[dict[str, float], list[float]]:
    """某个交易日的「股票简称 → 涨跌幅」与全市场涨跌幅列表。行情未就绪时返回空。"""
    from app.models.market import StockBasic, StockDaily

    rows = (await db.execute(
        select(StockBasic.name, StockDaily.pct_chg).join(StockDaily, StockDaily.ts_code == StockBasic.ts_code)
        .where(StockDaily.trade_date == day, StockDaily.pct_chg.isnot(None))
    )).all()
    if len(rows) < MIN_BREADTH_ROWS:
        return {}, []
    values = [float(pct) for _, pct in rows]
    return {clean_stock_name(name): float(pct) for name, pct in rows if name}, values


def target_date_of(period: str, trade_date: date, next_trading_day: date | None) -> date | None:
    """共识该用哪一天的走势来检验：盘前共识看当天，盘后共识看下一个交易日。"""
    return trade_date if period == "pre_market" else next_trading_day


async def next_trading_day(db: AsyncSession, day: date) -> date | None:
    """day 之后（不含当天）的第一个交易日；日历表覆盖不到时返回 None。"""
    from app.services.tushare_service import TushareService

    days = await TushareService().trading_days(db, day + timedelta(days=1), day + timedelta(days=20))
    return days[0] if days else None


def consensus_window(period: str, trade_date: date) -> tuple[datetime, datetime]:
    """盘前：上一交易日收盘后到开盘前；盘后：开盘前到晚上（覆盖新闻联播）。"""
    if period == "pre_market":
        return datetime.combine(trade_date - timedelta(days=1), time(15, 0)), datetime.combine(trade_date, time(8, 30))
    return datetime.combine(trade_date, time(8, 30)), datetime.combine(trade_date, time(20, 0))


# ──────────────────────────────────────────────
# 共识：计算并落库
# ──────────────────────────────────────────────

def jsonable(consensus: dict) -> dict:
    return {**consensus, "top_posts": [{**p, "time": p["time"].isoformat() if isinstance(p["time"], datetime) else p["time"]}
                                       for p in consensus["top_posts"]]}


async def build_and_save(db: AsyncSession, trade_date: date, period: str, start: datetime, end: datetime) -> dict:
    from app.models.viewpoint import ViewpointConsensus

    names = await load_stock_names(db)
    posts = await load_posts(db, start, end)
    consensus = build_consensus(posts, names)
    consensus["summary"] = summarize(consensus)
    row = {
        "trade_date": trade_date, "period": period, "window_start": start, "window_end": end,
        "total": consensus["total"], "related": consensus["related"], "by_source": consensus["by_source"],
        "sentiment": consensus["sentiment"], "stocks": consensus["stocks"], "themes": consensus["themes"],
        "top_posts": jsonable(consensus)["top_posts"], "summary": consensus["summary"],
    }
    stmt = insert(ViewpointConsensus).values(**row)
    stmt = stmt.on_conflict_do_update(index_elements=["trade_date", "period"],
                                      set_={k: getattr(stmt.excluded, k) for k in row if k not in ("trade_date", "period")})
    await db.execute(stmt)
    await db.commit()
    logger.info("观点共识 %s %s：%s", trade_date, PERIOD_LABELS[period], consensus["summary"])
    return consensus


# ──────────────────────────────────────────────
# 验证：计算并落库
# ──────────────────────────────────────────────

async def verify_pending(db: AsyncSession, limit: int = 60) -> list[dict]:
    """给还没有验证记录的共识补验证；目标交易日行情未就绪的跳过。"""
    from app.models.viewpoint import ViewpointCheck, ViewpointConsensus
    from app.services.tushare_service import TushareService

    rows = (await db.execute(
        select(ViewpointConsensus).order_by(desc(ViewpointConsensus.trade_date)).limit(limit)
    )).scalars().all()
    checked = set((await db.execute(select(ViewpointCheck.trade_date, ViewpointCheck.period))).all())
    results = []
    for row in rows:
        if (row.trade_date, row.period) in checked:
            continue
        nxt = await next_trading_day(db, row.trade_date)
        target = target_date_of(row.period, row.trade_date, nxt)
        if target is None:
            continue
        returns, market = await day_returns(db, target)
        if not returns:
            continue      # 行情还没就绪，下次再验
        result = verify_consensus(row.stocks or [], returns, market)
        stmt = insert(ViewpointCheck).values(
            trade_date=row.trade_date, period=row.period, target_date=target,
            bull_samples=result["bull_samples"], bear_samples=result["bear_samples"],
            bull_hit_rate=result["bull_hit_rate"], bear_hit_rate=result["bear_hit_rate"],
            baseline_up_ratio=result["baseline_up_ratio"], market_median=result["market_median"],
            stocks=result["stocks"], note=result["note"],
        )
        await db.execute(stmt.on_conflict_do_update(
            index_elements=["trade_date", "period"],
            set_={k: getattr(stmt.excluded, k) for k in (
                "target_date", "bull_samples", "bear_samples", "bull_hit_rate", "bear_hit_rate",
                "baseline_up_ratio", "market_median", "stocks", "note", "checked_at")},
        ))
        results.append({"trade_date": str(row.trade_date), "period": row.period, "target_date": str(target), **{
            k: result[k] for k in ("bull_samples", "bear_samples", "bull_hit_rate", "bear_hit_rate", "verdict")}})
    await db.commit()
    return results


# ──────────────────────────────────────────────
# 简报
# ──────────────────────────────────────────────

async def build_brief(db: AsyncSession, trade_date: date, period: str) -> dict:
    """盘前 / 盘后简报：情绪、梯队、题材、共识、龙虎榜、验证留痕。全部由程序从库里拼装。"""
    from app.models.short_term import MarketEmotionSnapshot, StockTopList
    from app.models.viewpoint import ViewpointCheck, ViewpointConsensus
    from app.services import market_emotion
    from app.services.tushare_service import TushareService

    svc = TushareService()
    prev = await svc.latest_trading_day(db, trade_date - timedelta(days=1))
    ref_day = prev if period == "pre_market" else trade_date      # 盘前看上一交易日，盘后看当天
    sections: list[dict] = []

    snapshot = (await db.execute(
        select(MarketEmotionSnapshot).where(MarketEmotionSnapshot.trade_date == ref_day)
    )).scalar_one_or_none()
    if snapshot is not None:
        raw = snapshot.raw or {}
        trend = raw.get("trend_vs_prev3")
        lines = [f"总分 {float(snapshot.emotion_score):.1f}，阶段「{snapshot.phase}」"
                 + (f"，较前三日均值 {trend:+.1f}" if trend is not None else "")
                 + f"，置信度 {snapshot.confidence}。", *market_emotion.factor_lines(raw.get("factors") or {})]
        sections.append({"title": f"市场情绪（{ref_day}）", "lines": lines})
    else:
        sections.append({"title": f"市场情绪（{ref_day}）", "lines": ["该交易日还没有情绪快照。"]})

    if ref_day:
        inputs = await market_emotion.collect_inputs(db, ref_day, await svc.latest_trading_day(db, ref_day - timedelta(days=1)))
        if inputs.pool:
            ladder = market_emotion.build_ladder(inputs)
            top = ladder["levels"][0] if ladder["levels"] else None
            lines = [f"涨停 {ladder['limit_up']} 家，连板 {ladder['lianban']} 家，炸板 {ladder['broken_count']} 家，跌停 {ladder['limit_down_count']} 家。"]
            if top:
                names = "、".join(s["name"] for s in top["stocks"][:4])
                lines.append(f"最高 {top['height']} 连板：{names}。" + (f"晋级率 {top['promotion_rate']:.0f}%。" if top["promotion_rate"] is not None else ""))
            rates = [f"{lv['height']} 板 {lv['promotion_rate']:.0f}%" for lv in ladder["levels"] if lv["promotion_rate"] is not None]
            if rates:
                lines.append("各层晋级率：" + "，".join(rates) + "。")
            sections.append({"title": f"连板梯队（{ref_day}）", "lines": lines})
            themes = market_emotion.build_theme_heat(inputs, top_n=5)
            if themes:
                sections.append({"title": f"题材热度（{ref_day}）", "lines": [
                    "、".join(f"{t['theme']}（涨停 {t['limit_up']} 只，最高 {t['max_height']} 板）" for t in themes) + "。"]})

    consensus = (await db.execute(
        select(ViewpointConsensus).where(ViewpointConsensus.trade_date == trade_date, ViewpointConsensus.period == period)
    )).scalar_one_or_none()
    if consensus is not None:
        sections.append({"title": f"观点共识（{PERIOD_LABELS[period]}，{consensus.window_start:%m-%d %H:%M} ~ {consensus.window_end:%m-%d %H:%M}）",
                         "lines": [consensus.summary or ""]})
    else:
        sections.append({"title": f"观点共识（{PERIOD_LABELS[period]}）", "lines": ["该时段还没有观点共识。"]})

    if period == "post_market":
        tops = (await db.execute(
            select(StockTopList).where(StockTopList.trade_date == trade_date).order_by(StockTopList.net_amount.desc()).limit(5)
        )).scalars().all()
        lows = (await db.execute(
            select(StockTopList).where(StockTopList.trade_date == trade_date).order_by(StockTopList.net_amount.asc()).limit(5)
        )).scalars().all()
        if tops or lows:
            sections.append({"title": f"龙虎榜（{trade_date}）", "lines": [
                "净买入居前：" + "、".join(f"{t.name} {float(t.net_amount) / 1e8:+.2f} 亿" for t in tops) + "。",
                "净卖出居前：" + "、".join(f"{t.name} {float(t.net_amount) / 1e8:+.2f} 亿" for t in lows) + "。",
            ]})

    checks = (await db.execute(
        select(ViewpointCheck).order_by(desc(ViewpointCheck.checked_at)).limit(5)
    )).scalars().all()
    if checks:
        sections.append({"title": "共识验证留痕（最近 5 次）", "lines": [
            f"{c.trade_date} {PERIOD_LABELS.get(c.period, c.period)}：" + _verdict(
                c.bull_samples, float(c.bull_hit_rate) if c.bull_hit_rate is not None else None,
                c.bear_samples, float(c.bear_hit_rate) if c.bear_hit_rate is not None else None,
                float(c.baseline_up_ratio) if c.baseline_up_ratio is not None else None,
                c.bull_samples + c.bear_samples)
            for c in checks]})

    return {"trade_date": trade_date, "period": period, "period_label": PERIOD_LABELS[period],
            "generated_at": datetime.utcnow(), "sections": sections, "text": brief_text(sections),
            "note": "简报由程序根据本地数据拼装，不构成投资建议。"}


def brief_text(sections: Sequence[dict]) -> str:
    """把简报的各个板块拼成一段纯文本（接口与通知共用同一份）。"""
    parts = [part for section in sections for part in (f"【{section['title']}】", *section["lines"], "")]
    return "\n".join(parts).strip()

