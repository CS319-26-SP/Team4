import uuid

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PaperType(Base):
    """ORM model defining a category of paper supported by the platform.

    ``PaperType`` rows back the dropdown shown on the submission form
    (e.g. "conference", "journal", "workshop"). The optional
    ``checklist_template`` JSONB column holds a structured checklist that
    reviewers must complete for papers of this type — leaving it ``None``
    indicates no type-specific checklist applies.
    """

    __tablename__ = "paper_types"

    type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    checklist_template: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
