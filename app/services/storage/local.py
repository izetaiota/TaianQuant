"""本地文件系统存储"""
import os
import uuid
from pathlib import Path

from .base import StorageBackend, UploadResult

_BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "static", "uploads")
_BASE_URL = "/static/uploads"


class LocalStorage(StorageBackend):

    def __init__(self):
        os.makedirs(_BASE_DIR, exist_ok=True)

    async def upload(self, data: bytes, filename: str, content_type: str) -> UploadResult:
        ext = Path(filename).suffix.lower()
        stored_name = f"{uuid.uuid4().hex}{ext}"
        dest = os.path.join(_BASE_DIR, stored_name)
        with open(dest, "wb") as f:
            f.write(data)
        file_path = f"uploads/{stored_name}"
        return UploadResult(
            file_path=file_path,
            access_url=f"{_BASE_URL}/{stored_name}",
            storage_type="本地存储",
        )

    async def delete(self, file_path: str) -> bool:
        disk = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "static",
            file_path,
        )
        try:
            if os.path.exists(disk):
                os.remove(disk)
            return True
        except Exception:
            return False

    def get_url(self, file_path: str) -> str:
        filename = file_path.removeprefix("uploads/")
        return f"{_BASE_URL}/{filename}"
