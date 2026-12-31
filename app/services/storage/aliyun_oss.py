"""阿里云 OSS 存储后端

依赖: pip install oss2
配置项（.env）:
    ALIYUN_OSS_ACCESS_KEY_ID
    ALIYUN_OSS_ACCESS_KEY_SECRET
    ALIYUN_OSS_BUCKET_NAME
    ALIYUN_OSS_ENDPOINT        e.g. oss-cn-hangzhou.aliyuncs.com
    ALIYUN_OSS_CDN_URL         可选，绑定的 CDN 域名（含 scheme）
    ALIYUN_OSS_PREFIX          可选，对象 key 前缀，默认 "uploads"
"""
import asyncio
import uuid
from pathlib import Path

from .base import StorageBackend, UploadResult


class AliyunOSSStorage(StorageBackend):

    def __init__(
        self,
        *,
        access_key_id: str | None = None,
        access_key_secret: str | None = None,
        bucket_name: str | None = None,
        endpoint: str | None = None,
        cdn_url: str | None = None,
        prefix: str | None = None,
    ):
        try:
            import oss2
        except ImportError:
            raise RuntimeError("请先安装 oss2：pip install oss2")

        from app.core.config import settings

        ak = access_key_id if access_key_id is not None else settings.ALIYUN_OSS_ACCESS_KEY_ID
        sk = access_key_secret if access_key_secret is not None else settings.ALIYUN_OSS_ACCESS_KEY_SECRET
        bkt = bucket_name if bucket_name is not None else settings.ALIYUN_OSS_BUCKET_NAME
        ep = (endpoint if endpoint is not None else settings.ALIYUN_OSS_ENDPOINT) or "oss-cn-hangzhou.aliyuncs.com"
        ep_host = ep.replace("https://", "").replace("http://", "").strip("/")
        cdn = cdn_url if cdn_url is not None else (settings.ALIYUN_OSS_CDN_URL or "")
        pref = prefix if prefix is not None else (getattr(settings, "ALIYUN_OSS_PREFIX", None) or "uploads")

        auth = oss2.Auth(ak, sk)
        self._bucket = oss2.Bucket(
            auth,
            f"https://{ep_host}",
            bkt,
        )
        self._cdn_url: str = cdn.rstrip("/")
        self._bucket_url = f"https://{bkt}.{ep_host}"
        self._prefix: str = (pref or "uploads").strip("/")

    def _public_url(self, key: str) -> str:
        base = self._cdn_url or self._bucket_url
        return f"{base}/{key}"

    async def upload(self, data: bytes, filename: str, content_type: str) -> UploadResult:
        ext = Path(filename).suffix.lower()
        key = f"{self._prefix}/{uuid.uuid4().hex}{ext}"
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            lambda: self._bucket.put_object(
                key, data, headers={"Content-Type": content_type}
            ),
        )
        return UploadResult(
            file_path=key,
            access_url=self._public_url(key),
            storage_type="阿里云OSS",
        )

    async def delete(self, file_path: str) -> bool:
        loop = asyncio.get_event_loop()
        try:
            await loop.run_in_executor(None, lambda: self._bucket.delete_object(file_path))
            return True
        except Exception:
            return False

    def get_url(self, file_path: str) -> str:
        return self._public_url(file_path)
