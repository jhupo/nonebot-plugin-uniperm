"""节点声明、归一与通配匹配。"""

import pytest

from uniperm import Effect, NodeSpec, declare
from uniperm.errors import ErrorCode, UniPermError
from uniperm.nodes import list_nodes, match_node, node_default, normalize_node


def test_normalize_node():
    assert normalize_node("  KB.Write  ") == "kb.write"
    assert normalize_node("kb.*") == "kb.*"
    assert normalize_node("*") == "*"


@pytest.mark.parametrize("bad", ["", "kb..write", "kb.", ".kb", "kb.**", "kb write", "KB.WRITE!"])
def test_normalize_node_rejects(bad):
    with pytest.raises(UniPermError) as exc:
        normalize_node(bad)
    assert exc.value.code is ErrorCode.INVALID_NODE


@pytest.mark.parametrize(
    ("pattern", "target", "expected"),
    [
        ("*", "anything.at.all", 0),
        ("kb.write", "kb.write", 9),
        ("kb.*", "kb.write", 3),
        ("kb.*", "kb", 3),
        ("kb.*", "kbx.write", None),
        ("kb", "kb.write", None),
        ("kb.write", "kb.read", None),
    ],
)
def test_match_node(pattern, target, expected):
    assert match_node(pattern, target) == expected


def test_specificity_prefers_exact_over_wildcard():
    assert match_node("kb.write", "kb.write") > match_node("kb.*", "kb.write")
    assert match_node("kb.*", "kb.write") > match_node("*", "kb.write")


def test_declare_is_idempotent_and_conflict_raises():
    declare(NodeSpec("tests.idempotent", Effect.ALLOW, "same"))
    declare(NodeSpec("tests.idempotent", Effect.ALLOW, "same"))
    assert node_default("tests.idempotent") is Effect.ALLOW

    with pytest.raises(UniPermError) as exc:
        declare(NodeSpec("tests.idempotent", Effect.DENY, "same"))
    assert exc.value.code is ErrorCode.NODE_CONFLICT


def test_declare_normalizes_name():
    declare(NodeSpec("Tests.Normalized", Effect.DENY))
    assert node_default("tests.normalized") is Effect.DENY
    assert any(spec.name == "tests.normalized" for spec in list_nodes("tests."))


def test_builtin_nodes_present():
    names = {spec.name for spec in list_nodes()}
    assert {"uniperm.view", "uniperm.manage"} <= names
