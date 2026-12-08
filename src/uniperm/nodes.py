"""权限节点：声明、归一与通配匹配。

节点是 uniperm 里**唯一**需要显式声明的东西（`declare`）。角色、授权、主体链、
判定、缓存都不需要任何注册动作。
"""

import re
from dataclasses import dataclass, replace

from .errors import ErrorCode, UniPermError
from .utils import Effect

# `kb.write`、`kb.*`、`*`；不允许空段、不允许 `**`、不允许尾随点。
NODE_PATTERN = re.compile(r"^(?:\*|[a-z0-9_-]+(?:\.(?:[a-z0-9_-]+|\*))*)$")


@dataclass(frozen=True)
class NodeSpec:
    """一个被声明的权限节点。"""

    name: str
    default: Effect | None = None
    description: str = ""


_NODES: dict[str, NodeSpec] = {}


def normalize_node(raw: str) -> str:
    """节点名归一：去空白 + 小写，并做语法校验。"""
    cleaned = raw.strip().lower()
    if not NODE_PATTERN.match(cleaned):
        raise UniPermError(ErrorCode.INVALID_NODE, node=raw)
    return cleaned


def match_node(pattern: str, target: str) -> int | None:
    """判断 `pattern`（可为通配）是否命中 `target`。

    返回特异度（数字越大越具体），未命中返回 `None`。这是全库唯一的节点匹配实现。
    """
    if pattern == "*":
        return 0
    if pattern == target:
        return len(target) + 1
    if pattern.endswith(".*"):
        prefix = pattern[:-2]
        if target == prefix or target.startswith(prefix + "."):
            return len(prefix) + 1
    return None


def declare(spec: NodeSpec) -> None:
    """声明一个权限节点。

    重复声明完全相同的规格是幂等的；同名但规格不同直接报错，不再静默覆盖。
    """
    normalized = replace(spec, name=normalize_node(spec.name))
    existing = _NODES.get(normalized.name)
    if existing is not None:
        if existing != normalized:
            raise UniPermError(ErrorCode.NODE_CONFLICT, node=normalized.name)
        return
    _NODES[normalized.name] = normalized


def node_default(name: str) -> Effect | None:
    """节点声明时给出的默认效果；未声明则为 `None`。"""
    spec = _NODES.get(name)
    return spec.default if spec else None


def list_nodes(prefix: str | None = None) -> list[NodeSpec]:
    """列出已声明节点，可按前缀过滤。"""
    specs = sorted(_NODES.values(), key=lambda spec: spec.name)
    if prefix is None:
        return specs
    cleaned = prefix.strip().lower()
    return [spec for spec in specs if spec.name.startswith(cleaned)]


declare(NodeSpec("uniperm.view", description="查看权限信息"))
declare(NodeSpec("uniperm.manage", description="管理角色与授权"))
