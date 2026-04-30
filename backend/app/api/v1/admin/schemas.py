import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int


class LabRequestResponse(BaseModel):
    request_id: uuid.UUID
    email: str
    full_name: str
    title: str | None = None
    university: str | None = None
    department: str | None = None
    lab_name: str
    research_area: str | None = None
    team_size: str | None = None
    website: str | None = None
    notes: str | None = None
    status: str
    decline_reason: str | None = None
    created_at: datetime
    decided_at: datetime | None = None

    model_config = {"from_attributes": True}


class DeclineRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class MessageResponse(BaseModel):
    detail: str


class LabSummaryResponse(BaseModel):
    lab_id: uuid.UUID
    name: str
    created_at: datetime
    director_name: str | None = None
    director_email: str | None = None
    member_count: int
    paper_count: int
