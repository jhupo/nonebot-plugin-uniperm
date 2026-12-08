"""uninfo 尚未收录钉钉，用一个 value 相同的替身适配器枚举顶上。"""

from enum import StrEnum
from typing import cast

from nonebot_plugin_uninfo.constraint import SupportAdapter


class _DingTalkAdapter(StrEnum):
    dingtalk = "dingtalk"


DINGTALK_ADAPTER = cast(SupportAdapter, _DingTalkAdapter.dingtalk)
