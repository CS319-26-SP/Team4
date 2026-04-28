from typing_extensions import Literal

from pydantic import BaseModel, Field, HttpUrl


CommentTag = Literal["CITATION", "CLARITY", "LOGIC", "REFERENCE", "STYLE"]


class SubmissionRequest(BaseModel):
    overleaf_url: HttpUrl
    add_comments: bool = True


class Finding(BaseModel):
    tag: CommentTag
    quote: str = Field(default="", description="Exact text from the section to anchor on")
    message: str
    suggestion: str = ""


class SectionResult(BaseModel):
    file_name: str
    section_title: str
    findings: list[Finding] = Field(default_factory=list)
    failed: bool = False
    fallback_used: bool = False


class ReferenceCheck(BaseModel):
    citation_key: str
    raw_entry: str
    status: Literal["valid", "invalid", "unverified"]
    reason: str = ""
    matched_doi: str | None = None


class ReviewResult(BaseModel):
    files_processed: int = 0
    sections_processed: int = 0
    sections_failed: int = 0
    comments_posted: int = 0
    comments_failed: int = 0
    findings: list[Finding] = Field(default_factory=list)
    reference_checks: list[ReferenceCheck] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    message: str
