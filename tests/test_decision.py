"""决策矩阵：`decide()` 的语义锁定测试。"""

from datetime import UTC, datetime, timedelta

import pytest

from uniperm import Effect, NodeSpec, RuleRecord, declare
from uniperm.decision import decide, earliest_expiry
from uniperm.errors import ErrorCode, UniPermError
from uniperm.subjects import SubjectEntry
from uniperm.utils import utcnow

NOW = utcnow()


def _entry(raw: str) -> SubjectEntry:
    return SubjectEntry.parse(raw)


def _rule(subject: str, node: str, effect: Effect, **kwargs) -> RuleRecord:
    return RuleRecord(subject_key=subject, node=node, effect=effect, source="direct", **kwargs)


CHAIN = (
    _entry("user:qq:20002"),
    _entry("scene:qq:30003"),
    _entry("scope:qq"),
    _entry("default"),
)


def test_no_rules_falls_back_to_global_default():
    for default in (Effect.ALLOW, Effect.DENY):
        decision = decide(CHAIN, {}, "kb.write", now=NOW, default_effect=default)
        assert decision.allowed is (default is Effect.ALLOW)
        assert decision.reason == "default"
        assert decision.matched_subject is None
        assert decision.checked_subjects == tuple(e.key for e in CHAIN)


def test_node_default_wins_over_global_default():
    declare(NodeSpec("tests.node_default", Effect.ALLOW))
    decision = decide(CHAIN, {}, "tests.node_default", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.reason == "node_default"


def test_rule_wins_over_node_default():
    declare(NodeSpec("tests.node_default", Effect.ALLOW))
    rules = {"user:qq:20002": [_rule("user:qq:20002", "tests.node_default", Effect.DENY)]}
    decision = decide(CHAIN, rules, "tests.node_default", now=NOW, default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.reason == "matched_direct"


def test_most_specific_subject_wins():
    """广域 deny 压不住具体 allow。"""
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW)],
        "scope:qq": [_rule("scope:qq", "kb.write", Effect.DENY)],
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.matched_subject == "user:qq:20002"


def test_more_specific_deny_beats_broad_allow():
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.DENY)],
        "scope:qq": [_rule("scope:qq", "kb.write", Effect.ALLOW)],
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.matched_subject == "user:qq:20002"


def test_chain_order_is_normalized_by_priority():
    """调用方顺序错了也按主体优先级判定。"""
    reversed_chain = tuple(reversed(CHAIN))
    rules = {"user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW)]}
    decision = decide(reversed_chain, rules, "kb.write", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.matched_subject == "user:qq:20002"


def test_within_one_subject_deny_beats_allow_at_same_specificity():
    rules = {
        "user:qq:20002": [
            _rule("user:qq:20002", "kb.*", Effect.ALLOW),
            _rule("user:qq:20002", "kb.*", Effect.DENY),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.ALLOW)
    assert decision.allowed is False


def test_more_specific_node_pattern_beats_deny():
    rules = {
        "user:qq:20002": [
            _rule("user:qq:20002", "kb.*", Effect.DENY),
            _rule("user:qq:20002", "kb.write", Effect.ALLOW),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is True


def test_direct_rule_beats_role_rule_at_same_specificity():
    rules = {
        "user:qq:20002": [
            _rule("user:qq:20002", "kb.write", Effect.DENY),
            RuleRecord(
                subject_key="user:qq:20002",
                node="kb.write",
                effect=Effect.ALLOW,
                source="role",
                role_name="admin",
                role_priority=100,
            ),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is False
    assert decision.reason == "matched_direct"


def test_higher_role_priority_wins():
    rules = {
        "user:qq:20002": [
            RuleRecord("user:qq:20002", "kb.write", Effect.ALLOW, "role", "junior", 1),
            RuleRecord("user:qq:20002", "kb.write", Effect.DENY, "role", "senior", 10),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.matched_rule.role_name == "senior"
    assert decision.reason == "matched_role"


def test_expired_rule_is_ignored():
    expired = NOW - timedelta(minutes=1)
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW, expires_at=expired)]
    }
    decision = decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY)
    assert decision.allowed is False
    assert decision.reason == "default"


def test_rule_expiring_in_future_still_applies():
    future = NOW + timedelta(minutes=1)
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW, expires_at=future)]
    }
    assert decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY).allowed is True


def test_expiry_boundary_is_exclusive():
    boundary = NOW
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW, expires_at=boundary)]
    }
    assert decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY).allowed is False


def test_naive_expiry_is_treated_as_utc():
    naive = (NOW + timedelta(hours=1)).replace(tzinfo=None)
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW, expires_at=naive)]
    }
    assert decide(CHAIN, rules, "kb.write", now=NOW, default_effect=Effect.DENY).allowed is True


def test_earliest_expiry_covers_whole_chain():
    soon = NOW + timedelta(minutes=1)
    later = NOW + timedelta(hours=1)
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW, expires_at=later)],
        "scope:qq": [_rule("scope:qq", "kb.write", Effect.DENY, expires_at=soon)],
    }
    assert earliest_expiry(CHAIN, rules, "kb.write", now=NOW) == soon


def test_earliest_expiry_ignores_unrelated_nodes():
    rules = {
        "user:qq:20002": [
            _rule(
                "user:qq:20002", "kb.write", Effect.ALLOW, expires_at=NOW + timedelta(hours=1)
            ),
            _rule(
                "user:qq:20002", "other.node", Effect.ALLOW, expires_at=NOW + timedelta(minutes=1)
            ),
        ]
    }
    assert earliest_expiry(CHAIN, rules, "kb.write", now=NOW) == NOW + timedelta(hours=1)


def test_earliest_expiry_none_when_no_rules():
    assert earliest_expiry(CHAIN, {}, "kb.write", now=NOW) is None


@pytest.mark.parametrize("node", ["kb.write", "KB.WRITE", "  kb.write  "])
def test_decide_normalizes_node(node):
    rules = {"user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW)]}
    assert decide(CHAIN, rules, node, now=NOW, default_effect=Effect.DENY).allowed is True


def test_decide_rejects_invalid_node():
    with pytest.raises(UniPermError) as exc:
        decide(CHAIN, {}, "kb..write", now=NOW, default_effect=Effect.DENY)
    assert exc.value.code is ErrorCode.INVALID_NODE


def test_now_is_timezone_aware():
    assert NOW.tzinfo is UTC
    assert isinstance(NOW, datetime)
