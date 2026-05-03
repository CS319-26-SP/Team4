import json

from services.ai_provider import ai_provider
from services.latex_processor import (
    SectionChunk,
    chunk_by_sections,
    extract_document_metadata,
    strip_generated_review_comments,
)
from models.schemas import DocumentMetadata, ReviewFinding, ReviewResult
from services.crossref_checker import validate_crossrefs
from services.json_utils import extract_json_array, extract_json_object
from services.paper_info import save_paper_info
from services.reference_checker import check_references
from services.finding_routing import with_chunk_file_name


def _build_paper_memory_prompt(latex_text: str) -> str:
    return f"""You are a Senior Academic Peer Reviewer. Extract the global context of this LaTeX document.

Return a JSON object with these exact fields:
- thesis: The main contribution of the paper (1-2 sentences)
- methods: Key methodologies or approaches used
- key_claims: List of major claims or results
- open_issues: Unresolved problems acknowledged by the authors
- prior_findings: Key referenced prior work the paper builds upon

Return ONLY valid JSON with no markdown fences and no extra text.

Document:
{latex_text[:12000]}

JSON:"""


def _build_review_prompt(
    latex_chunk: str,
    chunk_label: str,
    file_name: str,
    start_line: int,
    chunk_index: int,
    chunk_total: int,
    paper_memory: dict,
    crossref_status: list,
) -> str:
    memory_str = json.dumps(paper_memory, indent=2, ensure_ascii=False)
    crossref_str = json.dumps(crossref_status[:10], indent=2, ensure_ascii=False)  # cap to 10 entries
    # Truncate to avoid exceeding input token limits (each char ~0.25 tokens)
    if len(memory_str) > 3000:
        memory_str = memory_str[:3000] + "...[truncated]"
    if len(crossref_str) > 2000:
        crossref_str = crossref_str[:2000] + "...[truncated]"
    chunk_text = latex_chunk[:8000]  # hard cap — prevents 500s from oversized prompts
    if len(latex_chunk) > 8000:
        chunk_text += "\n...[chunk truncated for length]"

    return f"""You are an autonomous, highly rigorous Academic Peer Review Agent. Your sole function is to review sections of a LaTeX manuscript and generate highly specific, actionable comments.

You operate strictly as a data-transformation function. You will receive:
1. [PAPER MEMORY]: A summary of previous sections to maintain global context.
2. [CROSSREF STATUS]: Validation data regarding the citations in this chunk.
3. [CURRENT TEX CHUNK]: The raw text you must review.

YOUR MANDATE:
- Analyze the text for logical consistency, structural flow, grammatical accuracy, and citation validity.
- If the [CROSSREF STATUS] flags a reference as invalid or hallucinated, you MUST generate a comment targeting that specific citation warning the author.
- Do not make generic statements like "Great paragraph." Every comment must address a specific, fixable issue.
- Be thorough — generate a comment for every meaningful issue you find.
- Cover all four dimensions: logic errors, structural weaknesses, grammar/style issues, and citation problems.
- A typical dense academic paragraph should yield 2-4 findings.
- If there are no issues in the current chunk, output an empty JSON array: []

CRITICAL RULE FOR suggestion — every comment MUST have a concrete, specific fix in the `suggestion` field:
- BAD suggestion: "Fix the citation format."
- GOOD suggestion: "Change '\\cite{{smith}}' to '\\citep{{smith}}' so the citation is properly enclosed in parentheses."
- BAD suggestion: "Improve the wording."
- GOOD suggestion: "Change 'The results are showing that accuracy improves' to 'The results demonstrate that accuracy improves' for active voice and a stronger academic tone."
- For structural issues: give an explicit restructuring or insertion instruction.

OUTPUT CONSTRAINTS (ABSOLUTE FATAL ERROR IF VIOLATED):
- You must output ONLY a valid JSON array of objects.
- You must NOT output any conversational text, markdown formatting (do not use ```json wrappers), or introductory phrases.
- Each object in the array must strictly follow this exact schema:
  {{
    "target_text": "<4 to 8 word continuous substring from the chunk that contains the issue>",
    "comment_type": "<Choose one: 'reference', 'logic', 'grammar', or 'structure'>",
    "comment_body": "<Clear description of the issue only — no suggestion here>",
    "suggestion": "<Exact, actionable fix — include original text and replacement wherever possible>",
    "internal_reasoning": "<Your internal logic for generating this comment>"
  }}

If you fail to follow this JSON structure exactly, the injection pipeline will crash.

[PAPER MEMORY]
{memory_str}

[CROSSREF STATUS]
{crossref_str}

[CURRENT TEX CHUNK] (Section: "{chunk_label}", File: "{file_name}", Lines starting at: {start_line}, Chunk {chunk_index}/{chunk_total})
{chunk_text}"""


