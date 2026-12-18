"""Domain errors carry a translation key and its formatting parameters."""

from enum import StrEnum


class ErrorCode(StrEnum):
    """Error codes identify entries under the error translation group."""

    INVALID_NODE = "invalid_node"
    INVALID_SUBJECT = "invalid_subject"
    INVALID_DURATION = "invalid_duration"
    ROLE_NOT_FOUND = "role_not_found"
    ROLE_EXISTS = "role_already_exists"
    CYCLIC_INHERITANCE = "cyclic_inheritance"
    NODE_CONFLICT = "node_conflict"
    INTERNAL = "internal_error"


class UniPermError(Exception):
    """A predictable failure with structured parameters."""

    def __init__(self, code: ErrorCode, **params: object) -> None:
        self.code = code
        self.params = params
        super().__init__(f"{code.value} {params}" if params else code.value)
