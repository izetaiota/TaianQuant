"""存储后端抽象接口"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class UploadResult:
    file_path: str      # 存储 key / 相对路径（用于删除和数据库存储）
    access_url: str     # 可公开访问的完整 URL
    storage_type: str   # 'local' | 'aliyun_oss' | 'qiniu'


class StorageBackend(ABC):

    @abstractmethod
    async def upload(self, data: bytes, filename: str, content_type: str) -> UploadResult:
        """上传文件，返回访问信息"""

    @abstractmethod
    async def delete(self, file_path: str) -> bool:
        """按 file_path 删除文件，成功返回 True"""

    @abstractmethod
    def get_url(self, file_path: str) -> str:
        """根据 file_path 拼接完整访问 URL"""
