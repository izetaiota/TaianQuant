"""ETF 定期报告前十大持有人抓取与 PDF 表格解析器

由于 Tushare `top10_holders` / `top10_floatholders` 对 ETF 返回 0 行，本模块通过：
1. 东方财富/天天基金定期公告接口 (`api.fund.eastmoney.com/f10/JJGG`) + 东方财富公告 PDF
   （统一支持沪市 `510*/588*/56*` 与深市 `159*` ETF 的年报/中报原文）；
2. 巨潮资讯 (`cninfo.com.cn/new/data/fund_stock.json` + `hisAnnouncement/query`) 作为深市 ETF 备用源；
使用 `pypdf`（或 `pdfplumber`）提取「期末上市基金前十名持有人 / 前十名场内基金份额持有人」明细。
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from io import BytesIO
from typing import Any

import httpx

from app.services.institution_service import is_national_team_holder

logger = logging.getLogger(__name__)

_EM_JJGG_URL = "https://api.fund.eastmoney.com/f10/JJGG"
_EM_PDF_URL = "https://pdf.dfcfw.com/pdf/H2_{id}_1.pdf"
_EM_ANN_PAGE_URL = "https://fundf10.eastmoney.com/jjgg_{code}_3.html"

_CNINFO_FUND_LIST_URL = "https://www.cninfo.com.cn/new/data/fund_stock.json"
_CNINFO_QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
_CNINFO_STATIC_BASE = "https://static.cninfo.com.cn/"

_HEADERS_EM = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Referer": "https://fundf10.eastmoney.com/",
}
_HEADERS_CN = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.cninfo.com.cn/",
}

_TRAIL_NUM_RE = re.compile(r"^(?P<name>.*?)\s*(?P<shares>\d[\d,]*\.\d+|\d[\d,]{2,})\s+(?P<ratio>\d+(?:\.\d+)?)%?\s*$")
_RANK_START_RE = re.compile(r"^\s*(?P<rank>10|[1-9])(?:\s+(?P<rest>.*))?$")
_HEADING_MARKERS = (
    "期末上市基金前十名持有人",
    "前十名场内基金份额持有人",
    "前十名基金份额持有人",
)
_STOP_MARKERS = ("9.3", "9.4", "10.3", "§10", "期末基金管理人的从业人员", "开放式基金份额变动", "注：")

_cninfo_org_cache: dict[str, str] | None = None


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """使用已安装的 PDF 库提取全文；未安装时抛出明确提示异常。"""
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(BytesIO(pdf_bytes))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("[etf_pdf] pypdf 解析失败: %s", exc)

    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    except ImportError as exc:
        raise RuntimeError("服务器未安装 pypdf 或 pdfplumber，无法解析 ETF 定期报告 PDF") from exc
    except Exception as exc:
        logger.debug("[etf_pdf] pdfplumber 解析失败: %s", exc)
        return ""


def _clean_holder_name(raw: str) -> str:
    # 清理 pypdf 在中文单元格内折行或列宽对齐产生的多余空白
    s = " ".join((raw or "").split())
    s = re.sub(r"(?<=[\u4e00-\u9fff\uff00-\uffef（(－—\-、])\s+(?=[\u4e00-\u9fff\uff00-\uffef）)－—\-、])", "", s)
    return s.strip(" |│－-")


def _find_holder_table_segment(text: str) -> str:
    """跳过目录页的章节标题，定位真正包含「序号 / 持有人名称 / 持有份额」的正文表格段。"""
    for marker in _HEADING_MARKERS:
        start = 0
        while True:
            idx = text.find(marker, start)
            if idx < 0:
                break
            window = text[idx : idx + 250]
            # 目录页会有大量点线 '.....'，而正文表格标题紧随 序号/持有人/持有份额
            if "....." not in window and ("持有人" in window or "持有份额" in window or "序号" in window):
                return text[idx : idx + 5000]
            start = idx + len(marker)
    return text[:5000]


def parse_top10_holders_from_text(text: str) -> list[dict[str, Any]]:
    """从基金年报/中报正文解析前十名持有人（支持跨行中文名称与万份/份单位自动换算）。"""
    if not text:
        return []

    segment = _find_holder_table_segment(text)
    in_wan_unit = "万份" in segment[:400]

    rows: list[dict[str, Any]] = []
    seen_ranks: set[int] = set()
    cur_rank: int | None = None
    name_parts: list[str] = []

    def _flush(rank: int, raw_name: str, shares_str: str, ratio_str: str) -> None:
        if rank in seen_ranks:
            return
        holder_name = _clean_holder_name(raw_name)
        if len(holder_name) < 2 or holder_name in ("合计", "总计", "序号"):
            return
        try:
            shares_val = float(shares_str.replace(",", ""))
            ratio_val = float(ratio_str)
        except ValueError:
            return
        if shares_val <= 0 or ratio_val <= 0 or ratio_val > 100:
            return
        hold_share_wan = shares_val if in_wan_unit else round(shares_val / 10000.0, 4)
        seen_ranks.add(rank)
        rows.append(
            {
                "rank": rank,
                "holder_name": holder_name[:128],
                "is_national": is_national_team_holder(holder_name),
                "hold_share": round(hold_share_wan, 4),
                "hold_ratio": round(ratio_val, 4),
            }
        )

    started_table = False
    for raw_line in segment.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        if not started_table:
            if "序号" in line and ("持有人" in line or "持有份额" in line):
                started_table = True
            elif any(m in line for m in _HEADING_MARKERS):
                continue
            elif _RANK_START_RE.match(line):
                started_table = True
            else:
                continue

        # 跳过分页页眉与注记行
        if line.startswith("第 ") and "页 共" in line:
            continue
        if "年年度报告" in line or "年中期报告" in line:
            continue
        if any(line.startswith(m) for m in _STOP_MARKERS):
            if rows:
                break
            continue

        # 如果已经抓到第 10 名，后续出现 11（常为联接基金补充行）直接停止，只取前 10 名
        if len(rows) >= 10 or (re.match(r"^\s*11\b", line) and rows):
            break

        m_rank = _RANK_START_RE.match(line)
        if m_rank and (cur_rank is None or int(m_rank.group("rank")) > cur_rank):
            cur_rank = int(m_rank.group("rank"))
            rest = (m_rank.group("rest") or "").strip()
            name_parts = []
            if rest:
                m_end = _TRAIL_NUM_RE.match(rest)
                if m_end and m_end.group("name").strip():
                    _flush(cur_rank, m_end.group("name"), m_end.group("shares"), m_end.group("ratio"))
                    cur_rank = None
                else:
                    name_parts.append(rest)
            continue

        if cur_rank is not None:
            m_end = _TRAIL_NUM_RE.match(line)
            if m_end:
                tail_name = m_end.group("name").strip()
                if tail_name:
                    name_parts.append(tail_name)
                _flush(cur_rank, "".join(name_parts), m_end.group("shares"), m_end.group("ratio"))
                cur_rank = None
                name_parts = []
            else:
                name_parts.append(line)

    return sorted(rows, key=lambda x: x["rank"])


_CN_DIGIT_TRANS = str.maketrans("〇零Oo一二三四五六七八九", "0000123456789")


def _infer_period_from_title(title: str, ann_date: date) -> date:
    normalized = (title or "").translate(_CN_DIGIT_TRANS)
    m_year = re.search(r"(20\d{2})\s*年", normalized)
    if m_year:
        year = int(m_year.group(1))
    elif ("年度报告" in normalized or "年报" in normalized) and ann_date.month <= 5:
        year = ann_date.year - 1
    else:
        year = ann_date.year
    if "中期" in normalized or "半年" in normalized:
        return date(year, 6, 30)
    if "第一季度" in normalized or "一季" in normalized:
        return date(year, 3, 31)
    if "第三季度" in normalized or "三季" in normalized:
        return date(year, 9, 30)
    return date(year, 12, 31)


async def _fetch_eastmoney_reports(
    client: httpx.AsyncClient,
    code: str,
    max_reports: int,
) -> list[dict[str, Any]]:
    """通过东方财富/天天基金定期报告接口（沪深全市场兼容）检索年报与中报。"""
    resp = await client.get(
        _EM_JJGG_URL,
        params={"fundcode": code, "pageIndex": 1, "pageSize": 25, "type": 3},
        headers=_HEADERS_EM,
    )
    resp.raise_for_status()
    data = resp.json().get("Data") or []
    # 优先取年度报告（9.2 期末上市基金前十名持有人必披），不足时补充中期报告
    annuals = [
        item for item in data
        if "年度报告" in str(item.get("TITLE") or "") and "摘要" not in str(item.get("TITLE") or "")
    ]
    midterms = [
        item for item in data
        if "中期报告" in str(item.get("TITLE") or "") and "摘要" not in str(item.get("TITLE") or "")
    ]
    picked = (annuals + midterms)[:max_reports]

    out: list[dict[str, Any]] = []
    for item in picked:
        ann_id = str(item.get("ID") or "").strip()
        title = str(item.get("TITLE") or "").strip()
        if not ann_id:
            continue
        dt_str = str(item.get("PUBLISHDATEDesc") or item.get("PUBLISHDATE") or "")[:10]
        try:
            ann_dt = datetime.strptime(dt_str, "%Y-%m-%d").date()
        except ValueError:
            ann_dt = datetime.now().date()
        out.append(
            {
                "title": title,
                "period": _infer_period_from_title(title, ann_dt),
                "ann_date": ann_dt,
                "pdf_url": _EM_PDF_URL.format(id=ann_id),
                "source_url": _EM_ANN_PAGE_URL.format(code=code),
            }
        )
    return out


async def _get_cninfo_org_map(client: httpx.AsyncClient) -> dict[str, str]:
    global _cninfo_org_cache
    if _cninfo_org_cache is not None:
        return _cninfo_org_cache
    try:
        r = await client.get(_CNINFO_FUND_LIST_URL, headers=_HEADERS_CN)
        r.raise_for_status()
        sl = r.json().get("stockList") or []
        _cninfo_org_cache = {
            str(x.get("code")): str(x.get("orgId"))
            for x in sl
            if x.get("code") and x.get("orgId")
        }
    except Exception as exc:
        logger.debug("[cninfo] fund_stock.json 加载失败: %s", exc)
        _cninfo_org_cache = {}
    return _cninfo_org_cache


async def _fetch_cninfo_reports(
    client: httpx.AsyncClient,
    code: str,
    max_reports: int,
) -> list[dict[str, Any]]:
    org_map = await _get_cninfo_org_map(client)
    org_id = org_map.get(code)
    if not org_id:
        return []
    resp = await client.post(
        _CNINFO_QUERY_URL,
        data={
            "pageNum": 1,
            "pageSize": 30,
            "column": "fund",
            "tabName": "fulltext",
            "stock": f"{code},{org_id}",
            "sortName": "time",
            "sortType": "desc",
        },
        headers=_HEADERS_CN,
    )
    resp.raise_for_status()
    anns = resp.json().get("announcements") or []
    annuals = [
        a for a in anns
        if "年度报告" in str(a.get("announcementTitle") or "") and "摘要" not in str(a.get("announcementTitle") or "")
    ]
    midterms = [
        a for a in anns
        if "中期报告" in str(a.get("announcementTitle") or "") and "摘要" not in str(a.get("announcementTitle") or "")
    ]
    picked = (annuals + midterms)[:max_reports]

    out: list[dict[str, Any]] = []
    for item in picked:
        title = str(item.get("announcementTitle") or "").strip()
        adj_url = str(item.get("adjunctUrl") or "").lstrip("/")
        if not adj_url:
            continue
        url = f"{_CNINFO_STATIC_BASE}{adj_url}"
        ann_ms = item.get("announcementTime")
        ann_dt = datetime.fromtimestamp(int(ann_ms) / 1000).date() if ann_ms else datetime.now().date()
        out.append(
            {
                "title": title,
                "period": _infer_period_from_title(title, ann_dt),
                "ann_date": ann_dt,
                "pdf_url": url,
                "source_url": url,
            }
        )
    return out


async def fetch_cninfo_etf_holder_reports(
    ts_code: str,
    max_reports: int = 2,
    timeout: float = 20.0,
) -> list[dict[str, Any]]:
    """检索单只 ETF 的最新年度报告/中期报告并解析「期末上市基金前十名持有人」。"""
    code = ts_code.split(".")[0]
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        candidates: list[dict[str, Any]] = []
        try:
            candidates = await _fetch_eastmoney_reports(client, code, max_reports=max_reports)
        except Exception as exc:
            logger.debug("[etf_holders] 东财公告列表 %s 失败: %s", ts_code, exc)

        if not candidates:
            try:
                candidates = await _fetch_cninfo_reports(client, code, max_reports=max_reports)
            except Exception as exc:
                logger.debug("[etf_holders] 巨潮公告列表 %s 失败: %s", ts_code, exc)

        for rep in candidates:
            holders: list[dict[str, Any]] = []
            pdf_headers = _HEADERS_EM if "dfcfw.com" in rep["pdf_url"] else _HEADERS_CN
            pdf_resp = await client.get(rep["pdf_url"], headers=pdf_headers)
            if pdf_resp.status_code == 200 and pdf_resp.content:
                txt = extract_pdf_text(pdf_resp.content)
                holders = parse_top10_holders_from_text(txt)

            results.append(
                {
                    "ts_code": ts_code,
                    "title": rep["title"],
                    "period": rep["period"],
                    "ann_date": rep["ann_date"],
                    "source_url": rep["source_url"],
                    "holders": holders,
                }
            )
    return results
