import uuid
from datetime import datetime

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Competitive badge (live-computed, no DB write)
# ---------------------------------------------------------------------------
class CompetitiveBadge(BaseModel):
    name: str
    icon: str | None
    description: str | None


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------
class DashboardStats(BaseModel):
    total_papers_authored: int = 0
    total_papers_reviewed: int = 0
    avg_review_score: float = 0.0
    total_reviews_completed: int = 0
    reviewer_points: float = 0.0
    pending_assignments: int = 0
    papers_in_review: int = 0
    accepted_papers: int = 0
    rejected_papers: int = 0


# ---------------------------------------------------------------------------
# Recent activity
# ---------------------------------------------------------------------------
class ActivityItem(BaseModel):
    type: str  # submission | review | assignment | status_change
    title: str
    timestamp: datetime | None
    details: str


# ---------------------------------------------------------------------------
# Paper row for the papers table
# ---------------------------------------------------------------------------
class PaperRow(BaseModel):
    paper_id: uuid.UUID
    title: str
    status: str
    created_at: datetime | None
    submitted_at: datetime | None
    role: str  # author | reviewer
    version: str | None = None
    co_author_count: int = 0
    overleaf_link: str | None = None
    assignment_id: uuid.UUID | None = None
    assignment_status: str | None = None  # pending | in_progress | completed | declined
    deadline: datetime | None = None
    extension_requested: bool = False
    extension_approved: bool | None = None
    extension_days: int | None = None
    extension_reason: str | None = None
    is_force_assigned: bool = False
    completed_review_count: int = 0
    unevaluated_review_count: int = 0
    author_name: str | None = None
    venue_id: uuid.UUID | None = None
    feedback_file_name: str | None = None
    all_reviews_done: bool = False  # author-only: every accepted assignment has a submitted review
    short_description: str | None = None
    subject_area: str | None = None
    keywords: list[str] | None = None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Admin / Lab-director aggregate stats
# ---------------------------------------------------------------------------
class AdminStats(BaseModel):
    total_users: int = 0
    total_papers: int = 0
    total_labs: int = 0
    total_reviews: int = 0
    active_assignments: int = 0
    avg_system_score: float = 0.0


class LabStats(BaseModel):
    lab_name: str = ""
    lab_member_count: int = 0
    lab_papers: int = 0
    lab_reviews: int = 0
    lab_avg_score: float = 0.0


# ---------------------------------------------------------------------------
# Top-level response
# ---------------------------------------------------------------------------
class DashboardResponse(BaseModel):
    stats: DashboardStats
    badges: list[CompetitiveBadge]
    recent_activities: list[ActivityItem]
    papers: list[PaperRow]
    admin_stats: AdminStats | None = None
    lab_stats: LabStats | None = None
    member_type: str = "member"  # "member" or "guest" for the active lab
