"""Register each installed DingTalk adapter independently with uninfo."""

from importlib.util import find_spec

from nonebot_plugin_uninfo.adapters import loaders
from nonebot_plugin_uninfo.constraint import SupportAdapter
from nonebot_plugin_uninfo.fetch import InfoFetcher
from nonebot_plugin_uninfo.loader import BaseLoader

from ...consts import log
from ...i18n import Lang
from .constraint import DINGTALK_ADAPTER, DINGTALK_DWS_ADAPTER


class Loader(BaseLoader):
    def __init__(self, adapter: SupportAdapter) -> None:
        self.adapter = adapter

    def get_adapter(self) -> SupportAdapter:
        return self.adapter

    def get_fetcher(self) -> InfoFetcher:
        if self.adapter == DINGTALK_DWS_ADAPTER:
            from .dws import fetcher
        else:
            from .main import fetcher
        return fetcher


for adapter in (DINGTALK_ADAPTER, DINGTALK_DWS_ADAPTER):
    if find_spec(f"nonebot.adapters.{adapter.value}") is not None:
        loaders[adapter.value] = Loader(adapter)
        log("DEBUG", Lang.uniperm.log.registered(adapter=adapter.value))
