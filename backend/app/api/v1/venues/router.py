from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from uuid import UUID
from typing import Optional

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.venue import Venue

router = APIRouter()


class VenueOut(BaseModel):
    venue_id: UUID
    name: str
    type: Optional[str] = None
    deadline: Optional[str] = None
    is_ai_recommended: bool = False

    class Config:
        from_attributes = True


@router.get("", response_model=list[VenueOut])
async def list_venues(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """List all available venues for paper submission."""
    result = await db.execute(select(Venue).order_by(Venue.name))
    return result.scalars().all()
