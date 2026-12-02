import re
from collections.abc import Awaitable, Callable
from typing import Any

from nonebot.adapters import Bot, Event

from .exceptions import InvalidNodeError
from .schemas import Effect, PermNodeSpec, SubjectEntry

_NODE_RE = re.compile(r"^(\*|[a-z0-9_-]+(\.[a-z0-9_-]+)*(\.\*)?)$")

SubjectProvider = Callable[
    [Bot, Event, Any],
    list[SubjectEntry] | Awaitable[list[SubjectEntry]],
]


def normalize_node(node: str) -> str:
    """Validate and normalize a permission node string."""
    cleaned = node.strip().lower()
    if not cleaned or not _NODE_RE.match(cleaned):
        raise InvalidNodeError(node)
    return cleaned


class _PermRegistry:
    """Holds declared permission node specs and custom subject providers."""

    def __init__(self) -> None:
        self._nodes: dict[str, PermNodeSpec] = {}
        self._providers: list[SubjectProvider] = []

    def register_node(
        self,
        node: str,
        *,
        description: str = "",
        default: Effect = "deny",
        plugin: str = "",
    ) -> PermNodeSpec:
        normalized = normalize_node(node)
        spec = PermNodeSpec(
            node=normalized,
            description=description,
            default=default,
            plugin=plugin,
        )
        self._nodes[normalized] = spec
        return spec

    def get_node(self, node: str) -> PermNodeSpec | None:
        return self._nodes.get(node.strip().lower())

    def list_nodes(self, prefix: str | None = None) -> list[PermNodeSpec]:
        items = sorted(self._nodes.values(), key=lambda s: s.node)
        if not prefix:
            return items
        clean_prefix = prefix.strip().lower()
        return [item for item in items if item.node.startswith(clean_prefix)]

    def register_subject_provider(self, provider: SubjectProvider) -> SubjectProvider:
        if provider not in self._providers:
            self._providers.append(provider)
        return provider

    def remove_subject_provider(self, provider: SubjectProvider) -> None:
        if provider in self._providers:
            self._providers.remove(provider)

    def providers(self) -> tuple[SubjectProvider, ...]:
        return tuple(self._providers)


registry = _PermRegistry()
register_node = registry.register_node
get_node = registry.get_node
list_nodes = registry.list_nodes
register_subject_provider = registry.register_subject_provider
remove_subject_provider = registry.remove_subject_provider

# Register built-in uniperm administrative nodes.
register_node(
    "uniperm.view",
    description="Inspect registered nodes, subject rules, and permission traces",
    default="deny",
    plugin="nonebot_plugin_uniperm",
)
register_node(
    "uniperm.manage",
    description="Manage roles, inheritance, and permission grants",
    default="deny",
    plugin="nonebot_plugin_uniperm",
)
