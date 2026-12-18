"""Decision precedence for active rules."""

from uniperm import Effect, RuleRecord
from uniperm.decision import decide
from uniperm.subjects import SubjectEntry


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
        decision = decide(CHAIN, {}, "kb.write", default_effect=default)
        assert decision.allowed is (default is Effect.ALLOW)
        assert decision.reason == "default"
        assert decision.matched_subject is None
        assert decision.checked_subjects == tuple(e.key for e in CHAIN)


def test_node_default_wins_over_global_default():
    decision = decide(CHAIN, {}, "tests.node_default", node_default=Effect.ALLOW, default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.reason == "node_default"


def test_rule_wins_over_node_default():
    rules = {"user:qq:20002": [_rule("user:qq:20002", "tests.node_default", Effect.DENY)]}
    decision = decide(CHAIN, rules, "tests.node_default", node_default=Effect.ALLOW, default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.reason == "matched_direct"


def test_most_specific_subject_wins():
    """A broad deny cannot override a more specific subject."""
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW)],
        "scope:qq": [_rule("scope:qq", "kb.write", Effect.DENY)],
    }
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.matched_subject == "user:qq:20002"


def test_more_specific_deny_beats_broad_allow():
    rules = {
        "user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.DENY)],
        "scope:qq": [_rule("scope:qq", "kb.write", Effect.ALLOW)],
    }
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.matched_subject == "user:qq:20002"


def test_chain_order_is_normalized_by_priority():
    """Subject priorities take precedence over input order."""
    reversed_chain = tuple(reversed(CHAIN))
    rules = {"user:qq:20002": [_rule("user:qq:20002", "kb.write", Effect.ALLOW)]}
    decision = decide(reversed_chain, rules, "kb.write", default_effect=Effect.DENY)
    assert decision.allowed is True
    assert decision.matched_subject == "user:qq:20002"


def test_within_one_subject_deny_beats_allow_at_same_specificity():
    rules = {
        "user:qq:20002": [
            _rule("user:qq:20002", "kb.*", Effect.ALLOW),
            _rule("user:qq:20002", "kb.*", Effect.DENY),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.ALLOW)
    assert decision.allowed is False


def test_more_specific_node_pattern_beats_deny():
    rules = {
        "user:qq:20002": [
            _rule("user:qq:20002", "kb.*", Effect.DENY),
            _rule("user:qq:20002", "kb.write", Effect.ALLOW),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.DENY)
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
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.DENY)
    assert decision.allowed is False
    assert decision.reason == "matched_direct"


def test_higher_role_priority_wins():
    rules = {
        "user:qq:20002": [
            RuleRecord("user:qq:20002", "kb.write", Effect.ALLOW, "role", "junior", 1),
            RuleRecord("user:qq:20002", "kb.write", Effect.DENY, "role", "senior", 10),
        ]
    }
    decision = decide(CHAIN, rules, "kb.write", default_effect=Effect.ALLOW)
    assert decision.allowed is False
    assert decision.matched_rule.role_name == "senior"
    assert decision.reason == "matched_role"


def test_exact_parent_beats_direct_wildcard():
    key = CHAIN[0].key
    rules = {key: [_rule(key, "kb.*", Effect.DENY), RuleRecord(key, "kb", Effect.ALLOW, "role")]}
    assert decide(CHAIN, rules, "kb", default_effect=Effect.DENY).allowed
