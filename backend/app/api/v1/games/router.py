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
    today = date.today()
    return datetime(today.year, today.month, today.day, tzinfo=timezone.utc)


async def _played_today(db: AsyncSession, user_id: UUID, game_type: str) -> Optional[GameScore]:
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
    """Check which games the user has already played today."""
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
    """Save a game result. Enforces one submission per game type per day."""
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
    """Top 10 all-time scores for a game type."""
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
    """Last 10 scores for the current user."""
    q = select(GameScore).where(GameScore.user_id == current_user.user_id)
    if game_type:
        q = q.where(GameScore.game_type == game_type)
    q = q.order_by(GameScore.played_at.desc()).limit(10)
    result = await db.execute(q)
    return result.scalars().all()
