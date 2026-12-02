from nonebot import get_plugin_config
from pydantic import BaseModel, Field


class Config(BaseModel):
    """Configuration for nonebot-plugin-uniperm."""

    uniperm_superuser_bypass: bool = True
    uniperm_default_effect: str = Field(default="deny", pattern="^(allow|deny)$")
    uniperm_deny_reply: bool = True
    uniperm_cache_ttl_seconds: int = Field(default=300, ge=0)


plugin_config = get_plugin_config(Config)
