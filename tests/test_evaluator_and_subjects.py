from datetime import timedelta

import pytest
from nonebot_plugin_uninfo.constraint import SupportAdapter, SupportScope
from nonebot_plugin_uninfo.model import Member, Role, Scene, SceneType, Session, User

import uniperm
from uniperm.evaluator import evaluate_subject_rules, match_node
from uniperm.exceptions import InvalidDurationError, InvalidNodeError
from uniperm.models import utcnow
from uniperm.schemas import RuleRecord, SubjectEntry
from uniperm.subjects import extract_subjects_from_session, parse_duration


def test_wildcard_specificity_and_precedence() -> None:
    assert match_node("*", "knowledge.doc.add") == 1
    assert match_node("knowledge.*", "knowledge.doc.add") == 101
    assert match_node("knowledge.doc.*", "knowledge.doc.add") == 102
    assert match_node("knowledge.doc.add", "knowledge.doc.add") == 1003
    assert match_node("knowledge.doc.*", "knowledge.search") is None

    now = utcnow()
    # More specific subject (user) overrides broader subject (scene), and deny beats allow.
    rules = {
        "scene:Ding:cid1": [
            RuleRecord(
                source="direct",
                subject_key="scene:Ding:cid1",
                node="knowledge.*",
                effect="allow",
            )
        ],
        "user:Ding:staff01": [
            RuleRecord(
                source="role",
                subject_key="user:Ding:staff01",
                node="knowledge.write",
                effect="allow",
                role_name="editor",
                role_priority=10,
            ),
            RuleRecord(
                source="role",
                subject_key="user:Ding:staff01",
                node="knowledge.write",
                effect="deny",
                role_name="blocked",
                role_priority=10,
            ),
        ],
    }
    res_write = evaluate_subject_rules(
        ["user:Ding:staff01", "scene:Ding:cid1", "default"],
        rules,
        "knowledge.write",
        now=now,
    )
    assert res_write.allowed is False
    assert res_write.matched_subject == "user:Ding:staff01"
    assert res_write.matched_rule is not None
    assert res_write.matched_rule.role_name == "blocked"

    # Unmatched on user falls through to scene wildcard allow.
    res_read = evaluate_subject_rules(
        ["user:Ding:staff01", "scene:Ding:cid1", "default"],
        rules,
        "knowledge.read",
        now=now,
    )
    assert res_read.allowed is True
    assert res_read.matched_subject == "scene:Ding:cid1"

    # Expired rule is lazily ignored and falls back to global_default for unregistered nodes.
    expired_rules = {
        "user:Ding:temp": [
            RuleRecord(
                source="direct",
                subject_key="user:Ding:temp",
                node="unregistered.demo.write",
                effect="allow",
                expires_at=now - timedelta(minutes=1),
            )
        ]
    }
    res_exp = evaluate_subject_rules(
        ["user:Ding:temp", "default"],
        expired_rules,
        "unregistered.demo.write",
        now=now,
    )
    assert res_exp.allowed is False
    assert res_exp.reason == "global_default"

    # Registered node uses its own node_default when no rules match.
    uniperm.register_node("demo.open.ping", description="Open ping", default="allow")
    res_open = evaluate_subject_rules(
        ["user:Ding:temp", "default"],
        {},
        "demo.open.ping",
        now=now,
    )
    assert res_open.allowed is True
    assert res_open.reason == "node_default"


def test_session_subject_chain_and_validation() -> None:
    user = User(id="staff01", name="Alice", nick="staff01")
    scene = Scene(id="cid_ops", type=SceneType.GROUP, name="Ops Group")
    member = Member(user=user, nick="Alice", roles=[Role("ADMINISTRATOR", 10, "admin")])
    sess = Session(
        self_id="bot1",
        adapter=SupportAdapter.feishu,
        scope=SupportScope.ding,
        scene=scene,
        user=user,
        member=member,
    )
    entries = extract_subjects_from_session(sess)
    keys = [e.key for e in entries]
    assert keys == [
        "user:Ding:cid_ops:staff01",
        "user:Ding:staff01",
        "role:Ding:cid_ops:ADMINISTRATOR",
        "role:Ding:ADMINISTRATOR",
        "scene:Ding:cid_ops",
        "scene_type:Ding:group",
        "scope:Ding",
        "default",
    ]

    assert parse_duration("24h") is not None
    assert parse_duration(None) is None
    with pytest.raises(InvalidDurationError):
        parse_duration("0h")
    with pytest.raises(InvalidDurationError):
        parse_duration("tomorrow")
    with pytest.raises(InvalidNodeError):
        uniperm.register_node("Bad Node!!")


def test_custom_subject_provider_registration() -> None:
    def _tag_provider(_bot, _event, _sess):
        return [SubjectEntry(key="tag:Ding:internal", kind="tag", priority=40, label="internal")]

    uniperm.register_subject_provider(_tag_provider)
    try:
        assert _tag_provider in uniperm.registry.registry.providers()
    finally:
        uniperm.remove_subject_provider(_tag_provider)
