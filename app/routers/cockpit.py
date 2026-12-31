"""市场驾驶舱实时数据代理路由（挂载在 /api/v1/market 下，继承鉴权）。"""
from fastapi import APIRouter, Body, Query

from app.core.response import fail, ok

router = APIRouter()

# ==================================================================== #
# 市场驾驶舱实时数据（服务端代理东财/腾讯/新浪/币安/CNBC，规避跨域）
# ==================================================================== #

@router.get("/moneyflow", summary="主力净流入排行（东财实时）")
async def get_moneyflow(n: int = Query(15, ge=5, le=50)):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_moneyflow(n))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("moneyflow proxy failed: %s", e)
        return ok([])


@router.get("/board-flow", summary="板块资金流向（东财分钟累计净流入）")
async def get_board_flow(n: int = Query(16, ge=6, le=20)):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_board_flow(n))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("board-flow proxy failed: %s", e)
        return ok([])


@router.get("/boards", summary="板块热点榜（腾讯 行业/概念）")
async def get_boards(
    kind: str = Query("01", description="01=行业 02=概念"),
    dir: int = Query(0, description="0=领涨 1=领跌"),
    n: int = Query(40, ge=10, le=100),
):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_boards(kind, dir, n))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("boards proxy failed: %s", e)
        return ok([])


@router.get("/commodities", summary="大宗商品（腾讯/新浪/币安）")
async def get_commodities():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_commodities())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("commodities proxy failed: %s", e)
        return ok([])


@router.get("/treasuries", summary="美债收益率曲线（CNBC）")
async def get_treasuries():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_treasuries())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("treasuries proxy failed: %s", e)
        return ok([])


@router.get("/treasury-history", summary="美债收益率历史月度曲线（本地存档 25 年 + 当年在线补充）")
async def get_treasury_history():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_treasury_history())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("treasury-history proxy failed: %s", e)
        return ok([])


@router.get("/quotes", summary="批量报价（腾讯，统一报价中心用）")
async def get_quotes(codes: str = Query(..., description="逗号分隔的腾讯代码，如 sh000001,sz399001")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_quotes([c for c in codes.split(",") if c]))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("quotes proxy failed: %s", e)
        return ok({})


@router.get("/minute", summary="个股/指数分时线（腾讯）")
async def get_minute(code: str = Query(..., description="腾讯代码")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_minute(code))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("minute proxy failed: %s", e)
        return ok({"code": code, "prec": 0, "points": []})


@router.get("/batch-minute", summary="批量分时线（≤30）")
async def get_batch_minute(codes: str = Query(..., description="逗号分隔的腾讯代码")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_batch_minute([c for c in codes.split(",") if c]))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("batch-minute proxy failed: %s", e)
        return ok({})


@router.get("/news", summary="7×24 快讯（新浪 + 华尔街见闻）")
async def get_news(size: int = Query(60, ge=10, le=100)):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_news(size))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("news proxy failed: %s", e)
        return ok([])


@router.get("/stock-suggest", summary="股票搜索联想（新浪/东财 suggest，返回 code/name/pinyin）")
async def get_stock_search(q: str = Query(..., description="名称/拼音/代码")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_stock_search(q))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("stock-search proxy failed: %s", e)
        return ok([])


@router.get("/stock-flows", summary="个股资金流批量（东财主力净额/净占比）")
async def get_stock_flows(codes: str = Query(..., description="逗号分隔的腾讯代码")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_stock_flows([c for c in codes.split(",") if c]))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("stock-flows proxy failed: %s", e)
        return ok({})


@router.get("/board-moneyflow", summary="板块成分股主力净流入（东财）")
async def get_board_moneyflow(
    code: str = Query(..., description="东财板块代码，如 BK0475"),
    n: int = Query(15, ge=5, le=50),
):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_board_moneyflow(code, n))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("board-moneyflow proxy failed: %s", e)
        return ok([])


@router.get("/stock-boards", summary="个股所属板块（行业/地域/概念）")
async def get_stock_boards(code: str = Query(..., description="腾讯代码")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_stock_boards(code))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("stock-boards proxy failed: %s", e)
        return ok({"code": code, "industry": "", "area": "", "concepts": []})


@router.get("/board-stocks", summary="板块成分股（腾讯 PriceRatio 排序）")
async def get_board_stocks(
    code: str = Query(..., description="腾讯板块代码 bd_code"),
    n: int = Query(12, ge=5, le=100),
    dir: int = Query(0, ge=0, le=1),
):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_board_stocks(code, n, dir))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("board-stocks proxy failed: %s", e)
        return ok([])


