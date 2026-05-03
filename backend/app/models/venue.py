import uuid

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Venue(Base):
    """ORM model representing a publication venue (conference, journal, workshop).

    A venue is always scoped to a single lab via ``lab_id`` so members only
    see venues their own lab maintains; legacy rows may have a ``NULL``
    ``lab_id``. ``link`` typically points at the venue's home page and
    ``requirements_link`` at its formatting/submission guidelines. The
    ``is_ai_recommended`` flag marks venues surfaced by the AI venue
    recommender so the UI can badge them differently.
    """

    __tablename__ = "venues"

    venue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    link: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    requirements_link: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    is_ai_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    # Each venue belongs to a single lab; users only see venues attached to
    # the lab they have selected as active. Legacy rows may be NULL.
    lab_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=True
    )
