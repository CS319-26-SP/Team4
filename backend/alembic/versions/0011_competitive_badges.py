"""Competitive leaderboard badges: add lab_id to user_badges, seed badge definitions.

Merges the two 0010 branches (game_scores and venue_requests).

Revision ID: 0011_competitive_badges
Revises: 0010_game_scores, 0010_venue_requests
Create Date: 2026-04-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0011_competitive_badges"
down_revision: Union[str, Sequence[str], None] = ("0010_game_scores", "0010_venue_requests")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Fixed UUIDs so the seed is idempotent across environments
_PAPER_MILL_ID     = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
_GOLDEN_RATIO_ID   = "b2c3d4e5-f6a7-8901-bcde-f12345678901"
_THE_SAGE_ID       = "c3d4e5f6-a7b8-9012-cdef-123456789012"
_THE_GRIND_ID      = "d4e5f6a7-b8c9-0123-defa-234567890123"
_THE_ATLAS_ID      = "e5f6a7b8-c9d0-1234-efab-345678901234"


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Rebuild user_badges with lab_id in the composite primary key.
    #    The old table is empty in any dev environment (badges were never
    #    awarded via DB), so a drop-and-recreate is safe.
    # ------------------------------------------------------------------
    op.drop_table("user_badges")
    op.create_table(
        "user_badges",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "badge_id",
            UUID(as_uuid=True),
            sa.ForeignKey("badges.badge_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lab_id",
            UUID(as_uuid=True),
            sa.ForeignKey("labs.lab_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "awarded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("user_id", "badge_id", "lab_id"),
    )
    op.create_index("idx_user_badges_user", "user_badges", ["user_id"])
    op.create_index("idx_user_badges_lab", "user_badges", ["lab_id"])

    # ------------------------------------------------------------------
    # 2. Seed the five competitive badge definitions.
    # ------------------------------------------------------------------
    badges_table = sa.table(
        "badges",
        sa.column("badge_id", UUID()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("criteria", JSONB()),
    )
    op.bulk_insert(
        badges_table,
        [
            {
                "badge_id": _PAPER_MILL_ID,
                "name": "The Paper Mill",
                "description": (
                    "Submitted more papers this month than anyone else in the lab. "
                    "Productivity unlocked."
                ),
                "icon": "📄",
                "criteria": {"type": "monthly_top_submitter", "role": "author"},
            },
            {
                "badge_id": _GOLDEN_RATIO_ID,
                "name": "The Golden Ratio",
                "description": (
                    "Highest paper acceptance rate in the lab (min. 3 submitted). "
                    "Journals have your address memorized."
                ),
                "icon": "✨",
                "criteria": {
                    "type": "highest_acceptance_rate",
                    "role": "author",
                    "min_papers": 3,
                },
            },
            {
                "badge_id": _THE_SAGE_ID,
                "name": "The Sage",
                "description": (
                    "Highest average reviewer-evaluation score from authors "
                    "(min. 2 evaluations). Your reviews actually help."
                ),
                "icon": "🦉",
                "criteria": {
                    "type": "highest_evaluation_score",
                    "role": "reviewer",
                    "min_evaluations": 2,
                },
            },
            {
                "badge_id": _THE_GRIND_ID,
                "name": "The Grind",
                "description": (
                    "Submitted the most reviews this month. "
                    "Reviews don't submit themselves — good thing you do."
                ),
                "icon": "⚡",
                "criteria": {"type": "monthly_top_reviewer", "role": "reviewer"},
            },
            {
                "badge_id": _THE_ATLAS_ID,
                "name": "The Atlas",
                "description": (
                    "Carrying the highest active assignment workload in the lab. "
                    "The lab runs on your shoulders."
                ),
                "icon": "🌍",
                "criteria": {"type": "highest_workload", "role": "reviewer"},
            },
        ],
    )


def downgrade() -> None:
    # Remove seeded badge definitions
    op.execute(
        f"DELETE FROM badges WHERE badge_id IN ("
        f"'{_PAPER_MILL_ID}', '{_GOLDEN_RATIO_ID}', '{_THE_SAGE_ID}', "
        f"'{_THE_GRIND_ID}', '{_THE_ATLAS_ID}')"
    )

    # Restore user_badges without lab_id
    op.drop_index("idx_user_badges_lab", table_name="user_badges")
    op.drop_index("idx_user_badges_user", table_name="user_badges")
    op.drop_table("user_badges")
    op.create_table(
        "user_badges",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "badge_id",
            UUID(as_uuid=True),
            sa.ForeignKey("badges.badge_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "awarded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
