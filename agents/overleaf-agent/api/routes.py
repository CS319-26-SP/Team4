import re

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from models.schemas import (
    AISettings,
    EmpiricalCheckRequest,
    QuickMetadataRequest,
    QuickMetadataResponse,
    ReviewFinding,
    ReviewResult,
    SubmissionRequest,
    VenueComplianceRequest,
    VenueRecommendRequest,
    VenueRecommendResponse,
    VenueRecommendation,
)
from services.ai_context import use_ai_settings
from services.ai_reviewer import generate_review_for_files
from services.empirical_checker import perform_empirical_check
from services.dedup import cache_finding, is_duplicate_finding
from services.editor import add_inline_comments
from services.job_manager import job_manager
from services.latex_processor import extract_document_metadata, extract_keywords
from services.paper_info import save_paper_info
from services.scraper import scrape_overleaf, parse_file_order
from services.venue_compliance_checker import perform_venue_compliance_check
from services import overleaf


router = APIRouter()


def _project_id_from_url(url: str) -> str:
    """Extract the Overleaf project identifier from a project URL.

    Matches both ``overleaf.com/project/<id>`` (editor) and
    ``overleaf.com/<id>`` (legacy) shapes. Used as the namespacing key for
    the dedup cache so the same project's findings are deduplicated across
    submissions.

    Args:
        url: Full Overleaf URL.

    Returns:
        The extracted project ID, or ``"unknown-project"`` if no ID can be
        parsed (caller still receives a stable, non-empty key).
    """
    match = re.search(r"overleaf\.com/(?:project/)?([a-zA-Z0-9]+)", url)
    return match.group(1) if match else "unknown-project"


async def _delete_ai_comments_in_project(url: str) -> int:
    """Open the Overleaf project and delete every AI-generated review comment.

    Spawns a fresh authenticated browser session, hands it to
    :func:`services.editor.delete_ai_generated_comments`, and ensures the
    page/context are torn down whether or not deletion succeeds.

    Args:
        url: Full Overleaf project URL.

    Returns:
        Number of comments successfully deleted from the project.
    """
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


async def process_submission(
    submission_id: str,
    url: str,
    add_comments: bool = False,
    advanced_comments: bool = False,
) -> None:
    """Run the full review pipeline for a single submission and persist results.

    Background-task entry point invoked by the queue worker. Performs the
    following steps in order:

    1. Reads the job's saved AI settings from Postgres and binds them to the
       async context via :func:`use_ai_settings`.
    2. Scrapes the Overleaf project for ordered ``.tex`` files.
    3. Calls :func:`generate_review_for_files` to produce structured findings.
    4. If ``add_comments`` is ``True``, filters out duplicates via the
       project-scoped cache, posts the remaining findings as comments, and
       caches them.
    5. Otherwise, runs the SIGSOFT empirical-standards check on the combined
       LaTeX text.
    6. Updates the job row with progress, findings, results, and final status
       (``completed`` or ``failed``).

    Side effects:
        - Mutates the ``overleaf_agent_jobs`` row via the job manager.
        - Posts inline comments to the Overleaf project (when enabled).
        - Adds entries to the SQLite findings dedup cache.
        - Closes the Playwright page/context in the ``finally`` block.

    Args:
        submission_id: Job UUID (also used as the dedup namespace key).
        url: Full Overleaf project URL.
        add_comments: When ``True``, posts findings back as Overleaf
            comments. When ``False``, only the empirical-standards check is
            run after the AI review.
        advanced_comments: When ``True``, asks the reviewer to include a
            consolidated bibliography summary finding.
    """
    page = None
    context = None
    try:
        job = await job_manager.get_job(submission_id)
        raw_ai_settings = job.get("ai_settings") if job else None
        ai_settings = AISettings.model_validate(raw_ai_settings) if raw_ai_settings else None
        async with use_ai_settings(ai_settings):
            ordered_files, page, context = await scrape_overleaf(url)
            tex_files = [
                (name, text) for name, text in ordered_files if name.lower().endswith(".tex")
            ]
            all_file_map = {name: text for name, text in ordered_files}

            await job_manager.update_progress(submission_id, {"total_files": len(tex_files)})

            review_data = await generate_review_for_files(
                tex_files,
                include_bibliography_summary=advanced_comments,
            )
            review = ReviewResult.model_validate(review_data)
            await job_manager.update_progress(submission_id, {
                "files_processed": len(tex_files),
                "total_findings": len(review.findings)
            })
            await job_manager.update_job(
                submission_id,
                {"findings": [finding.model_dump() for finding in review.findings]},
            )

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
                await job_manager.update_progress(submission_id, {
                    "comments_posted": counts["comments_posted"],
                    "comments_failed": counts["comments_failed"],
                })

            # Empirical/SIGSOFT checks are expensive and can interleave with comment posting.
            # For the "AI review" flow (add_comments=True), treat the job as complete once
            # comments are posted.
            empirical_results: list[dict] = []
            if not add_comments:
                combined_tex = "\n\n".join(text for _, text in tex_files)
                empirical_results = await perform_empirical_check(combined_tex)

            await job_manager.update_job(submission_id, {
                "status": "completed",
                "result": review.model_dump(),
                "empirical_check_results": empirical_results,
                "error": None
            })
    except Exception as exc:
        await job_manager.update_job(submission_id, {
            "status": "failed",
            "error": str(exc)
        })
    finally:
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()


