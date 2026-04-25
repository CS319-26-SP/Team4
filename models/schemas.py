# This file defines the Pydantic data models used for API requests, 
# internal data passing, and API responses. This ensures type safety 
# and automatic validation of data flowing through the application.

from typing import Generic, TypeVar
from typing_extensions import Literal
from pydantic import BaseModel, Field, HttpUrl


T = TypeVar("T")


# Request model for creating a new document review.
# 'overleaf_url': The URL of the Overleaf project to be reviewed.
# 'add_comments': Flag to determine if findings should be posted as comments in Overleaf.
# 'advanced_comments': Flag for enhanced commenting logic.
class SubmissionRequest(BaseModel):
    overleaf_url: HttpUrl
    add_comments: bool = False
    advanced_comments: bool = False


# Represents a specific issue found by the AI in the document.
# 'issue': Description of the problem.
# 'suggestion': Actionable fix for the issue.
# 'severity': Level of importance (critical, major, minor, suggestion).
# 'anchor_text': Verbatim text from the document used to locate the issue in the editor.
# 'section_name': The name of the LaTeX section where the issue was found.
# 'target_file': The filename (.tex) containing the issue.
# 'line_hint': 1-based line number for localization.
class ReviewFinding(BaseModel):
    issue: str
    suggestion: str
    severity: Literal["critical", "major", "minor", "suggestion"] = "minor"
    anchor_text: str = Field(default="", description="Exact or near-exact text used to locate the issue")
    section_name: str | None = None
    target_file: str | None = None
    line_hint: int | None = Field(
        default=None,
        ge=1,
        description="1-based line number within the reviewed chunk, if the model can identify one",
    )


# Metadata extracted from the LaTeX document (e.g., title, authors, abstract).
class DocumentMetadata(BaseModel):
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    abstract: str | None = None


# Represents a finding related to a bibliography entry.
# Used to track if a reference is verified, uncertain, or potentially hallucinated.
class ReferenceFinding(BaseModel):
    raw_entry: str
    citation_key: str | None = None
    extracted_title: str | None = None
    matched_title: str | None = None
    matched_doi: str | None = None
    matched_url: str | None = None
    status: Literal["verified", "uncertain", "hallucinated"] = "uncertain"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str | None = None


# The final result of the AI review process for a document.
# 'overall_score': A numerical score (0-100) reflecting document quality.
# 'major_issues': A list of high-level structural or logical problems.
# 'typos': A list of spelling/grammar errors.
# 'findings': A list of detailed ReviewFinding objects.
# 'document_metadata': Metadata about the paper.
# 'reference_findings': Results of the bibliography verification.
class ReviewResult(BaseModel):
    file_name: str = "main.tex"
    start_line: int = Field(default=1, ge=1)
    overall_score: int = Field(..., ge=0, le=100)
    major_issues: list[str] = Field(default_factory=list)
    typos: list[str] = Field(default_factory=list)
    findings: list[ReviewFinding] = Field(default_factory=list)
    document_metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    reference_findings: list[ReferenceFinding] = Field(default_factory=list)


# Response model confirming that a submission was accepted for processing.
class SubmissionAcceptedData(BaseModel):
    submission_id: str


# Model for providing the current status of a background review job.
class SubmissionStatusData(BaseModel):
    submission_id: str
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
    result: ReviewResult | None = None
    error: str | None = None


# Generic wrapper for successful API responses.
class SuccessResponse(BaseModel, Generic[T]):
    status: Literal["success"] = "success"
    data: T


# Standard model for returning error messages to the client.
class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    message: str
