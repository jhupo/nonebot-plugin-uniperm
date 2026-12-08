"""可选集成：只在对应适配器已安装时才加载。"""

import importlib
import importlib.util

if importlib.util.find_spec("nonebot.adapters.dingtalk") is not None:
    importlib.import_module(".dingtalk", __package__)
