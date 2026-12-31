"""内置数据源适配器集合。

新增数据源只需在此处 import 并加入 build_all() 返回列表。
适配器只做「包装 + 元数据 + 健康检查」，不改动既有 service 的内部逻辑。
"""
from __future__ import annotations

from app.services.datasource.adapters.cctv import CctvNewsSource
from app.services.datasource.adapters.celery_queue import CeleryQueueSource
from app.services.datasource.adapters.douyin import DouyinSource
from app.services.datasource.adapters.hsgt_flow import HsgtFlowSource
from app.services.datasource.adapters.institution import InstitutionSource
from app.services.datasource.adapters.llm import LlmSource
from app.services.datasource.adapters.realtime_quote import RealtimeQuoteSource
from app.services.datasource.adapters.tushare import TushareSource
from app.services.datasource.adapters.twitterapi import TwitterApiSource
from app.services.datasource.base import DataSource

__all__ = [
    "TushareSource",
    "TwitterApiSource",
    "CctvNewsSource",
    "InstitutionSource",
    "LlmSource",
    "DouyinSource",
    "CeleryQueueSource",
    "RealtimeQuoteSource",
    "HsgtFlowSource",
    "build_all",
]


def build_all() -> list[DataSource]:
    """构建全部内置适配器实例（注册表启动时调用）"""
    return [
        TushareSource(),
        RealtimeQuoteSource(),
        InstitutionSource(),
        HsgtFlowSource(),
        CctvNewsSource(),
        TwitterApiSource(),
        DouyinSource(),
        LlmSource(),
        CeleryQueueSource(),
    ]
