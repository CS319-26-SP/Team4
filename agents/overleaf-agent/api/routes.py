# This file defines the API endpoints for the review service.
# It handles the orchestration of the entire review pipeline: 
# from scraping files from Overleaf to AI-powered review and posting comments back to the editor.

import asyncio
import re
import uuid

from fastapi import APIRouter, HTTPException, status

from models.schemas import (
    SubmissionRequest,
    ReviewFinding,
    ReviewResult,
)
from services.ai_reviewer import generate_review_for_files
from services.dedup import cache_finding, is_duplicate_finding
from services.editor import post_comment
from services.job_manager import job_manager
from services.scraper import scrape_overleaf


router = APIRouter()


# Extracts the project ID from an Overleaf URL using a regular expression.
# Uses 'url' (str) to find a pattern matching overleaf.com/project/ID or similar.
def _project_id_from_url(url: str) -> str:
    match = re.search(r"overleaf\.com/(?:project/)?([a-zA-Z0-9]+)", url)
    return match.group(1) if match else "unknown-project"


# Deletes AI-generated comments from an Overleaf project.
# 'url' (str) is the project URL.
# It scrapes the project to get the browser page and then calls the editor service to remove comments.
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


# Orchestrates the review process for a submission.
# 'submission_id' (str): Unique ID for the job.
# 'url' (str): Overleaf project URL.
# 'add_comments' (bool): If True, the service will attempt to post AI findings as comments in Overleaf.
# 'advanced_comments' (bool): If True, enables a more complex commenting mode (currently a placeholder for future logic).
#
# Workflow:
# 1. Updates job status to 'running'.
# 2. Scrapes files from Overleaf.
# 3. Filters for .tex files and sends them to the AI reviewer.
# 4. Updates job progress with total files and findings.
# 5. If 'add_comments' is True, it iterates through findings, checks for duplicates using the project ID,
#    and posts them to the editor.
# 6. Finally, marks the job as 'completed' or 'failed'.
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
            for finding in review.findings:
                if not isinstance(finding, ReviewFinding):
                    continue

                if is_duplicate_finding(project_id, finding):
                    continue

                posted = await post_comment(page, finding, file_map=all_file_map)
                if posted:
                    cache_finding(project_id, submission_id, finding)
                    job_manager.update_progress(submission_id, {"comments_posted": job_manager.get_job(submission_id)["progress"]["comments_posted"] + 1})
                else:
                    job_manager.update_progress(submission_id, {"comments_failed": job_manager.get_job(submission_id)["progress"]["comments_failed"] + 1})

                await asyncio.sleep(0.25)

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


# Endpoint to create a new review submission.
# 'payload' (SubmissionRequest): Contains the Overleaf URL and preference flags.
# It creates a unique job ID, registers it in the job manager, and starts 'process_submission' as a background task.
@router.post(
    "/submissions",
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_submission(
    payload: SubmissionRequest,
) -> dict:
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


# Endpoint to poll the status and result of a specific job.
# 'job_id' (str): The ID of the job to retrieve.
# Returns a dictionary containing status, progress, findings, and any errors.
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


# Alias endpoint for getting submission details by submission_id.
@router.get("/submissions/{submission_id}")
async def get_submission(submission_id: str) -> dict:
    return await get_job(submission_id)


# Endpoint to delete all AI-generated comments associated with a job.
# 'job_id' (str): The ID of the job whose comments should be removed.
# It retrieves the project URL from the job data and calls '_delete_ai_comments_in_project'.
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
