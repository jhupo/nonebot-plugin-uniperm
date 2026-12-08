"""Loader：顶层不 import 钉钉适配器，真正的 fetcher 延迟到 `get_fetcher()`。"""

from nonebot_plugin_uninfo.constraint import SupportAdapter
from nonebot_plugin_uninfo.fetch import InfoFetcher
from nonebot_plugin_uninfo.loader import BaseLoader

from .constraint import DINGTALK_ADAPTER


class Loader(BaseLoader):
    """把钉钉注册进 uninfo 的 `loaders`。"""

    def get_adapter(self) -> SupportAdapter:
        return DINGTALK_ADAPTER

    def get_fetcher(self) -> InfoFetcher:
        from .main import fetcher

        return fetcher
