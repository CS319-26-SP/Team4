import uuid
from datetime import datetime

from pydantic import BaseModel


class BadgeDefinition(BaseModel):
    badge_id: uuid.UUID
    name: str
    description: str | None
    icon: str | None
    criteria: dict | None


class BadgeHolder(BaseModel):
    user_id: uuid.UUID
    display_name: str


class LeaderboardEntry(BaseModel):
    badge: BadgeDefinition
    holders: list[BadgeHolder]
    metric_value: str


class LabLeaderboard(BaseModel):
    lab_id: uuid.UUID
    lab_name: str
    period_start: datetime  # start of the 3-month rolling window (UTC)
    entries: list[LeaderboardEntry]


class EarnedBadge(BaseModel):
    badge_id: uuid.UUID
    name: str
    description: str | None
    icon: str | None
    lab_id: uuid.UUID
    lab_name: str
    awarded_at: datetime


class UserBadgesResponse(BaseModel):
    user_id: uuid.UUID
    badges: list[EarnedBadge]


class BadgeRefreshResponse(BaseModel):
    lab_id: uuid.UUID
    awarded: int
    revoked: int
