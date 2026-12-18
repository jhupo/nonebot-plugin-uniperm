"""NoneBot plugin configuration."""

from typing import Literal

from nonebot import get_plugin_config
from pydantic import BaseModel, Field

from .utils import Effect


class Config(BaseModel):
    """Settings loaded from UNIPERM_* environment variables."""

    uniperm_default_effect: Effect = Effect.DENY
    uniperm_cache_ttl_seconds: int = Field(default=300, ge=0)
    uniperm_cache_max_entries: int = Field(default=4096, ge=0)
    uniperm_superuser_bypass: bool = True
    uniperm_builtin_plugins: set[Literal["commands"]] = Field(default_factory=set)


plugin_config = get_plugin_config(Config)
