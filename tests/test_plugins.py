"""Verify real NoneBot loading in clean interpreters, independent of collection order."""

import subprocess
import sys
from importlib.util import find_spec
from textwrap import dedent

import pytest
from pydantic import ValidationError

from uniperm import Config


def _start(script: str):
    return subprocess.run(
        [sys.executable, "-B", "-c", dedent(script)],
        capture_output=True,
        timeout=45,
    )


def test_core_never_imports_commands_by_default():
    result = _start("""
        import sys, nonebot
        nonebot.init(driver="~none", uniperm_builtin_plugins=[])
        nonebot.require("nonebot_plugin_uninfo")
        from nonebot_plugin_uninfo.adapters import loaders
        original_loaders = loaders.copy()
        core = nonebot.require("uniperm")
        assert loaders == original_loaders
        assert core.__plugin__.metadata.type == "library"
        assert not core.__plugin__.matcher
        assert not core.nodes.list_nodes("uniperm.manage")
        assert "uniperm.builtins.plugins.commands" not in sys.modules
        assert "nonebot_plugin_alconna" not in sys.modules
        assert "arclet.alconna" not in sys.modules
    """)
    assert result.returncode == 0, result.stdout + result.stderr


def test_configured_commands_load_once_or_explain_missing_extra():
    result = _start("""
        import nonebot
        nonebot.init(driver="~none", command_start={"!"}, uniperm_builtin_plugins=["commands"])
        core = nonebot.require("uniperm")
        commands = nonebot.require("uniperm.builtins.plugins.commands")
        assert commands.__plugin__.parent_plugin is core.__plugin__
        assert commands.__plugin__.metadata.type == "application"
        assert commands.__plugin__.matcher == {commands.perm_cmd}
        assert core.nodes.list_nodes("uniperm.manage")
        assert commands.perm_alc.parse("!perm whoami").matched
        assert "!perm grant" in commands.perm_alc.get_help()
        assert nonebot.require("uniperm.builtins.plugins.commands") is commands
    """)
    output = result.stdout + result.stderr
    if find_spec("nonebot_plugin_alconna") is None:
        assert result.returncode != 0 and b"nonebot-plugin-uniperm[commands]" in output, output
    else:
        assert result.returncode == 0, output


@pytest.mark.parametrize("field", ["uniperm_cache_max_entries", "uniperm_cache_ttl_seconds"])
def test_cache_configuration(field):
    assert getattr(Config(**{field: 0}), field) == 0
    with pytest.raises(ValidationError):
        Config(**{field: -1})


def test_only_known_builtin_names_are_accepted():
    assert not Config().uniperm_builtin_plugins
    with pytest.raises(ValidationError):
        Config(uniperm_builtin_plugins={"other"})
