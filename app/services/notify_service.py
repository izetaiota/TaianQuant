"""飞书 / 钉钉机器人通知

配置存在 system_config（键 NOTIFY_CONFIG）：两个渠道的机器人地址与加签密钥（加密保存），以及各类事件是否推送。
每条通知都写一条 notify_log；带 event_key 的事件只发一次，任务重跑不会重复打扰。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_field, encrypt_field
from app.models.config import SystemConfig
from app.models.monitor import NotifyLog

logger = logging.getLogger(__name__)

CONFIG_KEY = "NOTIFY_CONFIG"
CHANNELS = ("feishu", "dingtalk")
CHANNEL_LABELS = {"feishu": "飞书", "dingtalk": "钉钉"}
EVENTS = {
    "brief_pre": "盘前简报",
    "brief_post": "盘后简报",
    "emotion_phase": "情绪阶段切换",
    "monitor_digest": "收盘评估摘要",
    "inspection": "持仓巡检",
}
TEST_EVENT = "test"          # 「发送测试消息」用的事件类型，不走事件开关
SECRET_MASK = "******"       # 前端回传掩码表示「不修改密钥」
TIMEOUT = 10
MAX_CHARS = 4000             # 单条消息的字符上限，超出按行拆成多条


# ──────────────────────────────────────────────
# 纯函数：校验、加签、消息拼装
# ──────────────────────────────────────────────

def validate_webhook(channel: str, url: str) -> str | None:
    """检查机器人地址的格式。地址里带着凭证，只接受官方域名，避免把消息发到别处。"""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme != "https":
        return "机器人地址必须以 https:// 开头"
    if channel == "feishu":
        if parsed.hostname not in ("open.feishu.cn", "open.larksuite.com") or not parsed.path.startswith("/open-apis/bot/v2/hook/"):
            return "飞书机器人地址应形如 https://open.feishu.cn/open-apis/bot/v2/hook/…"
        return None
    if channel == "dingtalk":
        if parsed.hostname != "oapi.dingtalk.com" or parsed.path != "/robot/send" or "access_token" not in urllib.parse.parse_qs(parsed.query):
            return "钉钉机器人地址应形如 https://oapi.dingtalk.com/robot/send?access_token=…"
        return None
    return f"未知渠道：{channel}"


def sign_feishu(secret: str, timestamp: int) -> str:
    """飞书自定义机器人的加签：以「时间戳\\n密钥」为 key 对空串做 HmacSHA256，再 Base64。"""
    return base64.b64encode(hmac.new(f"{timestamp}\n{secret}".encode(), b"", hashlib.sha256).digest()).decode()


def sign_dingtalk(secret: str, timestamp: int) -> str:
    """钉钉机器人的加签：以密钥为 key 对「时间戳\\n密钥」做 HmacSHA256，Base64 后 URL 编码。"""
    digest = hmac.new(secret.encode(), f"{timestamp}\n{secret}".encode(), hashlib.sha256).digest()
    return urllib.parse.quote_plus(base64.b64encode(digest).decode())


def build_request(channel: str, webhook: str, title: str, text: str, secret: str = "", timestamp: int | None = None) -> tuple[str, dict]:
    """拼出一次发送的地址与请求体。"""
    ts = int(time.time()) if timestamp is None else timestamp
    content = f"{title}\n{text}" if text else title
    if channel == "feishu":
        body: dict[str, Any] = {"msg_type": "text", "content": {"text": content}}
        if secret:
            body.update({"timestamp": str(ts), "sign": sign_feishu(secret, ts)})
        return webhook, body
    body = {"msgtype": "text", "text": {"content": content}, "title": title[:20]}
    url = webhook if not secret else f"{webhook}&timestamp={ts}&sign={sign_dingtalk(secret, ts)}"
    return url, body


def split_message(title: str, text: str, limit: int = MAX_CHARS) -> list[str]:
    """正文过长时按行拆成几条，每条都带上标题。单行超长时硬切。"""
    budget = max(200, limit - len(title) - 1)
    chunks: list[str] = []
    current: list[str] = []
    used = 0
    for line in (text or "").split("\n"):
        pieces = [line[i:i + budget] for i in range(0, len(line), budget)] or [""]
        for piece in pieces:
            need = len(piece) + 1
            if current and used + need > budget:
                chunks.append("\n".join(current))
                current, used = [], 0
            current.append(piece)
            used += need
    if current:
        chunks.append("\n".join(current))
    return chunks or [""]


def classify_response(channel: str, data: dict) -> str | None:
    """从渠道的返回里读结果码；成功返回 None，失败返回说明。"""
    code = data.get("code", data.get("errcode", data.get("StatusCode")))
    if code in (0, "0"):
        return None
    message = data.get("msg") or data.get("errmsg") or data.get("StatusMessage") or json.dumps(data, ensure_ascii=False)[:200]
    return f"{CHANNEL_LABELS.get(channel, channel)}返回 {code}：{message}"


# ──────────────────────────────────────────────
# 配置
# ──────────────────────────────────────────────

def default_config() -> dict:
    return {
        "feishu": {"webhook": "", "secret": ""},
        "dingtalk": {"webhook": "", "secret": ""},
        "events": {key: True for key in EVENTS},
        "quiet_hours": {"enabled": True, "start": "23:00", "end": "08:30"},
    }


def _parse_hhmm(val: Any, fallback: int) -> int:
    try:
        h, m = str(val).strip().split(":", 1)
        return int(h) * 60 + int(m)
    except Exception:
        return fallback


def in_quiet_hours(
    now_dt: datetime | None = None,
    *,
    start: str = "23:00",
    end: str = "08:30",
) -> bool:
    """判断北京时间是否处于静默免打扰时段（默认 23:00~08:30，支持跨零点）。"""
    bj_now = now_dt or datetime.now(timezone(timedelta(hours=8)))
    cur_m = bj_now.hour * 60 + bj_now.minute
    s_m = _parse_hhmm(start, 23 * 60)
    e_m = _parse_hhmm(end, 8 * 60 + 30)
    if s_m == e_m:
        return False
    if s_m < e_m:
        return s_m <= cur_m < e_m
    return cur_m >= s_m or cur_m < e_m


def public_config(cfg: dict) -> dict:
    """给接口用的配置：密钥不回传，只告诉前端有没有设置。"""
    qh = cfg.get("quiet_hours") or {"enabled": True, "start": "23:00", "end": "08:30"}
    out: dict[str, Any] = {
        "events": {key: bool((cfg.get("events") or {}).get(key, True)) for key in EVENTS},
        "event_labels": EVENTS,
        "quiet_hours": {
            "enabled": bool(qh.get("enabled", True)),
            "start": str(qh.get("start") or "23:00"),
            "end": str(qh.get("end") or "08:30"),
        },
    }
    for channel in CHANNELS:
        item = cfg.get(channel) or {}
        out[channel] = {"webhook": item.get("webhook") or "", "secret_set": bool(item.get("secret"))}
    return out


def normalize_config(current: dict, incoming: dict) -> tuple[dict | None, str | None]:
    """合并提交的配置并校验；返回（新配置, 错误信息)。

    密钥：没带这个字段或带回掩码表示保持原值，传空字符串表示清除。
    """
    merged = default_config()
    for channel in CHANNELS:
        old = (current.get(channel) or {})
        item = incoming.get(channel) or {}
        webhook = str(item.get("webhook") or "").strip()
        error = validate_webhook(channel, webhook) if webhook else None
        if error:
            return None, f"{CHANNEL_LABELS[channel]}：{error}"
        if "secret" not in item or item["secret"] == SECRET_MASK:      # 没带密钥或带回掩码 = 不修改
            secret = old.get("secret") or ""
        else:
            secret = str(item["secret"])
        merged[channel] = {"webhook": webhook, "secret": secret}
    events = incoming.get("events")
    merged["events"] = {key: bool((events or {}).get(key, True)) for key in EVENTS}
    old_qh = current.get("quiet_hours") or merged["quiet_hours"]
    in_qh = incoming.get("quiet_hours") or {}
    merged["quiet_hours"] = {
        "enabled": bool(in_qh.get("enabled", old_qh.get("enabled", True))),
        "start": str(in_qh.get("start") or old_qh.get("start") or "23:00")[:5],
        "end": str(in_qh.get("end") or old_qh.get("end") or "08:30")[:5],
    }
    return merged, None


async def load_config(db: AsyncSession) -> dict:
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == CONFIG_KEY))).scalar_one_or_none()
    cfg = default_config()
    if row and row.value:
        try:
            stored = json.loads(row.value)
        except ValueError:
            stored = {}
        for channel in CHANNELS:
            item = stored.get(channel) or {}
            cfg[channel] = {"webhook": item.get("webhook") or "", "secret": decrypt_field(item.get("secret") or "")}
        cfg["events"] = {key: bool((stored.get("events") or {}).get(key, True)) for key in EVENTS}
        if isinstance(stored.get("quiet_hours"), dict):
            cfg["quiet_hours"].update(stored["quiet_hours"])
    return cfg


async def save_config(db: AsyncSession, cfg: dict) -> None:
    stored = {channel: {"webhook": (cfg.get(channel) or {}).get("webhook") or "",
                        "secret": encrypt_field((cfg.get(channel) or {}).get("secret") or "")} for channel in CHANNELS}
    stored["events"] = {key: bool((cfg.get("events") or {}).get(key, True)) for key in EVENTS}
    if isinstance(cfg.get("quiet_hours"), dict):
        stored["quiet_hours"] = cfg["quiet_hours"]
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == CONFIG_KEY))).scalar_one_or_none()
    payload = json.dumps(stored, ensure_ascii=False)
    if row:
        row.value = payload
    else:
        db.add(SystemConfig(key=CONFIG_KEY, value=payload, group="notify", remark="飞书 / 钉钉机器人通知配置"))
    await db.commit()


# ──────────────────────────────────────────────
# 发送
# ──────────────────────────────────────────────

async def send(channel: str, webhook: str, secret: str, title: str, text: str) -> int:
    """发送一条通知，返回拆成了几条。失败直接抛异常，由调用方记录。"""
    chunks = split_message(title, text)
    async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
        for chunk in chunks:
            url, body = build_request(channel, webhook, title, chunk, secret)
            resp = await client.post(url, json=body)
            resp.raise_for_status()
            try:
                data = resp.json()
            except ValueError:
                raise RuntimeError(f"{CHANNEL_LABELS[channel]}返回了无法解析的内容：{resp.text[:200]}") from None
            error = classify_response(channel, data if isinstance(data, dict) else {})
            if error:
                raise RuntimeError(error)
    return len(chunks)


def _message_of(err: BaseException) -> str:
    """异常自己的说明；httpx 没带消息时 str() 可能是空串，也可能是字符串 "None"。"""
    text = str(err).strip()
    return "" if text in ("", "None") else text


def describe_error(exc: BaseException) -> str:
    """把发送失败的原因写成能看懂的一句话。

    httpx 的连接类异常往往没有自己的消息（原因挂在 __cause__ 上），直接用 str() 记下来，
    通知记录里的失败原因就是一片空白。
    """
    if isinstance(exc, httpx.TimeoutException):
        return f"连接超时（{TIMEOUT:g} 秒内没有响应）"
    reason = _message_of(exc)
    if not reason and exc.__cause__ is not None:
        reason = _message_of(exc.__cause__)
    if not reason:
        reason = type(exc).__name__
    if isinstance(exc, httpx.ConnectError):
        return f"连不上机器人地址：{reason}"
    if isinstance(exc, httpx.HTTPError):
        return f"请求失败：{reason}"
    return reason


async def dispatch(db: AsyncSession, event_type: str, title: str, text: str, *, event_key: str | None = None,
                   force: bool = False, urgency: str = "normal") -> list[dict]:
    """按配置把一条通知发到各个渠道，并逐渠道写记录。

    force=True 用于「发送测试消息」：不看事件开关，也不做幂等判断。
    urgency='urgent' 用于重要风险/严重规则命中：可穿透静默时段（23:00~08:30）立即发送。
    """
    results: list[dict] = []

    async def record(channel: str, status: str, error: str | None = None) -> dict:
        db.add(NotifyLog(event_type=event_type, event_key=event_key, channel=channel, title=title, status=status,
                         error=(error or "")[:2000] or None))
        item = {"channel": channel, "channel_label": CHANNEL_LABELS.get(channel, channel), "status": status, "error": error}
        results.append(item)
        return item

    if event_type != TEST_EVENT and event_type not in EVENTS:
        raise ValueError(f"未知的通知事件：{event_type}")
    cfg = await load_config(db)
    if not force:
        if not (cfg.get("events") or {}).get(event_type, True):
            return [await record("", "skipped", "该事件的通知开关已关闭")]
        qh = dict(cfg.get("quiet_hours") or {})
        urgent_bypass = True
        try:
            from app.services.system_rules import RISK_CONFIG_KEY

            risk_row = (await db.execute(select(SystemConfig).where(SystemConfig.key == RISK_CONFIG_KEY))).scalar_one_or_none()
            if risk_row and risk_row.value:
                raw_risk = json.loads(risk_row.value)
                if isinstance(raw_risk, dict):
                    if "quiet_hours_enabled" in raw_risk:
                        qh["enabled"] = bool(raw_risk["quiet_hours_enabled"])
                    if raw_risk.get("quiet_start"):
                        qh["start"] = str(raw_risk["quiet_start"])
                    if raw_risk.get("quiet_end"):
                        qh["end"] = str(raw_risk["quiet_end"])
                    if "urgent_bypass_quiet" in raw_risk:
                        urgent_bypass = bool(raw_risk["urgent_bypass_quiet"])
        except Exception:
            pass
        bypass = (urgency == "urgent") and urgent_bypass
        if not bypass and qh.get("enabled") and in_quiet_hours(
            start=qh.get("start") or "23:00", end=qh.get("end") or "08:30"
        ):
            item = await record("", "skipped", "处于静默时段，非紧急通知已抑制")
            await db.commit()
            return [item]
        if event_key:
            sent = (await db.execute(select(NotifyLog.id).where(
                NotifyLog.event_key == event_key, NotifyLog.status == "sent",
            ).limit(1))).scalar_one_or_none()
            if sent:
                return [await record("", "skipped", "同一事件已经发送过")]

    for channel in CHANNELS:
        item = cfg.get(channel) or {}
        if not item.get("webhook"):
            continue
        try:
            await send(channel, item["webhook"], item.get("secret") or "", title, text)
            await record(channel, "sent")
        except Exception as exc:   # 单个渠道失败不影响其它渠道
            logger.warning("[notify] %s 发送失败：%s", channel, describe_error(exc))
            await record(channel, "failed", describe_error(exc))
    if not any(r["channel"] for r in results):
        await record("", "skipped", "还没有配置通知渠道")
    await db.commit()
    return results
