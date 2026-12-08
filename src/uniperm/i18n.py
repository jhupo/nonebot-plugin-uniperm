"""i18n：tarina.lang + 缺参容错的 `t()`。"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tarina import lang

_LOCALES_DIR = Path(__file__).resolve().parent / "locales"
lang.load(_LOCALES_DIR)


class _Tolerant(Mapping[str, Any]):
    """缺参时原样保留 `{key}`，避免 `KeyError` 打断回复。"""

    def __init__(self, values: Mapping[str, Any]) -> None:
        self._values = values

    def __getitem__(self, key: str) -> Any:
        return self._values.get(key, "{" + key + "}")

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


def t(key: str, *, locale: str | None = None, **kwargs: Any) -> str:
    """取 `uniperm` 作用域下的本地化文案并填参。"""
    template = lang.require("uniperm", key, locale=locale)
    if not kwargs:
        return template
    return template.format_map(_Tolerant(kwargs))
