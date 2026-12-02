import ast
import json
from pathlib import Path

from nonebot import get_plugin
from tarina import lang

import uniperm

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "src" / "uniperm"
TESTS_DIR = ROOT / "tests"


def _flatten_keys(data: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in data.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys |= _flatten_keys(v, full)
        else:
            keys.add(full)
    return keys


def test_all_python_sources_are_pure_ascii_and_clean() -> None:
    for directory in (PKG_DIR, TESTS_DIR):
        for py_file in directory.rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            assert content.isascii(), f"Non-ASCII characters found in {py_file}"
            tree = ast.parse(content, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    assert not node.name.lstrip("_").startswith("build_"), (
                        f"Forbidden build_* function '{node.name}' found in {py_file}"
                    )
                if directory == PKG_DIR and isinstance(node, ast.Global):
                    raise AssertionError(f"Forbidden 'global' statement found in {py_file}")


def test_locale_key_parity_and_metadata() -> None:
    locales_dir = PKG_DIR / "locales"
    en_data = json.loads((locales_dir / "en-US.json").read_text(encoding="utf-8"))
    zh_data = json.loads((locales_dir / "zh-CN.json").read_text(encoding="utf-8"))
    assert _flatten_keys(en_data) == _flatten_keys(zh_data)

    plugin = get_plugin("uniperm")
    assert plugin is not None
    assert plugin.metadata is not None
    assert plugin.metadata.type == "application"
    assert "en-US" in lang.locales and "zh-CN" in lang.locales
    assert uniperm.t("reply.denied", locale="en-US", node="kb.write") != uniperm.t(
        "reply.denied", locale="zh-CN", node="kb.write"
    )
