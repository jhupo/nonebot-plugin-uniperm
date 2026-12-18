"""Select the winning active rule without consulting external state."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from .nodes import match_node
from .subjects import SubjectEntry
from .utils import Effect

RuleSource = Literal["direct", "role"]


@dataclass(frozen=True)
class RuleRecord:
    """A direct or role-derived permission rule."""

    subject_key: str
    node: str
    effect: Effect
    source: RuleSource
    role_name: str | None = None
    role_priority: int = 0
    expires_at: datetime | None = None


@dataclass(frozen=True)
class Decision:
    """The effective permission and its provenance."""

    node: str
    effect: Effect
    reason: str
    matched_subject: str | None = None
    matched_rule: RuleRecord | None = None
    checked_subjects: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return self.effect is Effect.ALLOW


def decide(
    chain: Sequence[SubjectEntry],
    rules_by_subject: Mapping[str, Iterable[RuleRecord]],
    node: str,
    *,
    node_default: Effect | None = None,
    default_effect: Effect,
) -> Decision:
    """Choose the best active rule on the first matching subject for a normalized node."""
    ordered = sorted(chain, key=lambda item: item.priority)
    checked = tuple(entry.key for entry in ordered)
    for entry in ordered:
        best = None
        best_rank = None
        for rule in rules_by_subject.get(entry.key, ()):
            specificity = match_node(rule.node, node)
            if specificity is None:
                continue
            rank = (specificity, rule.source == "direct", rule.role_priority, rule.effect is Effect.DENY)
            if best_rank is None or rank > best_rank:
                best, best_rank = rule, rank
        if best is not None:
            return Decision(
                node=node,
                effect=best.effect,
                reason="matched_direct" if best.source == "direct" else "matched_role",
                matched_subject=entry.key,
                matched_rule=best,
                checked_subjects=checked,
            )
    return Decision(
        node=node,
        effect=node_default if node_default is not None else default_effect,
        reason="node_default" if node_default is not None else "default",
        checked_subjects=checked,
    )