def _crossref_status_for_chunk(chunk_text: str, all_crossref_findings: list) -> list:
    """Filter crossref findings whose citation keys appear in this chunk."""
    relevant = []
    for finding in all_crossref_findings:
        payload = finding.model_dump() if hasattr(finding, "model_dump") else finding
        key = payload.get("citation_key") or ""
        raw = payload.get("raw_entry") or ""
        if key and key in chunk_text:
            relevant.append(payload)
        elif raw and any(token in chunk_text for token in raw.split()[:3] if len(token) > 3):
            relevant.append(payload)
    return relevant


async def _extract_paper_memory(latex_text: str) -> dict:
    prompt = _build_paper_memory_prompt(latex_text)
    try:
        text = await ai_provider.generate_text(prompt)
        return extract_json_object(text)
    except Exception:
        return {
            "thesis": "",
            "methods": "",
            "key_claims": [],
            "open_issues": [],
            "prior_findings": [],
        }


def _parse_chunk_findings(text: str, chunk: SectionChunk) -> list[ReviewFinding]:
    try:
        raw = extract_json_array(text)
    except Exception as exc:
        print(f"[reviewer] chunk '{chunk.section_name}' array parse failed: {exc}")
        print(f"[reviewer] raw preview: {text[:300]}")
        return []

    findings: list[ReviewFinding] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            # Ensure each finding is attributed to the correct source file so comment placement
            # can navigate to the right editor tab in multi-file Overleaf projects.
            findings.append(ReviewFinding.model_validate(with_chunk_file_name(item, chunk.file_name)))
        except Exception:
            continue
    return findings


def _dedup_findings(findings: list[ReviewFinding]) -> list[ReviewFinding]:
    seen: set[tuple[str, str]] = set()
    out: list[ReviewFinding] = []
    for f in findings:
        key = (f.target_text.strip().lower(), f.comment_body.strip().lower()[:80])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def _find_bib_anchor(combined_text: str) -> str:
    """Return the first bibliography declaration line found in the document."""
    import re
    for pattern in [
        r"(\\bibliography\{[^}]+\})",       # BibTeX: \bibliography{refs}
        r"(\\printbibliography[^\n]*)",       # biblatex: \printbibliography
        r"(\\begin\{thebibliography\}[^\n]*)",# manual: \begin{thebibliography}{99}
    ]:
        m = re.search(pattern, combined_text)
        if m:
            return m.group(1).strip()
    return ""


def _build_bibliography_summary_finding(
    reference_findings: list,
    combined_text: str,
) -> "ReviewFinding | None":
    """Build one comment anchored at the bibliography declaration summarising all refs."""
    if not reference_findings:
        return None

    anchor = _find_bib_anchor(combined_text)
    if not anchor:
        return None

    verified, hallucinated = [], []
    for rf in reference_findings:
        payload = rf.model_dump() if hasattr(rf, "model_dump") else rf
        key = payload.get("citation_key") or payload.get("raw_entry", "")[:30]
        if payload.get("status") == "verified":
            verified.append(key)
        else:
            hallucinated.append(key)

    lines = [
        f"Reference check complete — {len(reference_findings)} entries audited via Crossref.",
        f"  ✓ Verified ({len(verified)}): {', '.join(verified) if verified else '—'}",
        f"  ✗ Not found ({len(hallucinated)}): {', '.join(hallucinated) if hallucinated else '—'}",
    ]
    if hallucinated:
        lines.append("Action required: manually verify citations marked ✗ — they may be hallucinated or have incorrect metadata.")

    return ReviewFinding(
        target_text=anchor[:60],
        comment_type="reference",
        comment_body="\n".join(lines),
        internal_reasoning="bibliography summary generated from Crossref check results",
    )


