"""Declare, normalize and match permission nodes."""

import re
from dataclasses import dataclass, replace

from .cache import cache
from .errors import ErrorCode, UniPermError
from .utils import Effect

NODE_PATTERN = re.compile(r"(?:\*|[a-z0-9_-]+(?:\.[a-z0-9_-]+)*(?:\.\*)?)")


@dataclass(frozen=True)
class NodeSpec:
    """Metadata and optional fallback for a permission node."""

    name: str
    default: Effect | None = None
    description: str = ""


_NODES: dict[str, NodeSpec] = {}


def normalize_node(raw: str) -> str:
    """Normalize a node or raise INVALID_NODE."""
    cleaned = raw.strip().lower()
    if not NODE_PATTERN.fullmatch(cleaned):
        raise UniPermError(ErrorCode.INVALID_NODE, node=raw)
    return cleaned


def match_node(pattern: str, target: str) -> tuple[int, int] | None:
    """Rank exact, prefix and global matches, then prefer deeper prefixes."""
    if pattern == "*":
        return (0, 0)
    if pattern == target:
        return (2, 0)
    if pattern.endswith(".*"):
        prefix = pattern[:-2]
        if target == prefix or target.startswith(prefix + "."):
            return (1, prefix.count(".") + 1)
    return None


def declare(spec: NodeSpec) -> None:
    """Register a node idempotently and reject conflicting declarations."""
    normalized = replace(spec, name=normalize_node(spec.name))
    existing = _NODES.get(normalized.name)
    if existing is not None:
        if existing != normalized:
            raise UniPermError(ErrorCode.NODE_CONFLICT, node=normalized.name)
        return
    _NODES[normalized.name] = normalized
    if normalized.default is not None:
        cache.invalidate()


def node_default(name: str) -> Effect | None:
    """Return the declared fallback, if any."""
    spec = _NODES.get(name)
    return spec.default if spec else None


def list_nodes(prefix: str | None = None) -> list[NodeSpec]:
    """List declarations in name order, optionally filtering by prefix."""
    specs = sorted(_NODES.values(), key=lambda spec: spec.name)
    if prefix is None:
        return specs
    cleaned = prefix.strip().lower()
    return [spec for spec in specs if spec.name.startswith(cleaned)]
