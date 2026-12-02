from typing import Any


class UniPermError(Exception):
    """Base structured exception for nonebot-plugin-uniperm."""

    code: str = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, **params: Any) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.params = params


class RoleAlreadyExistsError(UniPermError):
    code = "role_already_exists"

    def __init__(self, name: str) -> None:
        super().__init__(f"Role '{name}' already exists", name=name)


class RoleNotFoundError(UniPermError):
    code = "role_not_found"

    def __init__(self, name: str) -> None:
        super().__init__(f"Role '{name}' does not exist", name=name)


class CyclicInheritanceError(UniPermError):
    code = "cyclic_inheritance"

    def __init__(self, child: str, parent: str) -> None:
        super().__init__(
            f"Inheritance '{child} -> {parent}' would create a cycle",
            child=child,
            parent=parent,
        )


class InvalidNodeError(UniPermError):
    code = "invalid_node"

    def __init__(self, node: str) -> None:
        super().__init__(f"Invalid permission node '{node}'", node=node)


class InvalidDurationError(UniPermError):
    code = "invalid_duration"

    def __init__(self, raw: str) -> None:
        super().__init__(f"Invalid duration '{raw}'", raw=raw)


class InvalidSubjectError(UniPermError):
    code = "invalid_subject"

    def __init__(self, subject: str) -> None:
        super().__init__(f"Invalid subject '{subject}'", subject=subject)
