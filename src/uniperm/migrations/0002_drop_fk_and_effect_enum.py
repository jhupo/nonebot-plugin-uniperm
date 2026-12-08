"""去掉外键约束与审计列，effect 收敛为枚举。

级联删除改由 store 显式完成，因此不再需要数据库外键；`granted_by` / `created_at`
在重构后不再被任何代码读写。

Revision ID: 0002_uniperm
Revises: 0001_uniperm
Create Date: 2026-12-08 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_uniperm"
down_revision: str | Sequence[str] | None = "0001_uniperm"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EFFECT = sa.Enum("allow", "deny", native_enum=False, length=16, name="uniperm_effect")


def _is_target_bind(name: str) -> bool:
    return name in ("", "uniperm")


def upgrade(name: str = "") -> None:
    if not _is_target_bind(name):
        return

    with op.batch_alter_table("uniperm_role_inherit") as batch:
        batch.drop_constraint("fk_uniperm_role_inherit_role_id", type_="foreignkey")
        batch.drop_constraint("fk_uniperm_role_inherit_parent_role_id", type_="foreignkey")

    with op.batch_alter_table("uniperm_role_permission") as batch:
        batch.drop_constraint("fk_uniperm_role_permission_role_id", type_="foreignkey")
        batch.drop_column("granted_by")
        batch.drop_column("created_at")
        batch.alter_column(
            "effect",
            type_=_EFFECT,
            existing_type=sa.String(length=16),
            existing_nullable=False,
        )

    with op.batch_alter_table("uniperm_subject_role") as batch:
        batch.drop_constraint("fk_uniperm_subject_role_role_id", type_="foreignkey")
        batch.drop_column("granted_by")
        batch.drop_column("created_at")

    with op.batch_alter_table("uniperm_subject_permission") as batch:
        batch.drop_column("granted_by")
        batch.drop_column("created_at")
        batch.alter_column(
            "effect",
            type_=_EFFECT,
            existing_type=sa.String(length=16),
            existing_nullable=False,
        )


def downgrade(name: str = "") -> None:
    if not _is_target_bind(name):
        return

    with op.batch_alter_table("uniperm_subject_permission") as batch:
        batch.alter_column(
            "effect",
            type_=sa.String(length=16),
            existing_type=_EFFECT,
            existing_nullable=False,
        )
        batch.add_column(
            sa.Column("granted_by", sa.String(length=128), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
        )

    with op.batch_alter_table("uniperm_subject_role") as batch:
        batch.add_column(
            sa.Column("granted_by", sa.String(length=128), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
        )
        batch.create_foreign_key(
            "fk_uniperm_subject_role_role_id",
            "uniperm_role",
            ["role_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("uniperm_role_permission") as batch:
        batch.alter_column(
            "effect",
            type_=sa.String(length=16),
            existing_type=_EFFECT,
            existing_nullable=False,
        )
        batch.add_column(
            sa.Column("granted_by", sa.String(length=128), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
        )
        batch.create_foreign_key(
            "fk_uniperm_role_permission_role_id",
            "uniperm_role",
            ["role_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("uniperm_role_inherit") as batch:
        batch.create_foreign_key(
            "fk_uniperm_role_inherit_role_id",
            "uniperm_role",
            ["role_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "fk_uniperm_role_inherit_parent_role_id",
            "uniperm_role",
            ["parent_role_id"],
            ["id"],
            ondelete="CASCADE",
        )
