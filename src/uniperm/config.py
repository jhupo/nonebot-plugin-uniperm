"""uniperm 的 nonebot 配置项。"""

from nonebot import get_plugin_config
from pydantic import BaseModel

from .utils import Effect


class Config(BaseModel):
    """`UNIPERM_*` 环境变量对应的配置。"""

    uniperm_default_effect: Effect = Effect.DENY
    uniperm_cache_ttl_seconds: int = 300
    uniperm_cache_max_entries: int = 4096
    uniperm_superuser_bypass: bool = True


plugin_config = get_plugin_config(Config)