@router.post("/submissions", status_code=status.HTTP_202_ACCEPTED)
async def create_submission(payload: SubmissionRequest) -> dict:
    """Accept a new Overleaf review submission and enqueue it for processing.

    Creates a new job row (or reuses an existing active job for the same
    URL — only one queued/running job per URL is permitted) and returns a
    ``202 Accepted`` response with the assigned ``job_id``. The actual
    review runs asynchronously via the queue worker calling
    :func:`process_submission`.

    Args:
        payload: ``SubmissionRequest`` containing the Overleaf URL plus the
            comment-posting and AI-settings flags.

    Returns:
        A dict with ``job_id``, current ``status`` (typically ``"queued"``),
        ``queue_position`` (0 = running), and a ``reused`` flag that is
        ``True`` when an active job for the same URL already existed.
    """
    url = str(payload.overleaf_url)
    job, reused = await job_manager.create_or_reuse_job(
        url=url,
        add_comments=payload.add_comments,
        advanced_comments=payload.advanced_comments,
        ai_settings=payload.ai_settings,
    )
    job_id = str(job["job_id"])
    queue_position = await job_manager.get_queue_position(job_id)
    return {
        "job_id": job_id,
        "status": job["status"],
        "queue_position": queue_position,
        "reused": reused,
    }


class AITestRequest(BaseModel):
    """Request body for ``POST /ai/test``.

    Attributes:
        ai_settings: The provider/model/credentials bundle to validate.
    """

    ai_settings: AISettings


@router.post("/ai/test")
async def ai_test(payload: AITestRequest) -> dict:
    """Validate provider credentials and connectivity.

    - Gemini: checks the API key by attempting a tiny generation.
    - Ollama: checks endpoint reachability and whether the model can be invoked.
    """
    ai = payload.ai_settings
    provider = (ai.provider or "gemini").lower()
    if provider == "ollama":
        from core.config import settings as agent_settings

        endpoint = (ai.endpoint_url or agent_settings.ollama_base_url or "").rstrip("/")
        try:
            import httpx

            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{endpoint}/api/generate",
                    json={
                        "model": ai.model_name,
                        "prompt": "ping",
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 16},
                    },
                )
                if resp.status_code == 404:
                    raise HTTPException(status_code=400, detail="Cannot connect to local Ollama instance.")
                if resp.status_code >= 400:
                    body = (resp.text or "").strip()
                    if "model" in body.lower() and "not found" in body.lower():
                        raise HTTPException(
                            status_code=400,
                            detail="Ollama model not found. Pull it first (e.g., `ollama pull <model>`).",
                        )
                    raise HTTPException(status_code=400, detail=body or "Ollama request failed.")
        except httpx.ConnectError:
            raise HTTPException(status_code=400, detail="Cannot connect to local Ollama instance.")
        return {"ok": True}

    if provider == "gemini":
        try:
            from services.ai_context import use_ai_settings
            from services.ai_provider import ai_provider

            async with use_ai_settings(ai):
                text = await ai_provider.generate_text("ping")
            if not (text or "").strip():
                raise HTTPException(status_code=400, detail="Gemini returned an empty response.")
        except Exception as exc:
            msg = str(exc)
            msg_lower = msg.lower()
            if (
                "401" in msg
                or "403" in msg
                or "api key not valid" in msg_lower
                or "invalid api key" in msg_lower
            ):
                raise HTTPException(status_code=400, detail="Invalid API Key")
            raise HTTPException(status_code=400, detail=msg)
        return {"ok": True}

    raise HTTPException(status_code=400, detail="Unknown provider.")


