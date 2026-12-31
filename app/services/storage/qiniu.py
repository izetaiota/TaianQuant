"""七牛云存储后端

依赖: pip install qiniu
配置项（.env）:
    QINIU_ACCESS_KEY
    QINIU_SECRET_KEY
    QINIU_BUCKET_NAME
    QINIU_DOMAIN       绑定的访问域名（含 scheme），e.g. https://cdn.example.com
    QINIU_PREFIX       可选，对象 key 前缀，默认 "uploads"
"""
import asyncio
import uuid
from pathlib import Path

from .base import StorageBackend, UploadResult


class QiniuStorage(StorageBackend):

    def __init__(
        self,
        *,
        access_key: str | None = None,
        secret_key: str | None = None,
        bucket_name: str | None = None,
        domain: str | None = None,
        prefix: str | None = None,
    ):
        try:
            from qiniu import Auth, BucketManager
        except ImportError:
            raise RuntimeError("请先安装 qiniu：pip install qiniu")

        from app.core.config import settings

        ak = access_key if access_key is not None else settings.QINIU_ACCESS_KEY
        sk = secret_key if secret_key is not None else settings.QINIU_SECRET_KEY
        bkt = bucket_name if bucket_name is not None else settings.QINIU_BUCKET_NAME
        dom = domain if domain is not None else settings.QINIU_DOMAIN
        pref = prefix if prefix is not None else (getattr(settings, "QINIU_PREFIX", None) or "uploads")

        self._auth = Auth(ak, sk)
        self._bucket_name: str = bkt
        self._domain: str = (dom or "").rstrip("/")
        self._prefix: str = (pref or "uploads").strip("/")

    async def upload(self, data: bytes, filename: str, content_type: str) -> UploadResult:
        try:
            from qiniu import put_data
        except ImportError:
            raise RuntimeError("请先安装 qiniu：pip install qiniu")

        ext = Path(filename).suffix.lower()
        key = f"{self._prefix}/{uuid.uuid4().hex}{ext}"
        token = self._auth.upload_token(self._bucket_name, key, 3600)

        loop = asyncio.get_event_loop()

        def _do_upload():
            ret, info = put_data(token, key, data, mime_type=content_type)
            if info.status_code != 200:
                raise RuntimeError(f"七牛上传失败: {info.error}")
            return ret

        await loop.run_in_executor(None, _do_upload)

        return UploadResult(
            file_path=key,
            access_url=f"{self._domain}/{key}",
            storage_type="七牛云",
        )

    async def delete(self, file_path: str) -> bool:
        try:
            from qiniu import BucketManager
        except ImportError:
            return False

        mgr = BucketManager(self._auth)
        loop = asyncio.get_event_loop()
        try:
            ret, info = await loop.run_in_executor(
                None, lambda: mgr.delete(self._bucket_name, file_path)
            )
            return info.status_code == 200
        except Exception:
            return False

    def get_url(self, file_path: str) -> str:
        return f"{self._domain}/{file_path}"
