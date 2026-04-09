"""Phase 1: Rebuild users (UUID PK, new roles), add labs, lab_members, lab_directors, sessions

Revision ID: 0002_phase1
Revises: 4d6a807db21c
Create Date: 2026-04-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, ARRAY


# revision identifiers, used by Alembic.
revision: str = "0002_phase1"
down_revision: Union[str, None] = "4d6a807db21c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # Ensure pgcrypto extension is available for gen_random_uuid()
    # ------------------------------------------------------------------ #
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # ------------------------------------------------------------------ #
    # Drop old users table (early dev, no production data)
    # ------------------------------------------------------------------ #
    op.drop_index("ix_users_id", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

    # ------------------------------------------------------------------ #
    # 1. users — UUID PK, Single Table Inheritance (D3 class diagram)
    # Roles: author, reviewer, lab_director, system_admin
    # ------------------------------------------------------------------ #
    op.create_table(
        "users",
        sa.Column("user_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_active", sa.DateTime(timezone=True), nullable=True),
        # Reviewer-only
        sa.Column("expertise_topics", ARRAY(sa.Text()), nullable=True),
        sa.Column("current_workload", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("reviewer_point", sa.Float(), server_default=sa.text("0.0"), nullable=False),
        # SystemAdmin-only
        sa.Column("clearance_level", sa.Integer(), nullable=True),
        sa.Column("session_timeout", sa.Integer(), nullable=True),
        sa.Column("ai_service_enabled", sa.Boolean(), nullable=True),
        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # Constraints
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint(
            "role IN ('author', 'reviewer', 'lab_director', 'system_admin')",
            name="ck_users_role",
        ),
    )
    op.create_index("idx_users_email", "users", ["email"])
    op.create_index("idx_users_role", "users", ["role"])

    # ------------------------------------------------------------------ #
    # 2. labs
    # ------------------------------------------------------------------ #
    op.create_table(
        "labs",
        sa.Column("lab_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("name", name="uq_labs_name"),
    )

    # ------------------------------------------------------------------ #
    # 3. lab_members (junction: user <-> lab)
    # ------------------------------------------------------------------ #
    op.create_table(
        "lab_members",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # 4. lab_directors (junction: one director per lab)
    # ------------------------------------------------------------------ #
    op.create_table(
        "lab_directors",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("lab_id", name="uq_lab_directors_lab_id"),
    )

    # ------------------------------------------------------------------ #
    # 5. sessions (D1: 30-min inactivity timeout)
    # ------------------------------------------------------------------ #
    op.create_table(
        "sessions",
        sa.Column("session_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(500), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_time", sa.Integer(), server_default=sa.text("30"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("token", name="uq_sessions_token"),
    )


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("lab_directors")
    op.drop_table("lab_members")
    op.drop_table("labs")
    op.drop_index("idx_users_role", table_name="users")
    op.drop_index("idx_users_email", table_name="users")
    op.drop_table("users")

    # Recreate old users table
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("bilkent_id", sa.String(length=50), nullable=True),
        sa.Column("role", sa.Enum("RESEARCHER", "LAB_COORDINATOR", "ADMIN", name="user_role", native_enum=False), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bilkent_id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_id", "users", ["id"], unique=False)
