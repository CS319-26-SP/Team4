import asyncio
import re
import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from models.schemas import (
    QuickMetadataRequest,
    QuickMetadataResponse,
    ReviewFinding,
    ReviewResult,
    SubmissionRequest,
)
from services.ai_reviewer import generate_review_for_files
from services.dedup import cache_finding, is_duplicate_finding
from services.editor import add_inline_comments
from services.job_manager import job_manager
from services.latex_processor import extract_document_metadata, extract_keywords
from services.paper_info import save_paper_info
from services.scraper import scrape_overleaf
from services import overleaf


router = APIRouter()


def _project_id_from_url(url: str) -> str:
    match = re.search(r"overleaf\.com/(?:project/)?([a-zA-Z0-9]+)", url)
    return match.group(1) if match else "unknown-project"


async def _delete_ai_comments_in_project(url: str) -> int:
    from services.editor import delete_ai_generated_comments

    removed = 0
    page = None
    context = None
    try:
        _, page, context = await scrape_overleaf(url)
        removed = await delete_ai_generated_comments(page)
    finally:
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()
    return removed


async def process_submission(submission_id: str, url: str, add_comments: bool = False, advanced_comments: bool = False) -> None:
    page = None
    context = None
    try:
        job_manager.update_job(submission_id, {"status": "running"})

        ordered_files, page, context = await scrape_overleaf(url)
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        all_file_map = {name: text for name, text in ordered_files}

        job_manager.update_progress(submission_id, {"total_files": len(tex_files)})

        review_data = await generate_review_for_files(tex_files)
        review = ReviewResult.model_validate(review_data)
        job_manager.update_progress(submission_id, {
            "files_processed": len(tex_files),
            "total_findings": len(review.findings)
        })
        job_manager.update_job(submission_id, {"findings": [finding.model_dump() for finding in review.findings]})

        if add_comments and page is not None:
            project_id = _project_id_from_url(url)
            non_dupe = [
                f for f in review.findings
                if isinstance(f, ReviewFinding) and not is_duplicate_finding(project_id, f)
            ]
            filtered_review = review.model_copy(update={"findings": non_dupe})
            counts = await add_inline_comments(page, all_file_map, filtered_review)
            for f in non_dupe:
                cache_finding(project_id, submission_id, f)
            job_manager.update_progress(submission_id, {
                "comments_posted": counts["comments_posted"],
                "comments_failed": counts["comments_failed"],
            })

        job_manager.update_job(submission_id, {
            "status": "completed",
            "result": review.model_dump(),
            "error": None
        })
    except Exception as exc:
        job_manager.update_job(submission_id, {
            "status": "failed",
            "error": str(exc)
        })
    finally:
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()
        job_manager.remove_task(submission_id)


@router.post("/submissions", status_code=status.HTTP_202_ACCEPTED)
async def create_submission(payload: SubmissionRequest) -> dict:
    submission_id = str(uuid.uuid4())
    job_manager.create_job(submission_id, str(payload.overleaf_url))

    task = asyncio.create_task(
        process_submission(
            submission_id,
            str(payload.overleaf_url),
            payload.add_comments,
            payload.advanced_comments,
        )
    )
    job_manager.set_task(submission_id, task)

    return {"job_id": submission_id, "status": "queued"}


@router.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    data = job_manager.get_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "job_id": data["job_id"],
        "status": data["status"],
        "progress": data.get("progress", {}),
        "findings": data.get("findings", []),
        "error": data.get("error"),
    }


@router.get("/submissions/{submission_id}")
async def get_submission(submission_id: str) -> dict:
    return await get_job(submission_id)


@router.delete("/jobs/{job_id}/comments")
async def delete_job_comments(job_id: str) -> dict:
    data = job_manager.get_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="Job not found")

    url = data.get("url")
    if not url:
        raise HTTPException(status_code=400, detail="Job URL unavailable")

    removed = await _delete_ai_comments_in_project(url)
    return {"job_id": job_id, "comments_removed": removed}


# ---------------------------------------------------------------------------
# Reference check — Crossref lookup per \bibitem (synchronous, ~2-3min)
# ---------------------------------------------------------------------------

class ReferenceCheckRequest(BaseModel):
    overleaf_url: str


@router.post("/reference-check")
async def reference_check(payload: ReferenceCheckRequest) -> dict:
    """Scrape Overleaf and validate all \\bibitem entries against Crossref."""
    from services.reference_checker import check_references
    session = None
    try:
        session = await overleaf.launch_authenticated_session(str(payload.overleaf_url))
        all_files = await overleaf.list_project_files(session.page)
        tex_files = [f for f in all_files if f.lower().endswith(".tex")]
        combined_tex = ""
        for tex_name in tex_files[:5]:
            try:
                content = await overleaf.open_file(session.page, tex_name)
                combined_tex += "\n" + content
            except Exception:
                continue
        findings = await check_references(combined_tex)
        return {"findings": [f.model_dump() for f in findings]}
    except Exception as exc:
        print(f"[reference_check] error: {exc}", flush=True)
        return {"findings": []}
    finally:
        if session is not None:
            await session.close()


# ---------------------------------------------------------------------------
# Fast metadata extraction — no AI, no Crossref, regex only
# ---------------------------------------------------------------------------

@router.post("/quick-metadata", response_model=QuickMetadataResponse)
async def quick_metadata(payload: QuickMetadataRequest) -> QuickMetadataResponse:
    """Scrape Overleaf and return paper metadata via regex only. Never raises."""
    session = None
    try:
        session = await overleaf.launch_authenticated_session(str(payload.overleaf_url))
        all_files = await overleaf.list_project_files(session.page)
        tex_files = [f for f in all_files if f.lower().endswith(".tex")]

        combined_tex = ""
        for tex_name in tex_files[:5]:
            try:
                content = await overleaf.open_file(session.page, tex_name)
                combined_tex += "\n" + content
            except Exception:
                continue

        metadata = extract_document_metadata(combined_tex)
        keywords = extract_keywords(combined_tex)
        save_paper_info(metadata)

        return QuickMetadataResponse(
            title=metadata.title,
            authors=metadata.authors,
            abstract=metadata.abstract,
            subject_area=keywords[0] if keywords else None,
        )
    except Exception as exc:
        print(f"[quick_metadata] error: {exc}", flush=True)
        return QuickMetadataResponse()
    finally:
        if session is not None:
            await session.close()
