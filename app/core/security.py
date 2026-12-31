"""JWT + bcrypt + AES 安全工具 + SSRF 校验"""
import base64
import hashlib
import ipaddress
import logging
import socket
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
import bcrypt
import jwt
from jwt import PyJWTError as JWTError

from app.core.config import settings

logger = logging.getLogger(__name__)

ALGORITHM = "HS256"


# ------------------------------------------------------------------ #
# Password (native bcrypt, 100% compatible with legacy passlib hashes)
# ------------------------------------------------------------------ #

def hash_password(plain: str) -> str:
    raw = (plain or "").encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))
    except ValueError:
        return False


# ------------------------------------------------------------------ #
# JWT
# ------------------------------------------------------------------ #

def _make_token(data: dict[str, Any], expires_delta: timedelta) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    payload.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(subject: str | int, extra: dict | None = None) -> str:
    data: dict[str, Any] = {"sub": str(subject), "type": "access"}
    if extra:
        data.update(extra)
    return _make_token(data, timedelta(minutes=settings.JWT_ACCESS_EXPIRE_MINUTES))


def create_refresh_token(subject: str | int) -> str:
    data: dict[str, Any] = {"sub": str(subject), "type": "refresh"}
    return _make_token(data, timedelta(days=settings.JWT_REFRESH_EXPIRE_DAYS))


def decode_token(token: str) -> dict[str, Any]:
    """解码 JWT，失败时抛出 JWTError"""
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[ALGORITHM])


# ------------------------------------------------------------------ #
# Field encryption (AES-128-CBC via Fernet) — for API key storage
# ------------------------------------------------------------------ #

def _fernet() -> Fernet:
    """Derive a valid 32-byte Fernet key from FIELD_ENCRYPTION_KEY (fallback to JWT_SECRET_KEY)."""
    secret = settings.FIELD_ENCRYPTION_KEY or settings.JWT_SECRET_KEY
    raw = hashlib.sha256(secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt_field(plain: str) -> str:
    """Encrypt a plaintext field (e.g. API key). Returns '' for empty input."""
    if not plain:
        return ""
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_field(token: str) -> str:
    """Decrypt a Fernet-encrypted field. Returns '' on failure or empty input."""
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, Exception):
        return ""


def decrypt_field_or_plain(value: str) -> str:
    """Decrypt a Fernet-encrypted field, falling back to legacy plaintext values."""
    if not value:
        return ""
    if value.startswith("gAAAAA"):
        return decrypt_field(value)
    return value


def validate_outbound_url(url: str, *, allow_http: bool = False) -> str:
    """校验服务端出站请求 URL，阻断非 http(s) 协议及内网/回环/云元数据地址（防 SSRF）。"""
    cleaned = (url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        raise ValueError(f"非法的外部 URL（仅允许 {'/'.join(allowed_schemes)}）: {url}")

    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"禁止访问本地或内网域名: {host}")

    # 直接是 IP 字面量时先检查
    try:
        ip_obj = ipaddress.ip_address(host)
        if not ip_obj.is_global:
            raise ValueError(f"禁止访问非公网 IP 地址: {host}")
        return cleaned
    except ValueError as exc:
        if "禁止访问" in str(exc):
            raise

    # 域名解析检查（若 DNS 不可解析则交由后续请求处理，但不放行已解析出的内网 IP）
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if not ip_obj.is_global:
                raise ValueError(f"域名解析到非公网地址，已阻断: {host} -> {ip_str}")
    except socket.gaierror:
        pass
    return cleaned
