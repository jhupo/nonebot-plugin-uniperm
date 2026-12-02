from collections import deque
from datetime import datetime, timezone


def is_not_expired(expires_at: datetime | None, now: datetime) -> bool:
    """Return True when a rule/assignment has no expiry or has not yet expired."""
    if expires_at is None:
        return True
    exp = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
    return exp > now


def expand_role_ids(root_role_id: int, inherit_adj: dict[int, list[int]]) -> set[int]:
    """BFS-expand a role and all of its transitive parent roles in the inheritance DAG."""
    visited: set[int] = {root_role_id}
    queue: deque[int] = deque([root_role_id])
    while queue:
        cur = queue.popleft()
        for parent_id in inherit_adj.get(cur, ()):
            if parent_id not in visited:
                visited.add(parent_id)
                queue.append(parent_id)
    return visited
