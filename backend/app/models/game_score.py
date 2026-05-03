import uuid

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GameScore(Base):
    """ORM model recording a single play-through of a mini-game by a user.

    Each row captures the result of one quiz or wordle session
    (``game_type`` is "quiz" or "wordle"). Business rules in the games
    service enforce one play per game type per user per day, so this table
    doubles as both a leaderboard source and a daily-attempt ledger. The
    optional ``extra`` JSONB column carries game-specific metadata
    (e.g. wordle guess history) without expanding the schema.
    """

    __tablename__ = "game_scores"

    score_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    game_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "quiz" | "wordle"
    score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    best_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    won: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=won, 0=lost
    extra: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    played_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
