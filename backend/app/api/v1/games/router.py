from datetime import datetime, timezone, date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.game_score import GameScore
from app.models.user import User

router = APIRouter()


# ── Schemas ────────────────────────────────────────────────────────────────

class ScoreSubmit(BaseModel):
    game_type: str          # "quiz" | "wordle"
    score: int = 0
    correct: int = 0
    total: int = 0
    best_streak: int = 0
    won: int = 0
    extra: Optional[dict] = None


class ScoreOut(BaseModel):
    score_id: UUID
    game_type: str
    score: int
    correct: int
    total: int
    best_streak: int
    won: int
    played_at: datetime

    class Config:
        from_attributes = True


class LeaderboardEntry(BaseModel):
    rank: int
    user_name: str
    score: int
    correct: int
    total: int
    best_streak: int
    played_at: datetime


class TodayStatus(BaseModel):
    quiz_played: bool
    wordle_played: bool
    quiz_score: Optional[int] = None
    wordle_won: Optional[bool] = None


# ── Helpers ────────────────────────────────────────────────────────────────

def _today_start() -> datetime:
    """Return the UTC datetime for the start of the current calendar day (midnight UTC).

    Used as the lower-bound timestamp when checking whether a user has already
    played a game today, enforcing the one-play-per-game-type-per-day rule.

    Returns:
        A timezone-aware ``datetime`` set to 00:00:00 UTC of today's date.
    """
    today = date.today()
    return datetime(today.year, today.month, today.day, tzinfo=timezone.utc)


async def _played_today(db: AsyncSession, user_id: UUID, game_type: str) -> Optional[GameScore]:
    """Fetch the most recent ``GameScore`` row the user submitted today for a given game type.

    Queries the ``game_scores`` table filtered by ``user_id``, ``game_type``, and
    ``played_at >= _today_start()``.  Returns ``None`` when no play is found,
    which signals that the user is still eligible to submit a score today.

    Args:
        db: An active async SQLAlchemy session.
        user_id: The UUID of the player to check.
        game_type: The game identifier — either ``"quiz"`` or ``"wordle"``.

    Returns:
        The latest ``GameScore`` instance recorded today, or ``None`` if the
        user has not yet played this game type today.
    """
    result = await db.execute(
        select(GameScore)
        .where(
            and_(
                GameScore.user_id == user_id,
                GameScore.game_type == game_type,
                GameScore.played_at >= _today_start(),
            )
        )
        .order_by(GameScore.played_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.get("/today", response_model=TodayStatus)
async def today_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return which daily games the authenticated user has already completed today.

    Checks both ``"quiz"`` and ``"wordle"`` game types and surfaces the score /
    outcome of any game already played so the frontend can disable the play
    button and show the user's result for that day.

    Args:
        current_user: The JWT-authenticated user making the request.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        A ``TodayStatus`` payload with ``quiz_played``, ``wordle_played``,
        ``quiz_score`` (int or ``None``), and ``wordle_won`` (bool or ``None``).
    """
    quiz = await _played_today(db, current_user.user_id, "quiz")
    wordle = await _played_today(db, current_user.user_id, "wordle")
    return TodayStatus(
        quiz_played=quiz is not None,
        wordle_played=wordle is not None,
        quiz_score=quiz.score if quiz else None,
        wordle_won=bool(wordle.won) if wordle else None,
    )


@router.post("/scores", response_model=ScoreOut)
async def submit_score(
    payload: ScoreSubmit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Persist a completed game result for the authenticated user.

    Enforces the one-play-per-game-type-per-day rule: if the user has already
    submitted a score for the requested ``game_type`` since midnight UTC, a
    ``409 Conflict`` is raised.  Only ``"quiz"`` and ``"wordle"`` are accepted
    as valid game types.

    Args:
        payload: The submitted game result including ``game_type``, ``score``,
            ``correct``, ``total``, ``best_streak``, ``won``, and optional
            ``extra`` metadata.
        current_user: The JWT-authenticated user making the request.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        The persisted ``ScoreOut`` record including the generated ``score_id``
        and ``played_at`` timestamp.

    Raises:
        HTTPException: 400 if ``game_type`` is not ``"quiz"`` or ``"wordle"``.
        HTTPException: 409 if the user has already played this game today.
    """
    if payload.game_type not in ("quiz", "wordle"):
        raise HTTPException(status_code=400, detail="Invalid game_type. Use 'quiz' or 'wordle'.")

    existing = await _played_today(db, current_user.user_id, payload.game_type)
    if existing:
        raise HTTPException(status_code=409, detail="Already played today. Come back tomorrow!")

    entry = GameScore(
        user_id=current_user.user_id,
        game_type=payload.game_type,
        score=payload.score,
        correct=payload.correct,
        total=payload.total,
        best_streak=payload.best_streak,
        won=payload.won,
        extra=payload.extra,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


@router.get("/leaderboard", response_model=list[LeaderboardEntry])
async def leaderboard(
    game_type: str = "quiz",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the top-10 all-time high scores for a given game type.

    Scores are ordered descending by ``score`` and joined with the ``users``
    table to supply display names.  Accessible to any authenticated user.

    Args:
        game_type: The game to rank — either ``"quiz"`` (default) or
            ``"wordle"``.
        current_user: The JWT-authenticated user making the request.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        A list of up to 10 ``LeaderboardEntry`` objects, each containing
        ``rank``, ``user_name``, ``score``, ``correct``, ``total``,
        ``best_streak``, and ``played_at``.

    Raises:
        HTTPException: 400 if ``game_type`` is not ``"quiz"`` or ``"wordle"``.
    """
    if game_type not in ("quiz", "wordle"):
        raise HTTPException(status_code=400, detail="Invalid game_type.")

    rows = await db.execute(
        select(GameScore, User.full_name)
        .join(User, User.user_id == GameScore.user_id)
        .where(GameScore.game_type == game_type)
        .order_by(GameScore.score.desc())
        .limit(10)
    )
    entries = rows.all()
    return [
        LeaderboardEntry(
            rank=i + 1,
            user_name=name or "Anonymous",
            score=gs.score,
            correct=gs.correct,
            total=gs.total,
            best_streak=gs.best_streak,
            played_at=gs.played_at,
        )
        for i, (gs, name) in enumerate(entries)
    ]


@router.get("/my-scores", response_model=list[ScoreOut])
async def my_scores(
    game_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the authenticated user's most recent game scores.

    Retrieves up to 10 scores ordered by ``played_at`` descending.  An
    optional ``game_type`` query parameter filters the results to a single
    game (e.g. ``?game_type=wordle``).

    Args:
        game_type: Optional filter — ``"quiz"``, ``"wordle"``, or omitted to
            return scores for all game types.
        current_user: The JWT-authenticated user making the request.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        A list of up to 10 ``ScoreOut`` objects for the current user.
    """
    q = select(GameScore).where(GameScore.user_id == current_user.user_id)
    if game_type:
        q = q.where(GameScore.game_type == game_type)
    q = q.order_by(GameScore.played_at.desc()).limit(10)
    result = await db.execute(q)
    return result.scalars().all()
