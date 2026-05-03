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


async def process_submission(
    submission_id: str,
    url: str,
    add_comments: bool = False,
    advanced_comments: bool = False,
) -> None:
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
    return await get_job(submission_id)


@router.delete("/jobs/{job_id}")
async def delete_job(job_id: str) -> dict:
    deleted = await job_manager.delete_job(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Completed/failed job not found")
    return {"job_id": job_id, "deleted": True}


@router.delete("/jobs/{job_id}/comments")
async def delete_job_comments(job_id: str) -> dict:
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
    """Return the filename in candidates that matches an \\input/\\include reference."""
    for candidate in candidates:
        normalized = candidate.replace("./", "")
        norm_no_ext = normalized[:-4] if normalized.endswith(".tex") else normalized
        if ref == normalized or ref == norm_no_ext + ".tex" or ref.endswith("/" + normalized):
            return candidate
    return None


async def _collect_ordered_tex(page, all_files: list[str]) -> str:
    """
    Read .tex files one-by-one until the root file (\\documentclass) is found,
    then follow its \\input/\\include declarations to read the rest in document order.
    Returns concatenated LaTeX source.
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
    overleaf_url: str


@router.post("/reference-check")
async def reference_check(payload: ReferenceCheckRequest) -> dict:
    """Scrape Overleaf and validate bibliography against Crossref. Supports both \\bibitem and .bib files."""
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