# ── 商品价格页（/goods） ──────────────────────────────────
@router.get("/futures", summary="期货批量报价（新浪 nf_/hf_ + 币安 BTC）")
async def get_futures(list: str = Query(..., description="逗号分隔的期货代码，如 nf_AU0,hf_GC,BTCUSDT")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_futures([c for c in list.split(",") if c]))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("futures proxy failed: %s", e)
        return ok({})


@router.get("/future-daily", summary="期货日线 K 线（新浪，全历史）")
async def get_future_daily(code: str = Query(..., description="期货代码，如 nf_RB0 / hf_GC")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_future_daily(code))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("future-daily proxy failed: %s", e)
        return ok({"code": code, "points": []})


@router.get("/batch-future-daily", summary="批量期货日线 K 线（≤30）")
async def get_batch_future_daily(codes: str = Query(..., description="逗号分隔的期货代码，如 nf_AU0,hf_GC")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_batch_future_daily([c for c in codes.split(",") if c]))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("batch-future-daily proxy failed: %s", e)
        return ok({})


@router.get("/spot-table", summary="现期对照表（生意社）")
async def get_spot_table():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_spot_table())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("spot-table proxy failed: %s", e)
        return ok({"date": "", "rows": [], "history": {}})


@router.get("/chem-spot", summary="化工现货（生意社报价中心）")
async def get_chem_spot(
    id: str = Query(..., description="生意社商品 ID"),
    name: str = Query("", description="品名（用于历史积累键）"),
):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_chem_spot(id, name))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("chem-spot proxy failed: %s", e)
        return ok(None)


# ── 财报窗口页（/fin） ────────────────────────────────────
@router.get("/finance-main", summary="单公司主指标（东财 F10，近 12 期 + 主营/负债/现金流）")
async def get_finance_main(code: str = Query(..., description="股票代码，如 sh600519")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_finance_main(code))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("finance-main proxy failed: %s", e)
        return ok(None)


@router.get("/finance-board", summary="财报宏观包（盈利榜 + 行业聚合 + 披露日历）")
async def get_finance_board(period: str = Query("", description="报告期 YYYY-MM-DD，空=最近期")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_finance_board(period))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("finance-board proxy failed: %s", e)
        return ok({"period": period, "disclosed": 0, "stocks": [], "industries": [], "calendar": []})


@router.get("/finance-forecast", summary="业绩预告（东财，预喜/预悲统计）")
async def get_finance_forecast(period: str = Query("", description="报告期 YYYY-MM-DD，空=最近期")):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_finance_forecast(period))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("finance-forecast proxy failed: %s", e)
        return ok({"period": period, "stats": {"good": 0, "bad": 0, "neutral": 0}, "items": []})


# ── AI 行业观察页（/ai） ──────────────────────────────────
@router.get("/ai-infra", summary="AI 基础设施资本出清与复合 ROI（锚点+外推）")
async def get_ai_infra():
    from app.services import cockpit_feeds
    return ok(await cockpit_feeds.fetch_ai_infra())


@router.get("/spend-index", summary="TrakToken 支出指数（TTSI，RSS）")
async def get_spend_index():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_spend_index())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("spend-index proxy failed: %s", e)
        return fail(str(e), 502)


@router.get("/openrouter-usage", summary="OpenRouter 大模型 Token 消耗量（需 key）")
async def get_openrouter_usage():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_openrouter_usage())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("openrouter-usage proxy failed: %s", e)
        return fail(str(e), 502)


@router.get("/aa-models", summary="Artificial Analysis 全模型定价（需 key，本地快照兜底）")
async def get_aa_models():
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_aa_models())
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("aa-models proxy failed: %s", e)
        return fail(str(e), 502)


# ── 产业链 · 问财智能选股 / 文本解析 ────────────────────────
@router.get("/mystery-select", summary="问财智能选股（iWenCai，需 IWENCAI_API_KEY）")
async def get_mystery_select(
    query: str = Query(..., description="选股自然语言查询"),
    limit: int = Query(30, ge=1, le=80),
    page: int = Query(1, ge=1),
):
    from app.services import cockpit_feeds
    try:
        return ok(await cockpit_feeds.fetch_mystery_select(query, limit, page))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("mystery-select proxy failed: %s", e)
        return fail(str(e), 502)


@router.post("/chain-parse", summary="产业链文本解析（本地正则，从问财结论提取个股并分段）")
async def post_chain_parse(body: dict):
    from app.services import cockpit_feeds
    try:
        return ok(cockpit_feeds.handle_chain_parse(body.get("name", ""), body.get("content", "")))
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("chain-parse failed: %s", e)
        return fail(str(e), 500)