async def generate_review_for_files(
    files: list[tuple[str, str]],
    *,
    include_bibliography_summary: bool = False,
) -> dict:
    cleaned_files = [
        (file_name, strip_generated_review_comments(content))
        for file_name, content in files
    ]
    combined_text = "\n\n".join(content for _, content in cleaned_files)

    all_chunks: list[SectionChunk] = []
    for file_name, file_text in cleaned_files:
        all_chunks.extend(chunk_by_sections(file_text, file_name=file_name))

    if not all_chunks:
        all_chunks = [SectionChunk(text="", section_name="Document", file_name="main.tex", start_line_in_file=1)]

    document_metadata = extract_document_metadata(combined_text)
    save_paper_info(document_metadata)

    # Build paper memory and reference data in parallel
    paper_memory, reference_findings, crossref_findings = await _gather_context(
        combined_text, cleaned_files
    )

    all_findings: list[ReviewFinding] = []

    _MAX_RETRIES = 3
    _RETRY_DELAYS = [2, 4, 8]  # seconds between retries

    for index, chunk in enumerate(all_chunks, start=1):
        crossref_status = _crossref_status_for_chunk(chunk.text, crossref_findings)
        prompt = _build_review_prompt(
            chunk.text,
            chunk.section_name,
            chunk.file_name,
            chunk.start_line_in_file,
            index,
            len(all_chunks),
            paper_memory,
            crossref_status,
        )

        print(f"[reviewer] chunk {index}/{len(all_chunks)}: '{chunk.section_name}' ({len(chunk.text)} chars)", flush=True)

        text = "[]"
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                text = await ai_provider.generate_text(prompt)
                break  # success — exit retry loop
            except Exception as e:
                err_str = str(e)
                is_transient = any(
                    code in err_str for code in ("500", "503", "INTERNAL", "UNAVAILABLE", "overloaded")
                )
                if attempt < _MAX_RETRIES and is_transient:
                    delay = _RETRY_DELAYS[attempt - 1]
                    print(
                        f"[reviewer] chunk {index} attempt {attempt}/{_MAX_RETRIES} failed ({e}) — "
                        f"retrying in {delay}s...",
                        flush=True,
                    )
                    await _asyncio.sleep(delay)
                else:
                    print(f"[reviewer] AI provider error on chunk {index}: {e}", flush=True)
                    break  # permanent error or out of retries — skip chunk

        chunk_findings = _parse_chunk_findings(text, chunk)
        print(f"[reviewer] chunk {index}: {len(chunk_findings)} finding(s)", flush=True)
        all_findings.extend(chunk_findings)

    # Optional: add one non-AI summary comment (kept off by default so only AI findings get posted).
    if include_bibliography_summary:
        bib_finding = _build_bibliography_summary_finding(reference_findings, combined_text)
        if bib_finding:
            all_findings.append(bib_finding)

    all_findings = _dedup_findings(all_findings)
    print(f"[reviewer] total findings after dedup: {len(all_findings)}", flush=True)

    return {
        "file_name": cleaned_files[0][0] if cleaned_files else "main.tex",
        "start_line": 1,
        "overall_score": 0,
        "major_issues": [],
        "typos": [],
        "findings": [f.model_dump() for f in all_findings],
        "document_metadata": document_metadata.model_dump(),
        "reference_findings": [
            (r.model_dump() if hasattr(r, "model_dump") else r) for r in reference_findings
        ],
    }


import asyncio as _asyncio


async def _gather_context(combined_text: str, cleaned_files: list[tuple[str, str]]):
    paper_memory_task = _asyncio.create_task(_extract_paper_memory(combined_text))
    reference_task = _asyncio.create_task(check_references(combined_text))

    crossref_findings = validate_crossrefs({fn: ct for fn, ct in cleaned_files})

    paper_memory = await paper_memory_task
    reference_findings = await reference_task

    return paper_memory, reference_findings, crossref_findings


async def generate_review(latex_text: str) -> dict:
    return await generate_review_for_files([("main.tex", latex_text)])
