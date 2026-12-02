"""Initial schema for nonebot-plugin-uniperm.

Revision ID: 0001_uniperm
Revises:
Create Date: 2026-12-02 17:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_uniperm"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = ("uniperm",)
depends_on: str | Sequence[str] | None = None


def _is_target_bind(name: str) -> bool:
    return name in ("", "uniperm")


def upgrade(name: str = "") -> None:
    if not _is_target_bind(name):
        return

    op.create_table(
        "uniperm_role",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=256), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uniperm_role")),
    )
    op.create_index(op.f("ix_uniperm_role_name"), "uniperm_role", ["name"], unique=True)

    op.create_table(
        "uniperm_role_inherit",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("parent_role_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["uniperm_role.id"],
            name=op.f("fk_uniperm_role_inherit_role_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_role_id"],
            ["uniperm_role.id"],
            name=op.f("fk_uniperm_role_inherit_parent_role_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uniperm_role_inherit")),
        sa.UniqueConstraint("role_id", "parent_role_id", name="uq_uniperm_role_inherit"),
    )
    op.create_index(op.f("ix_uniperm_role_inherit_role_id"), "uniperm_role_inherit", ["role_id"])
    op.create_index(
        op.f("ix_uniperm_role_inherit_parent_role_id"),
        "uniperm_role_inherit",
        ["parent_role_id"],
    )

    op.create_table(
        "uniperm_role_permission",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("node", sa.String(length=128), nullable=False),
        sa.Column("effect", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["uniperm_role.id"],
            name=op.f("fk_uniperm_role_permission_role_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uniperm_role_permission")),
        sa.UniqueConstraint("role_id", "node", name="uq_uniperm_role_perm_node"),
    )
    op.create_index(
        op.f("ix_uniperm_role_permission_role_id"), "uniperm_role_permission", ["role_id"]
    )

    op.create_table(
        "uniperm_subject_role",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("subject_key", sa.String(length=256), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["uniperm_role.id"],
            name=op.f("fk_uniperm_subject_role_role_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uniperm_subject_role")),
        sa.UniqueConstraint("subject_key", "role_id", name="uq_uniperm_subject_role"),
    )
    op.create_index("idx_uniperm_subject_role_key", "uniperm_subject_role", ["subject_key"])
    op.create_index(op.f("ix_uniperm_subject_role_role_id"), "uniperm_subject_role", ["role_id"])

    op.create_table(
        "uniperm_subject_permission",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("subject_key", sa.String(length=256), nullable=False),
        sa.Column("node", sa.String(length=128), nullable=False),
        sa.Column("effect", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_uniperm_subject_permission")),
        sa.UniqueConstraint("subject_key", "node", name="uq_uniperm_subject_perm_node"),
    )
    op.create_index(
        "idx_uniperm_subject_perm_key", "uniperm_subject_permission", ["subject_key"]
    )


def downgrade(name: str = "") -> None:
    if not _is_target_bind(name):
        return
    op.drop_table("uniperm_subject_permission")
    op.drop_table("uniperm_subject_role")
    op.drop_table("uniperm_role_permission")
    op.drop_table("uniperm_role_inherit")
    op.drop_table("uniperm_role")
