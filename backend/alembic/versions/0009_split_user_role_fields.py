"""Move role-specific fields off users: add is_system_admin; push
expertise_topics/current_workload/reviewer_point onto lab_members.

Revision ID: 0009_split_user_role
Revises: 0008_email_verify
Create Date: 2026-04-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY


revision: str = "0009_split_user_role"
down_revision: Union[str, None] = "0008_email_verify"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # 1. lab_members: add per-membership reviewer fields
    # ------------------------------------------------------------------ #
    op.add_column(
        "lab_members",
        sa.Column("expertise_topics", ARRAY(sa.Text()), nullable=True),
    )
    op.add_column(
        "lab_members",
        sa.Column(
            "current_workload",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column(
        "lab_members",
        sa.Column(
            "reviewer_point",
            sa.Float(),
            server_default=sa.text("0.0"),
            nullable=False,
        ),
    )

    # ------------------------------------------------------------------ #
    # 2. users: add is_system_admin (backfill from role before drop)
    # ------------------------------------------------------------------ #
    op.add_column(
        "users",
        sa.Column(
            "is_system_admin",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    # ------------------------------------------------------------------ #
    # 3. Backfill per-lab reviewer data from the old global user columns
    # ------------------------------------------------------------------ #
    op.execute(
        """
        UPDATE lab_members lm
        SET expertise_topics = u.expertise_topics,
            current_workload = u.current_workload,
            reviewer_point   = u.reviewer_point
        FROM users u
        WHERE lm.user_id = u.user_id
          AND u.role IN ('author', 'reviewer')
        """
    )

    # Mark existing admins on the new flag.
    op.execute(
        "UPDATE users SET is_system_admin = true WHERE role = 'system_admin'"
    )

    # ------------------------------------------------------------------ #
    # 4. Drop old role-based columns/constraints/indexes on users
    # ------------------------------------------------------------------ #
    op.drop_index("idx_users_role", table_name="users")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "role")
    op.drop_column("users", "expertise_topics")
    op.drop_column("users", "current_workload")
    op.drop_column("users", "reviewer_point")


def downgrade() -> None:
    # Re-add the old user columns.
    op.add_column(
        "users",
        sa.Column("reviewer_point", sa.Float(), server_default=sa.text("0.0"), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("current_workload", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("expertise_topics", ARRAY(sa.Text()), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("role", sa.String(20), nullable=True),
    )

    # Re-derive global reviewer data from one lab_members row per user
    # (DISTINCT ON = pick the earliest membership). Lossy if the user is
    # in multiple labs with different values.
    op.execute(
        """
        UPDATE users u
        SET expertise_topics = lm.expertise_topics,
            current_workload = lm.current_workload,
            reviewer_point   = lm.reviewer_point
        FROM (
            SELECT DISTINCT ON (user_id)
                   user_id, expertise_topics, current_workload, reviewer_point
            FROM lab_members
            ORDER BY user_id, joined_at ASC
        ) lm
        WHERE u.user_id = lm.user_id
        """
    )

    # Re-derive role: admins first, directors next, otherwise 'author'.
    op.execute("UPDATE users SET role = 'author' WHERE role IS NULL")
    op.execute(
        "UPDATE users SET role = 'lab_director' WHERE user_id IN (SELECT user_id FROM lab_directors)"
    )
    op.execute("UPDATE users SET role = 'system_admin' WHERE is_system_admin = true")

    op.alter_column("users", "role", nullable=False)
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('author', 'reviewer', 'lab_director', 'system_admin')",
    )
    op.create_index("idx_users_role", "users", ["role"])

    op.drop_column("users", "is_system_admin")

    op.drop_column("lab_members", "reviewer_point")
    op.drop_column("lab_members", "current_workload")
    op.drop_column("lab_members", "expertise_topics")
