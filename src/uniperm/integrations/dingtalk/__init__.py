"""钉钉集成：只给 uninfo 补一个 InfoFetcher，不碰 uniseg。"""

from nonebot_plugin_uninfo.adapters import loaders

from .fetcher import Loader

# key 必须等于 `bot.adapter.get_name()`（钉钉适配器返回 "dingtalk"），
# uninfo 的 `alter_get_fetcher()` 才能按名字找到它。
loaders["dingtalk"] = Loader()
