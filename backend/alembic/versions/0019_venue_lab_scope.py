"""Scope venues to a lab

Revision ID: 0019
Revises: 0018
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing = {
        row[0]
        for row in conn.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='venues'"
            )
        )
    }
    if "lab_id" not in existing:
        op.add_column(
            "venues",
            sa.Column("lab_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            "fk_venues_lab",
            "venues",
            "labs",
            ["lab_id"],
            ["lab_id"],
            ondelete="CASCADE",
        )

    # Backfill venue.lab_id by joining to the most recent matching VenueRequest
    # (matched on name + status='approved'). VenueRequest is the only place
    # that historically tied a venue to a lab.
    conn.execute(
        sa.text(
            """
            UPDATE venues v
            SET lab_id = sub.lab_id
            FROM (
                SELECT DISTINCT ON (name) name, lab_id
                FROM venue_requests
                WHERE status = 'approved'
                ORDER BY name, request_id DESC
            ) sub
            WHERE v.lab_id IS NULL AND v.name = sub.name
            """
        )
    )


def downgrade() -> None:
    op.drop_constraint("fk_venues_lab", "venues", type_="foreignkey")
    op.drop_column("venues", "lab_id")
