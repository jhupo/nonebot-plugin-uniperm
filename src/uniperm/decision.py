"""判定：纯函数，不碰数据库、不碰配置对象以外的状态。"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from .nodes import match_node, node_default, normalize_node
from .subjects import SubjectEntry
from .utils import Effect, earliest, is_expired

RuleSource = Literal["direct", "role"]


@dataclass(frozen=True)
class RuleRecord:
    """一条参与判定的规则（直接授权或经角色继承而来）。"""

    subject_key: str
    node: str
    effect: Effect
    source: RuleSource
    role_name: str | None = None
    role_priority: int = 0
    expires_at: datetime | None = None


@dataclass(frozen=True)
class Decision:
    """一次判定结果。"""

    node: str
    allowed: bool
    effect: Effect
    reason: str
    matched_subject: str | None = None
    matched_rule: RuleRecord | None = None
    checked_subjects: tuple[str, ...] = ()


def _candidates(
    chain: Sequence[SubjectEntry],
    rules_by_subject: Mapping[str, Iterable[RuleRecord]],
    target: str,
    now: datetime,
) -> list[tuple[str, tuple[int, int, int, int], RuleRecord]]:
    """收集主体链上所有命中该节点且未过期的规则，附带排序键。

    结果按主体优先级分组、组内按排序键降序；取第一个元素即「最具体主体里最该生效的规则」。
    排序键 = (节点特异度, 来源权重[直接>角色], 角色优先级, deny 权重[同层 deny 压 allow])。
    """
    found: list[tuple[str, tuple[int, int, int, int], RuleRecord]] = []
    for entry in sorted(chain, key=lambda item: item.priority):
        group: list[tuple[str, tuple[int, int, int, int], RuleRecord]] = []
        for rule in rules_by_subject.get(entry.key, ()):
            if is_expired(rule.expires_at, now):
                continue
            specificity = match_node(rule.node, target)
            if specificity is None:
                continue
            group.append(
                (
                    entry.key,
                    (
                        specificity,
                        2 if rule.source == "direct" else 1,
                        rule.role_priority,
                        1 if rule.effect is Effect.DENY else 0,
                    ),
                    rule,
                )
            )
        group.sort(key=lambda item: item[1], reverse=True)
        found.extend(group)
    return found


def decide(
    chain: Sequence[SubjectEntry],
    rules_by_subject: Mapping[str, Iterable[RuleRecord]],
    node: str,
    *,
    now: datetime,
    default_effect: Effect,
) -> Decision:
    """按主体链从最具体到最宽泛判定。

    语义：**最具体主体胜出**。命中第一个有规则的主体后，deny 只在同层规则之间生效，
    广域 deny 压不住具体 allow；链上没有任何规则时才落到节点默认值 / 全局默认值。
    """
    target = normalize_node(node)
    ordered = sorted(chain, key=lambda item: item.priority)
    checked = tuple(entry.key for entry in ordered)

    for subject_key, _, rule in _candidates(ordered, rules_by_subject, target, now):
        return Decision(
            node=target,
            allowed=rule.effect is Effect.ALLOW,
            effect=rule.effect,
            reason="matched_direct" if rule.source == "direct" else "matched_role",
            matched_subject=subject_key,
            matched_rule=rule,
            checked_subjects=checked,
        )

    declared = node_default(target)
    effect = declared if declared is not None else default_effect
    return Decision(
        node=target,
        allowed=effect is Effect.ALLOW,
        effect=effect,
        reason="node_default" if declared is not None else "default",
        checked_subjects=checked,
    )


def earliest_expiry(
    chain: Sequence[SubjectEntry],
    rules_by_subject: Mapping[str, Iterable[RuleRecord]],
    node: str,
    *,
    now: datetime,
) -> datetime | None:
    """主体链上所有命中该节点的活跃规则中最早的过期时间。

    缓存靠它决定条目何时必须重算：任意一条相关规则过期都可能改变结论。
    """
    target = normalize_node(node)
    ordered = sorted(chain, key=lambda item: item.priority)
    found = _candidates(ordered, rules_by_subject, target, now)
    return earliest(*(rule.expires_at for _, _, rule in found))
