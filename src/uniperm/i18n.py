from pathlib import Path
from typing import Any

from tarina import lang

_LOCALES_DIR = Path(__file__).resolve().parent / "locales"
lang.load(_LOCALES_DIR)


def t(key: str, *, locale: str | None = None, **kwargs: Any) -> str:
    """Resolve a localized message under the 'uniperm' tarina.lang scope."""
    template = lang.require("uniperm", key, locale=locale)
    return template.format(**kwargs) if kwargs else template
