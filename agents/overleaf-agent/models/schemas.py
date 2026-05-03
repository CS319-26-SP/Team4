from typing import Generic, TypeVar
from typing_extensions import Literal
from pydantic import BaseModel, Field, HttpUrl, field_validator


T = TypeVar("T")

EffortLevel = Literal["low", "medium", "high"]
AIProviderName = Literal["gemini", "ollama"]


class AISettings(BaseModel):
    provider: AIProviderName = "gemini"
    api_key: str | None = None
    endpoint_url: str | None = None
    model_name: str = Field(min_length=1, max_length=255)
    effort: EffortLevel = "medium"
    additional_system_instructions: str | None = None


class SubmissionRequest(BaseModel):
    overleaf_url: HttpUrl
    add_comments: bool = False
    advanced_comments: bool = False
    ai_settings: AISettings | None = None


class ReviewFinding(BaseModel):
    target_text: str = Field(default="", description="4-8 word verbatim substring used to locate the comment anchor")
    comment_type: Literal["reference", "logic", "grammar", "structure"] = "logic"
    comment_body: str = Field(default="", description="Issue description injected into Overleaf")
    suggestion: str = Field(default="", description="Concrete fix: 'original text' → 'replacement' (reason)")
    internal_reasoning: str = Field(default="", description="Internal reasoning, not injected into Overleaf")
    file_name: str = Field(default="main.tex", description="Source file this finding belongs to")


class AuthorInfo(BaseModel):
    name: str
    email: str = ""


class DocumentMetadata(BaseModel):
    title: str | None = None
    authors: list[AuthorInfo] = Field(default_factory=list)
    abstract: str | None = None


class QuickMetadataRequest(BaseModel):
    overleaf_url: str


class QuickMetadataResponse(BaseModel):
    title: str | None = None
    authors: list[AuthorInfo] = Field(default_factory=list)
    abstract: str | None = None
    subject_area: str | None = None


class ReferenceFinding(BaseModel):
    raw_entry: str
    citation_key: str | None = None
    extracted_title: str | None = None
    matched_title: str | None = None
    matched_doi: str | None = None
    matched_url: str | None = None
    status: Literal["verified", "hallucinated", "unverified"] = "hallucinated"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str | None = None


class ReviewResult(BaseModel):
    file_name: str = "main.tex"
    start_line: int = Field(default=1, ge=1)
    overall_score: int = Field(default=0, ge=0, le=100)
    major_issues: list[str] = Field(default_factory=list)
    typos: list[str] = Field(default_factory=list)
    findings: list[ReviewFinding] = Field(default_factory=list)
    document_metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    reference_findings: list[ReferenceFinding] = Field(default_factory=list)


class SubmissionAcceptedData(BaseModel):
    submission_id: str


class SubmissionStatusData(BaseModel):
    submission_id: str
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
    result: ReviewResult | None = None
    error: str | None = None


class SuccessResponse(BaseModel, Generic[T]):
    status: Literal["success"] = "success"
    data: T


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    message: str


# ── Pipeline v2 types (used by services/pipeline.py) ────────────────────────

CommentTag = Literal["CITATION", "CLARITY", "LOGIC", "REFERENCE", "STYLE"]


class Finding(BaseModel):
    tag: CommentTag
    quote: str = Field(default="")
    message: str
    suggestion: str = ""


class ReferenceCheck(BaseModel):
    citation_key: str
    raw_entry: str
    status: Literal["valid", "invalid", "unverified"]
    reason: str = ""
    matched_doi: str | None = None


class PipelineResult(BaseModel):
    files_processed: int = 0
    sections_processed: int = 0
    sections_failed: int = 0
    comments_posted: int = 0
    comments_failed: int = 0
    findings: list[Finding] = Field(default_factory=list)
    reference_checks: list[ReferenceCheck] = Field(default_factory=list)


# ── Empirical standards check types ─────────────────────────────────────────

class EmpiricalCheckItem(BaseModel):
    id: str = Field(default="", description="Short criterion ID, e.g. E1, ER3")
    criterion: str
    status: Literal["PASS", "FAIL", "UNCERTAIN"]
    evidence: str = Field(default="", description="Specific evidence from the paper supporting the status")
    severity: Literal["Essential", "Desirable"]


class EmpiricalCheckResult(BaseModel):
    standard_source: str = Field(description="Markdown filename, e.g. EngineeringResearch.md")
    standard_name: str = Field(description="Human-readable name, e.g. Engineering Research")
    checks: list[EmpiricalCheckItem] = Field(default_factory=list)


class EmpiricalCheckRequest(BaseModel):
    overleaf_url: str


# ── Venue compliance check types ─────────────────────────────────────────────

AnonymizationLevel = Literal["double-blind", "single-blind", "unknown"]


class VenueRules(BaseModel):
    venue: str = ""
    max_pages_main: int | None = None
    max_pages_references: int | None = None
    anonymization: AnonymizationLevel = "unknown"
    template_required: str | None = None
    mandatory_sections: list[str] = Field(default_factory=list)
    is_requirements_page: bool | None = None
    evidence: str | None = None

    @field_validator("anonymization", mode="before")
    @classmethod
    def _normalize_anonymization(cls, value: object) -> AnonymizationLevel:
        if value is None:
            return "unknown"
        normalized = str(value).strip().lower()
        if "double" in normalized:
            return "double-blind"
        if "single" in normalized:
            return "single-blind"
        return "unknown"


class VenueComplianceIssue(BaseModel):
    field: str
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    message: str
    severity: Literal["Critical", "Warning", "Info"] = "Warning"


class VenueComplianceResult(BaseModel):
    venue_rules: VenueRules
    issues: list[VenueComplianceIssue]
    desk_rejection_risk: bool
    summary: str


class VenueComplianceRequest(BaseModel):
    url: str
    paper: dict = Field(default_factory=dict)


class VenueOption(BaseModel):
    venue_id: str
    name: str
    type: str | None = None
    link: str | None = None


class VenueRecommendRequest(BaseModel):
    title: str | None = None
    abstract: str | None = None
    subject_area: str | None = None
    keywords: list[str] = Field(default_factory=list)
    venues: list[VenueOption] = Field(default_factory=list)


class VenueRecommendation(BaseModel):
    venue_id: str
    name: str
    reason: str


class VenueRecommendResponse(BaseModel):
    recommendations: list[VenueRecommendation]
