"""Identify DingTalk by its adapter name in uninfo."""

from enum import StrEnum
from typing import cast

from nonebot_plugin_uninfo.constraint import SupportAdapter


class _DingTalkAdapter(StrEnum):
    dingtalk = "dingtalk"
    dingtalk_dws = "dingtalk_dws"


DINGTALK_ADAPTER = cast(SupportAdapter, _DingTalkAdapter.dingtalk)
DINGTALK_DWS_ADAPTER = cast(SupportAdapter, _DingTalkAdapter.dingtalk_dws)
