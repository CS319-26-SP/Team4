import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ReviewerBrief(BaseModel):
    """A single reviewer assignment row embedded in LabPaperOut."""

    reviewer_id: uuid.UUID
    reviewer_name: str | None = None
    status: str  # pending_acceptance | in_review | review_done | declined | extension_requested
    deadline: datetime | None = None
    assignment_id: uuid.UUID | None = None
    extension_days: int | None = None
    extension_reason: str | None = None
    is_force_assigned: bool = False
    decline_reason: str | None = None
    decline_comments: str | None = None
    paper_version: str | None = None  # which submission round this assignment belongs to
    review_submitted_at: datetime | None = None
    assigned_at: datetime | None = None  # Assignment.created_at — when reviewer was invited
    # Average evaluation score (1–5) the author gave the reviewer via the
    # Evaluate Reviewer flow. None until the author has evaluated.
    evaluation_score: float | None = None


class LabPaperOut(BaseModel):
    """GET /labs/current/papers — paper row enriched with assignment state."""

    paper_id: uuid.UUID
    title: str
    status: str           # raw Paper.status
    display_status: str   # derived from assignment state for the coordinator view
    version: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime
    reviewer_name: str | None = None   # primary reviewer (first active); kept for compat
    reviewer_id: uuid.UUID | None = None
    decline_info: str | None = None   # e.g. "Jane Doe: conflicting interests"
    extension_days: int | None = None
    extension_reason: str | None = None
    assignment_id: uuid.UUID | None = None
    reviewers: list[ReviewerBrief] = []  # all assigned reviewers with individual statuses
    overleaf_link: str | None = None
    author_name: str | None = None
    uploader_id: uuid.UUID | None = None  # author_ids[0] — kept for compat
    author_ids: list[uuid.UUID] = []     # all system-user authors — excluded from reviewer list
    venue_id: uuid.UUID | None = None
    venue_name: str | None = None
    feedback_file_name: str | None = None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Lab / member shapes
# ---------------------------------------------------------------------------
class DirectorBrief(BaseModel):
    """Summary of a lab's director, embedded in LabResponse."""

    user_id: uuid.UUID
    full_name: str | None = None
    email: str


class LabResponse(BaseModel):
    """GET /labs/current — overview of the active lab."""

    lab_id: uuid.UUID
    name: str
    created_at: datetime
    member_count: int
    director: DirectorBrief | None = None
    university: str | None = None
    department: str | None = None
    research_area: str | None = None
    website: str | None = None


class LabInfoUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    university: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=255)
    research_area: str | None = Field(default=None, max_length=255)
    website: str | None = Field(default=None, max_length=255)


class LabMemberResponse(BaseModel):
    """A single row in GET /labs/current/members."""

    user_id: uuid.UUID
    full_name: str | None = None
    email: str
    is_director: bool
    joined_at: datetime
    current_workload: int = 0
    member_type: str = "member"
    published_papers_count: int = 0


class LabMembersList(BaseModel):
    """Envelope for GET /labs/current/members."""

    members: list[LabMemberResponse] = []


class UpdateMemberTypeRequest(BaseModel):
    member_type: str = Field(pattern="^(member|guest)$")


class LabSettingsResponse(BaseModel):
    max_review_count: int


class LabSettingsUpdate(BaseModel):
    max_review_count: int = Field(ge=1, le=50)


class LabAISettingsResponse(BaseModel):
    provider: str
    model_name: str
    endpoint_url: str | None = None
    effort: str
    has_api_key: bool = False
    additional_system_instructions: str | None = None


class LabAISettingsUpdate(BaseModel):
    provider: str = Field(pattern="^(gemini|ollama)$")
    model_name: str = Field(min_length=1, max_length=255)
    endpoint_url: str | None = None
    effort: str = Field(pattern="^(low|medium|high)$")
    api_key: str | None = None
    additional_system_instructions: str | None = None


class LabAISettingsTest(BaseModel):
    provider: str = Field(pattern="^(gemini|ollama)$")
    model_name: str = Field(min_length=1, max_length=255)
    endpoint_url: str | None = None
    effort: str = Field(pattern="^(low|medium|high)$")
    api_key: str | None = None
    additional_system_instructions: str | None = None


class LabAIReviewSubmissionRequest(BaseModel):
    overleaf_url: str = Field(min_length=1, max_length=2048)
    add_comments: bool = True
    advanced_comments: bool = False


class LabStatsResponse(BaseModel):
    """GET /labs/current/stats — dashboard counters."""

    member_count: int
    pending_reviews: int
    total_papers: int
    active_invitations: int
    on_time_reviews: int = 0


# ---------------------------------------------------------------------------
# Lab switching — author can navigate between labs
# ---------------------------------------------------------------------------
class MyLabResponse(BaseModel):
    """Single entry in GET /labs/my-labs — used by the lab switcher."""

    lab_id: uuid.UUID
    name: str
    is_director: bool
    joined_at: datetime
    member_type: str = "member"


class MyLabsList(BaseModel):
    """Envelope for GET /labs/my-labs."""

    labs: list[MyLabResponse] = []


class MemberDirectoryEntry(BaseModel):
    """Minimal member info visible to all lab members (for co-author picker)."""

    user_id: uuid.UUID
    full_name: str | None = None
    email: str
    member_type: str = "member"
    is_director: bool = False


class MemberDirectory(BaseModel):
    members: list[MemberDirectoryEntry] = []


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
class InvitationResponse(BaseModel):
    """Single invitation, as returned by list and create endpoints."""

    id: uuid.UUID
    code: str
    token: str
    invite_url: str
    created_at: datetime
    expires_at: datetime | None = None
    max_uses: int | None = None
    uses_count: int
    revoked: bool
    is_usable: bool
    member_type: str = "member"


class InvitationsList(BaseModel):
    """Envelope for GET /labs/current/invitations."""

    invitations: list[InvitationResponse] = []


class InvitationCreateRequest(BaseModel):
    """Body for POST /labs/current/invitations. Both fields are optional:
    null max_uses = unlimited, null expires_in_days = never expires."""

    max_uses: int | None = Field(default=None, ge=1, le=10_000)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    member_type: str = Field(default="member", pattern="^(member|guest)$")


# ---------------------------------------------------------------------------
# Join endpoints
# ---------------------------------------------------------------------------
class InvitationPreviewResponse(BaseModel):
    """GET /labs/invitations/preview — shown on the public landing page."""

    lab_name: str
    director_name: str | None = None
    is_usable: bool
    member_type: str = "member"


class JoinByCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class JoinByTokenRequest(BaseModel):
    token: str = Field(min_length=1, max_length=128)


class JoinResponse(BaseModel):
    """Returned after a successful join."""

    lab_id: uuid.UUID
    lab_name: str
    joined_at: datetime


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
class PaperStatusCount(BaseModel):
    status: str
    count: int


class ReviewerPointsEntry(BaseModel):
    user_id: uuid.UUID
    name: str
    reviewer_point: float
    reviews_completed: int


class LabChartsResponse(BaseModel):
    paper_status: list[PaperStatusCount]
    reviewer_points: list[ReviewerPointsEntry]


class EvaluationTrendPoint(BaseModel):
    month: str  # "YYYY-MM"
    avg_score: float


class ReviewActivityPoint(BaseModel):
    month: str
    count: int


class MemberChartsResponse(BaseModel):
    evaluation_trend: list[EvaluationTrendPoint]
    review_activity: list[ReviewActivityPoint]
