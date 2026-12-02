import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from .registry import get_node, normalize_node
from .schemas import Effect, EvalResult, RuleRecord


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_rule_active(rule: RuleRecord, now: datetime) -> bool:
    if rule.expires_at is None:
        return True
    return _ensure_utc(rule.expires_at) > _ensure_utc(now)


def match_node(pattern: str, target: str) -> int | None:
    """Return match specificity score if pattern matches target node, else None.

    Precedence: exact match (1000+depth) > prefix wildcard (100+depth) > global '*' (1).
    """
    pat = pattern.strip().lower()
    tgt = target.strip().lower()
    if not pat or not tgt:
        return None
    if pat == "*":
        return 1
    if pat.endswith(".*"):
        prefix = pat[:-2]
        if tgt == prefix or tgt.startswith(f"{prefix}."):
            return 100 + len(prefix.split("."))
        return None
    if pat == tgt:
        return 1000 + len(tgt.split("."))
    return None


def _rule_sort_key(rule: RuleRecord, specificity: int) -> tuple[int, int, int, int]:
    """Higher tuple wins: specificity -> direct over role -> role priority -> deny over allow."""
    source_rank = 1 if rule.source == "direct" else 0
    role_prio = rule.role_priority if rule.source == "role" else 0
    effect_rank = 1 if rule.effect == "deny" else 0
    return (specificity, source_rank, role_prio, effect_rank)


def evaluate_subject_rules(
    subject_keys: Sequence[str],
    rules_by_subject: Mapping[str, Sequence[RuleRecord]],
    node: str,
    *,
    now: datetime,
    default_effect: Effect = "deny",
) -> EvalResult:
    """Evaluate a permission node across an ordered subject chain (most specific first)."""
    target_node = normalize_node(node)
    checked = list(subject_keys)

    for subject_key in checked:
        candidates: list[tuple[tuple[int, int, int, int], RuleRecord]] = []
        for rule in rules_by_subject.get(subject_key, ()):
            if not is_rule_active(rule, now):
                continue
            spec = match_node(rule.node, target_node)
            if spec is not None:
                candidates.append((_rule_sort_key(rule, spec), rule))

        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            winner = candidates[0][1]
            reason = (
                f"matched_direct:{winner.node}"
                if winner.source == "direct"
                else f"matched_role:{winner.role_name}:{winner.node}"
            )
            return EvalResult(
                node=target_node,
                allowed=(winner.effect == "allow"),
                effect=winner.effect,
                reason=reason,
                matched_subject=subject_key,
                matched_rule=winner,
                checked_subjects=checked,
            )

    declared = get_node(target_node)
    fallback_effect: Effect = declared.default if declared is not None else default_effect
    fallback_reason = "node_default" if declared is not None else "global_default"
    return EvalResult(
        node=target_node,
        allowed=(fallback_effect == "allow"),
        effect=fallback_effect,
        reason=fallback_reason,
        matched_subject=None,
        matched_rule=None,
        checked_subjects=checked,
    )


class PolicyCache:
    """Versioned in-memory TTL cache invalidated immediately on any policy write."""

    def __init__(self, ttl_seconds: int = 300) -> None:
        self._ttl = max(0, ttl_seconds)
        self._version = 0
        self._store: dict[tuple[int, tuple[str, ...], str], tuple[float, EvalResult]] = {}

    @property
    def version(self) -> int:
        return self._version

    def get(self, subject_keys: Sequence[str], node: str) -> EvalResult | None:
        if self._ttl <= 0:
            return None
        key = (self._version, tuple(subject_keys), node)
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, result = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        return result

    def set(self, subject_keys: Sequence[str], node: str, result: EvalResult) -> None:
        if self._ttl <= 0:
            return
        key = (self._version, tuple(subject_keys), node)
        self._store[key] = (time.monotonic() + self._ttl, result)

    def invalidate(self) -> None:
        self._version += 1
        self._store.clear()
