from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Effect = Literal["allow", "deny"]


class PermNodeSpec(BaseModel):
    """Metadata declared by a plugin for a permission node."""

    node: str
    description: str = ""
    default: Effect = "deny"
    plugin: str = ""


class SubjectEntry(BaseModel):
    """Single subject in an ordered evaluation chain (most specific first)."""

    key: str
    kind: str
    priority: int
    label: str = ""


class RuleRecord(BaseModel):
    """Normalized rule evaluated by the decision engine."""

    source: Literal["direct", "role"]
    subject_key: str
    node: str
    effect: Effect
    role_name: str | None = None
    role_priority: int = 0
    expires_at: datetime | None = None
    granted_by: str = ""


class RoleInfo(BaseModel):
    """RBAC role group view including parent roles and attached permission rules."""

    id: int
    name: str
    description: str = ""
    priority: int = 0
    parents: list[str] = Field(default_factory=list)
    permissions: list[RuleRecord] = Field(default_factory=list)
    created_at: datetime


class EvalResult(BaseModel):
    """Explainable outcome of evaluating a permission node against a subject chain."""

    node: str
    allowed: bool
    effect: Effect
    reason: str
    matched_subject: str | None = None
    matched_rule: RuleRecord | None = None
    checked_subjects: list[str] = Field(default_factory=list)


class PermContext(BaseModel):
    """Unified runtime context exposing current speaker info and resolved subjects."""

    user_id: str | None = None
    user_name: str | None = None
    scene_id: str | None = None
    scene_name: str | None = None
    scene_type: str | None = None
    scope: str | None = None
    roles: list[str] = Field(default_factory=list)
    subjects: list[SubjectEntry] = Field(default_factory=list)
    raw_session: Any = Field(default=None, exclude=True)