@router.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    """Return the current state of a single job.

    Args:
        job_id: The UUID of the job to inspect.

    Returns:
        A dict containing ``job_id``, ``status``, ``queue_position``,
        ``progress`` counters, ``findings``, ``empirical_check_results``,
        and ``error`` (when the job failed).

    Raises:
        HTTPException: ``404`` when no job with that ID exists.
    """
    data = await job_manager.get_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "job_id": str(data["job_id"]),
        "status": data["status"],
        "queue_position": await job_manager.get_queue_position(job_id),
        "progress": data.get("progress", {}),
        "findings": data.get("findings", []),
        "empirical_check_results": data.get("empirical_check_results"),
        "error": data.get("error"),
    }


@router.get("/submissions/{submission_id}")
async def get_submission(submission_id: str) -> dict:
    """Backwards-compatible alias for :func:`get_job`.

    Older clients of the agent referred to jobs as "submissions"; this
    endpoint preserves that naming while delegating directly to
    :func:`get_job`.

    Args:
        submission_id: The UUID of the job to look up.

    Returns:
        Same payload as ``GET /jobs/{job_id}``.
    """
    return await get_job(submission_id)


@router.delete("/jobs/{job_id}")
async def delete_job(job_id: str) -> dict:
    """Delete a terminal (completed or failed) job from the database.

    Active (queued/running) jobs are intentionally protected from deletion
    so they cannot be removed mid-pipeline.

    Args:
        job_id: The UUID of the job to delete.

    Returns:
        ``{"job_id": <id>, "deleted": True}`` on success.

    Raises:
        HTTPException: ``404`` if no completed/failed job matches the ID.
    """
    deleted = await job_manager.delete_job(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Completed/failed job not found")
    return {"job_id": job_id, "deleted": True}


@router.delete("/jobs/{job_id}/comments")
async def delete_job_comments(job_id: str) -> dict:
    """Remove every AI-generated comment from the Overleaf project for a job.

    Looks up the job's stored URL, opens an authenticated browser session,
    and deletes any comment whose body starts with one of the recognised
    AI tag prefixes (``[REFERENCE]``, ``[LOGIC]``, ``[GRAMMAR]``, etc.).

    Args:
        job_id: The UUID of the job whose comments should be erased.

    Returns:
        ``{"job_id": <id>, "comments_removed": <int>}``.

    Raises:
        HTTPException: ``404`` if the job does not exist; ``400`` if the
            job row has no associated URL.
    """
    data = await job_manager.get_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="Job not found")

    url = data.get("url")
    if not url:
        raise HTTPException(status_code=400, detail="Job URL unavailable")

    removed = await _delete_ai_comments_in_project(url)
    return {"job_id": job_id, "comments_removed": removed}


# ---------------------------------------------------------------------------
# Multi-file tex collector
# ---------------------------------------------------------------------------

def _match_ref_to_file(ref: str, candidates: list[str]) -> str | None:
    r"""Return the filename in candidates that matches an ``\input``/``\include`` reference.

    Tries three normalisations to bridge the gap between the bare names that
    appear inside ``\input{...}`` (often ``./section/intro`` without the
    ``.tex`` extension) and the absolute paths Overleaf reports in its file
    tree.

    Args:
        ref: The raw reference string from ``\input``/``\include``.
        candidates: List of file paths from the Overleaf project tree.

    Returns:
        The first matching candidate path, or ``None`` if no match is found.
    """
    for candidate in candidates:
        normalized = candidate.replace("./", "")
        norm_no_ext = normalized[:-4] if normalized.endswith(".tex") else normalized
        if ref == normalized or ref == norm_no_ext + ".tex" or ref.endswith("/" + normalized):
            return candidate
    return None


