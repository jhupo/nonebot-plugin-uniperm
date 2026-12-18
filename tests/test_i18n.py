"""Translation catalog and runtime locale checks."""

import json
from datetime import UTC, datetime
from pathlib import Path
from string import Formatter

import pytest
from tarina.lang import convert_dictionary, lang
from tarina.lang.model import LangItem

from uniperm import i18n
from uniperm.errors import ErrorCode
from uniperm.i18n import Lang
from uniperm.nodes import list_nodes


def test_catalogs_match_model_and_placeholders():
    root = Path(i18n.__file__).parent
    formatter = Formatter()

    def fields(locale):
        catalog = json.loads((root / f"{locale}.json").read_text(encoding="utf-8"))
        return {
            key: {name for _, name, _, _ in formatter.parse(text) if name is not None}
            for key, text in convert_dictionary(catalog["uniperm"]).items()
        }

    def model_keys(group):
        for value in vars(group).values():
            if isinstance(value, LangItem):
                yield value.type
            elif isinstance(value, type):
                yield from model_keys(value)

    chinese = fields("zh-CN")
    assert chinese == fields("en-US")
    assert chinese.keys() == set(model_keys(Lang.uniperm))
    assert {f"error.{code.value}" for code in ErrorCode} <= chinese.keys()


def test_missing_translation_parameter_is_not_silently_ignored():
    with pytest.raises(KeyError, match="node"):
        Lang.uniperm.error.denied()


@pytest.mark.parametrize(
    ("locale", "tip", "description", "expiry"),
    [
        ("zh-CN", "提示：", "管理角色与授权", "（至 2026-01-01 12:00 UTC）"),
        ("en-US", "Tip:", "Manage roles and grants", " (until 2026-01-01 12:00 UTC)"),
    ],
)
def test_switch_locale_after_registration(locale, tip, description, expiry):
    pytest.importorskip("arclet.alconna")
    from nonebot import require

    commands = require("uniperm.builtins.plugins.commands")
    previous = lang.current
    try:
        lang.select(locale)
        assert tip in commands.perm_alc.get_help()
        assert Lang.uniperm.cmd.grant.help() in commands.perm_alc.get_help()
        assert str(list_nodes("uniperm.manage")[0].description) == description
        assert commands.fmt_expiry(datetime(2026, 1, 1, 12, tzinfo=UTC)) == expiry
    finally:
        lang.select(previous)