async def _collect_ordered_tex(page, all_files: list[str]) -> str:
    r"""Read every ``.tex`` file from a project in document order.

    Walks the tree in two phases:

    1. Open files one at a time until one containing ``\documentclass`` is
       found — that is treated as the root document.
    2. Parse the root for ``\input`` and ``\include`` declarations and open
       each referenced file (delegating subdirectory expansion to
       ``overleaf.open_file``). Files referenced but not in the initial
       tree listing are still attempted by name.

    Args:
        page: Playwright ``Page`` already navigated to the Overleaf editor.
        all_files: Full list of file paths from the project tree.

    Returns:
        Concatenated LaTeX source in document order, separated by newlines.
        Files that fail to open are silently skipped.
    """
    tex_files = [f for f in all_files if f.lower().endswith(".tex")]
    file_contents: dict[str, str] = {}
    root_file: str | None = None

    # Phase 1: read files until we find the root
    for name in tex_files:
        try:
            content = await overleaf.open_file(page, name)
        except Exception:
            continue
        file_contents[name] = content
        if root_file is None and "\\documentclass" in content:
            root_file = name
            break

    if root_file is None:
        return "\n".join(file_contents.values())

    # Phase 2: open each referenced file by its parsed path directly.
    # open_file handles subdirectory expansion internally, so we don't need to
    # pre-match against the initial (possibly incomplete) file list.
    referenced = parse_file_order(file_contents[root_file])
    ordered: list[str] = [root_file]

    for ref in referenced:
        # Skip refs we already have (avoids re-opening root if it includes itself)
        if ref in file_contents or ref in ordered:
            continue
        # Also check by bare name in case the list uses a different prefix
        matched = _match_ref_to_file(ref, [f for f in tex_files if f not in ordered])
        target = matched or ref
        if target not in file_contents:
            try:
                file_contents[target] = await overleaf.open_file(page, target)
            except Exception:
                continue
        ordered.append(target)

    return "\n".join(file_contents[n] for n in ordered if n in file_contents)


# ---------------------------------------------------------------------------
# Reference check — Crossref lookup per \bibitem
# ---------------------------------------------------------------------------

class ReferenceCheckRequest(BaseModel):
    """Request body for ``POST /reference-check``.

    Attributes:
        overleaf_url: Full Overleaf project URL whose bibliography should
            be verified against Crossref.
    """

    overleaf_url: str


@router.post("/reference-check")
async def reference_check(payload: ReferenceCheckRequest) -> dict:
    r"""Scrape Overleaf and validate the bibliography against Crossref.

    Handles both inline ``\bibitem`` blocks and external ``.bib`` files.
    When no ``.bib`` file appears in the project tree the handler falls
    back to opening any file referenced by ``\bibliography`` /
    ``\addbibresource``, then to a list of common filenames
    (``references.bib``, ``refs.bib``, etc.).

    Side effects:
        - Spawns and tears down a Playwright browser session.
        - Issues network requests to ``api.crossref.org``.

    Args:
        payload: ``ReferenceCheckRequest`` with the Overleaf URL.

    Returns:
        ``{"findings": [...]}`` — a list of ``ReferenceFinding`` payloads.
        Returns an empty list (never raises) if scraping fails.
    """
    from services.reference_checker import check_references
    page = None
    context = None
    try:
        ordered_files, page, context = await scrape_overleaf(str(payload.overleaf_url))
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        bib_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".bib")]
        combined_tex = "\n\n".join(text for _, text in tex_files)

        # If no .bib in file tree, try opening by name from bibliography commands
        if not bib_files and page is not None:
            # Covers \bibliography{name} (bibtex) and \addbibresource{name.bib} (biblatex)
            bib_refs = re.findall(r"\\bibliography\{([^}]+)\}", combined_tex)
            bib_refs += re.findall(r"\\addbibresource\{([^}]+)\}", combined_tex)
            # Fall back to common filenames when no explicit command is found
            if not bib_refs:
                bib_refs = ["references", "refs", "bibliography", "main", "paper", "bib"]
            for entry in bib_refs:
                for name in [n.strip() for n in entry.split(",")]:
                    candidate = name if name.endswith(".bib") else f"{name}.bib"
                    try:
                        content = await overleaf.open_file(page, candidate)
                        if content and "@" in content:
                            bib_files.append((candidate, content))
                    except Exception:
                        pass

        combined_bib = "\n\n".join(text for _, text in bib_files)
        findings = await check_references(combined_tex, combined_bib)
        return {"findings": [f.model_dump() for f in findings]}
    except Exception as exc:
        print(f"[reference_check] error: {exc}", flush=True)
        return {"findings": []}
    finally:
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()


# ---------------------------------------------------------------------------
# Venue compliance check — user-provided requirements URL
# ---------------------------------------------------------------------------

@router.post("/venue-compliance")
async def venue_compliance(payload: VenueComplianceRequest) -> dict:
    """Check a paper against the published submission rules of a target venue.

    Delegates rule extraction to :func:`perform_venue_compliance_check`,
    which scrapes the supplied Call-for-Papers URL, asks the LLM to
    extract page limit / anonymity / mandatory-section requirements, and
    evaluates the supplied paper metadata against them.

    Args:
        payload: ``VenueComplianceRequest`` with the venue URL and the
            paper metadata dict.

    Returns:
        Serialised ``VenueComplianceResult`` (rules, per-field issues,
        desk-rejection flag, summary).

    Raises:
        HTTPException: ``400`` if no URL is provided.
    """
    if not payload.url or not str(payload.url).strip():
        raise HTTPException(
            status_code=400,
            detail=(
                "Please provide the exact URL for the venue's submission requirements "
                "(Call for Papers or Research Track page)."
            ),
        )
    return await perform_venue_compliance_check(str(payload.url), payload.paper)


# ---------------------------------------------------------------------------
# Fast metadata extraction — no AI, no Crossref, regex only
# ---------------------------------------------------------------------------

@router.post("/empirical-check")
async def empirical_check(payload: EmpiricalCheckRequest) -> dict:
    """Scrape Overleaf and evaluate the paper against SIGSOFT Empirical Standards."""
    page = None
    context = None
    try:
        ordered_files, page, context = await scrape_overleaf(str(payload.overleaf_url))
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        combined_tex = "\n\n".join(text for _, text in tex_files)
        results = await perform_empirical_check(combined_tex)
        return {"results": results}
    except Exception as exc:
        print(f"[empirical_check] error: {exc}", flush=True)
        return {"results": []}
    finally:
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()


@router.post("/quick-metadata", response_model=QuickMetadataResponse)
async def quick_metadata(payload: QuickMetadataRequest) -> QuickMetadataResponse:
    """Scrape Overleaf and return paper metadata via regex only. Never raises."""
    page = None
    context = None
    try:
        ordered_files, page, context = await scrape_overleaf(str(payload.overleaf_url))
        tex_files = [(name, text) for name, text in ordered_files if name.lower().endswith(".tex")]
        combined_tex = "\n\n".join(text for _, text in tex_files)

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
        if page is not None:
            await page.close()
        if context is not None:
            await context.close()


@router.post("/venue-recommend", response_model=VenueRecommendResponse)
async def venue_recommend(payload: VenueRecommendRequest) -> VenueRecommendResponse:
    """Rank the provided venues for a paper using Gemini. Returns up to 3 ranked recommendations."""
    from services.ai_provider import ai_provider
    from services.json_utils import extract_json_object

    if not payload.venues:
        return VenueRecommendResponse(recommendations=[])

    venue_list_text = "\n".join(
        f'- id={v.venue_id} | name="{v.name}"'
        + (f' | type={v.type}' if v.type else "")
        for v in payload.venues
    )

    prompt = f"""You are an academic publication advisor helping a researcher pick the best venue for their paper.

Paper details:
- Title: {payload.title or "(not provided)"}
- Abstract: {payload.abstract or "(not provided)"}
- Subject area: {payload.subject_area or "(not provided)"}
- Keywords: {", ".join(payload.keywords) if payload.keywords else "(not provided)"}

Available venues:
{venue_list_text}

Rank the TOP 3 most suitable venues for this paper (or fewer if there are fewer than 3 venues).
For each recommendation explain in ONE concise sentence why it fits.

Return ONLY a valid JSON object — no prose, no markdown fences:
{{
  "recommendations": [
    {{"venue_id": "<id>", "name": "<name>", "reason": "<one sentence>"}},
    ...
  ]
}}

JSON only:"""

    try:
        response = await ai_provider.generate_text(prompt)
        data = extract_json_object(response)
        recs = []
        for item in data.get("recommendations", []):
            vid = str(item.get("venue_id", ""))
            name = str(item.get("name", ""))
            reason = str(item.get("reason", ""))
            if vid and name:
                recs.append(VenueRecommendation(venue_id=vid, name=name, reason=reason))
        return VenueRecommendResponse(recommendations=recs[:3])
    except Exception as exc:
        print(f"[venue_recommend] error: {exc}", flush=True)
        return VenueRecommendResponse(recommendations=[])
