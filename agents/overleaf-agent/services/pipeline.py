"""End-to-end orchestrator: linear pipeline tying together overleaf, sections, references, llm."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from models.schemas import Finding, PipelineResult, ReferenceCheck
from services import overleaf
from services.llm import (
    PaperMemory,
    SectionReview,
    review_section,
    update_memory,
)
from services.references import (
    ParsedRef,
    parse_bib,
    parse_inline_bibitems,
    validate_references,
)
from services.sections import Section, parse_sections

# The pipeline stays deliberately linear. Later stages depend on in-memory
# artifacts from earlier ones, and serial logs are easier to debug than a more
# parallel orchestration when browser automation or LLM calls misbehave.


def _log(msg: str) -> None:
    """Log a message to stdout tagged with the pipeline module prefix.

    Writes immediately (flush=True) so log lines appear in order even when
    stdout is buffered (e.g. inside Docker or a subprocess).

    Args:
        msg: Human-readable message to emit.
    """
    print(f"[pipeline] {msg}", flush=True)


@dataclass
class _SectionTask:
    """Intermediate state for a single section during the pipeline run.

    Attributes:
        section: Parsed section object containing the title, body text, and
            source file name.
        invalid_refs: List of reference checks that failed Crossref validation
            and are cited within this section's body.
        review: AI-generated review for this section, or ``None`` if the LLM
            call has not yet been attempted.
    """

    section: Section
    invalid_refs: list[ReferenceCheck]
    review: SectionReview | None = None


@dataclass
class _PipelineState:
    """Mutable accumulator that tracks all intermediate results for one pipeline run.

    Attributes:
        bib_refs: References parsed from ``.bib`` files in the project.
        inline_refs: References parsed from ``\\bibitem`` commands embedded
            directly in ``.tex`` files (used when no ``.bib`` file is found).
        ref_checks: Crossref validation results for every reference that was
            discovered (from either ``bib_refs`` or ``inline_refs``).
        invalid_keys: Set of citation keys whose validation status is
            ``"invalid"``, derived from ``ref_checks`` for fast lookup.
        section_tasks: One ``_SectionTask`` per section across all ``.tex``
            files, in processing order.
        posted_bodies: Deduplicated set of comment bodies already posted to
            Overleaf, used to prevent duplicate comments.
        comments_posted: Running count of comments successfully posted.
        comments_failed: Running count of comments that failed to post.
    """

    bib_refs: list[ParsedRef] = field(default_factory=list)
    inline_refs: list[ParsedRef] = field(default_factory=list)
    ref_checks: list[ReferenceCheck] = field(default_factory=list)
    invalid_keys: set[str] = field(default_factory=set)
    section_tasks: list[_SectionTask] = field(default_factory=list)
    posted_bodies: set[str] = field(default_factory=set)
    comments_posted: int = 0
    comments_failed: int = 0


def _invalid_refs_cited_in(body: str, all_checks: list[ReferenceCheck], invalid_keys: set[str]) -> list[ReferenceCheck]:
    """Return the subset of failed reference checks that are actually cited in a text body.

    Searches ``body`` for each citation key that appears in ``invalid_keys``
    using three common LaTeX citation patterns:

    - ``\\cite{key}``
    - ``key,`` (key followed by a comma, e.g. inside a multi-cite)
    - ``, key`` (key preceded by a comma)

    Each citation key is included at most once in the result even if it
    appears multiple times in the body.

    Args:
        body: Raw LaTeX source text to search (typically one section's body).
        all_checks: Full list of reference check results for the project.
        invalid_keys: Set of citation keys whose validation status is
            ``"invalid"``.

    Returns:
        Deduplicated list of ``ReferenceCheck`` objects whose ``citation_key``
        is both in ``invalid_keys`` and cited somewhere in ``body``.
    """
    cited: list[ReferenceCheck] = []
    seen = set()
    for check in all_checks:
        if check.status != "invalid" or check.citation_key in seen:
            continue
        if check.citation_key in invalid_keys and (
            f"\\cite{{{check.citation_key}}}" in body
            or f"{check.citation_key}," in body
            or f", {check.citation_key}" in body
        ):
            cited.append(check)
            seen.add(check.citation_key)
    return cited


async def _post_finding(
    page,
    finding: Finding,
    section_title: str,
    state: _PipelineState,
) -> None:
    """Post a single AI finding as a comment to the currently open Overleaf file.

    Constructs the comment body from the finding's tag, message, and optional
    suggestion, then delegates to ``overleaf.post_comment``.  Duplicate
    comment bodies (same tag + message + suggestion) are silently skipped by
    checking ``state.posted_bodies`` before making the network call.

    Side effects:
        - Appends ``body`` to ``state.posted_bodies``.
        - Increments ``state.comments_posted`` on success or
          ``state.comments_failed`` on failure.
        - Logs the outcome via ``_log``.

    Args:
        page: Playwright ``Page`` object for the browser session that already
            has the target ``.tex`` file open in the Overleaf editor.
        finding: The finding to post, including tag, message, suggestion, and
            an optional quote for anchoring the comment.
        section_title: Human-readable section heading used by
            ``overleaf.post_comment`` to locate the correct position in the
            editor.
        state: Shared pipeline state used for deduplication and counters.
    """
    body = f"[{finding.tag}] {finding.message}"
    if finding.suggestion:
        body += f"\n\nSuggestion: {finding.suggestion}"
    if body in state.posted_bodies:
        return
    state.posted_bodies.add(body)

    ok = await overleaf.post_comment(
        page,
        tag=finding.tag,
        message=finding.message,
        suggestion=finding.suggestion,
        quote=finding.quote,
        section_title=section_title,
    )
    if ok:
        state.comments_posted += 1
        _log(f"  comment posted: [{finding.tag}] {finding.message[:60]}")
    else:
        state.comments_failed += 1
        _log(f"  comment FAILED: [{finding.tag}] {finding.message[:60]}")


async def run(overleaf_url: str, *, add_comments: bool = True) -> PipelineResult:
    """Execute the complete paper review pipeline for a single Overleaf submission.

    Runs the following stages in order:

    1. **Browser launch** — opens an authenticated Playwright session for the
       given Overleaf project URL.
    2. **File discovery** — lists all ``.tex`` and ``.bib`` files in the
       project and reads their content via the Overleaf editor UI.
    3. **Reference parsing** — parses bibliography entries from ``.bib`` files
       or falls back to inline ``\\bibitem`` commands when no ``.bib`` file
       exists.
    4. **Reference validation** — checks all parsed references against the
       Crossref API and records which citation keys are invalid.
    5. **Section review** — splits each ``.tex`` file into logical sections and
       calls the configured LLM (Gemini or Ollama) to generate findings for
       each section, passing along any invalid references cited in that section.
    6. **Ollama retry** — any sections whose primary LLM call failed are
       retried with the local Ollama provider as a fallback.
    7. **Comment posting** *(optional, controlled by ``add_comments``)* —
       reopens each ``.tex`` file in the editor and posts all findings plus a
       consolidated reference-error summary as Overleaf comments.

    The browser session is always closed in a ``finally`` block regardless of
    whether the pipeline succeeds or raises an exception.

    Args:
        overleaf_url: Full Overleaf project URL
            (e.g. ``https://www.overleaf.com/project/<id>``).
        add_comments: When ``True`` (the default), findings and reference
            errors are posted as comments back into the Overleaf editor.
            Set to ``False`` to perform a dry-run review without modifying
            the project.

    Returns:
        A ``PipelineResult`` containing the number of files and sections
        processed, counts of posted/failed comments, all AI findings, and
        the full list of reference validation results.

    Raises:
        Exception: Any unhandled exception from the browser, LLM, or
            reference-validation layers is re-raised after the browser
            session is closed and an error message is logged.
    """
    t0 = time.monotonic()
    _log(f"starting — url={overleaf_url} add_comments={add_comments}")

    _log("launching authenticated browser session...")
    session = await overleaf.launch_authenticated_session(overleaf_url)
    _log(f"browser ready ({time.monotonic()-t0:.1f}s)")

    state = _PipelineState()

    try:
        _log("listing project files...")
        all_files = await overleaf.list_project_files(session.page)
        tex_files = [f for f in all_files if f.lower().endswith(".tex")]
        bib_files = [f for f in all_files if f.lower().endswith(".bib")]
        _log(f"found {len(tex_files)} .tex, {len(bib_files)} .bib: {all_files}")

        # Load project text once so later stages can analyze from memory rather
        # than repeatedly navigating the Overleaf UI.
        tex_contents: dict[str, str] = {}
        for tex_name in tex_files:
            _log(f"reading {tex_name}...")
            try:
                tex_contents[tex_name] = await overleaf.open_file(session.page, tex_name)
                _log(f"  {tex_name}: {len(tex_contents[tex_name])} chars")
            except Exception as exc:
                _log(f"  FAILED to read {tex_name}: {exc}")

        if bib_files:
            for bib_name in bib_files:
                _log(f"reading {bib_name}...")
                try:
                    bib_text = await overleaf.open_file(session.page, bib_name)
                    parsed = parse_bib(bib_text)
                    state.bib_refs.extend(parsed)
                    _log(f"  {bib_name}: {len(parsed)} entries")
                except Exception as exc:
                    _log(f"  FAILED to read {bib_name}: {exc}")
        else:
            for tex in tex_contents.values():
                state.inline_refs.extend(parse_inline_bibitems(tex))
            _log(f"inline bibitems scraped: {len(state.inline_refs)}")

        # Prefer .bib references when present; inline \\bibitem parsing is the
        # compatibility path for simpler LaTeX projects.
        all_refs = state.bib_refs or state.inline_refs
        _log(f"validating {len(all_refs)} references via Crossref...")
        state.ref_checks = await validate_references(all_refs)
        state.invalid_keys = {c.citation_key for c in state.ref_checks if c.status == "invalid"}
        _log(f"ref validation done: {len(state.invalid_keys)} invalid, {sum(1 for c in state.ref_checks if c.status=='valid')} valid")

        from core.config import settings
        _log(f"LLM provider: {settings.ai_provider}")

        # Shared paper memory gives each section review some awareness of what
        # earlier sections already established.
        memory = PaperMemory()
        total_sections = sum(len(parse_sections(tex, name)) for name, tex in tex_contents.items())
        section_idx = 0
        for tex_name, tex in tex_contents.items():
            sections = parse_sections(tex, tex_name)
            for section in sections:
                section_idx += 1
                _log(f"reviewing section {section_idx}/{total_sections}: {section.title!r} ({len(section.body)} chars)")
                invalid_in_section = _invalid_refs_cited_in(
                    section.body, state.ref_checks, state.invalid_keys
                )
                review = await review_section(
                    section.title,
                    section.body,
                    memory,
                    invalid_in_section,
                )
                if review.failed:
                    _log(f"  section {section.title!r} FAILED (will retry with Ollama)")
                else:
                    _log(f"  section {section.title!r}: {len(review.findings)} findings")
                state.section_tasks.append(
                    _SectionTask(section=section, invalid_refs=invalid_in_section, review=review)
                )
                if not review.failed:
                    memory = await update_memory(memory, review)

        failed_count = sum(1 for t in state.section_tasks if t.review and t.review.failed)
        if failed_count:
            _log(f"retrying {failed_count} failed section(s) with Ollama...")
            for task in state.section_tasks:
                if task.review and task.review.failed:
                    _log(f"  ollama retry: {task.section.title!r}")
                    retry = await review_section(
                        task.section.title,
                        task.section.body,
                        memory,
                        task.invalid_refs,
                        use_ollama=True,
                    )
                    task.review = retry
                    if not retry.failed:
                        memory = await update_memory(memory, retry)
                        _log(f"    retry OK: {len(retry.findings)} findings")
                    else:
                        _log(f"    retry FAILED: {task.section.title!r}")

        sections_failed = sum(1 for t in state.section_tasks if t.review and t.review.failed)
        all_findings: list[Finding] = []
        for task in state.section_tasks:
            if not task.review or task.review.failed:
                continue
            all_findings.extend(task.review.findings)

        _log(f"review complete: {len(all_findings)} total findings, {sections_failed} sections failed")

        if add_comments:
            # Comments are generated from section findings, but posted in
            # file-order because the Overleaf editor operates on one open file
            # at a time.
            _log("posting comments to Overleaf...")
            for tex_name in tex_contents:
                cited_in_file = _invalid_refs_cited_in(
                    tex_contents[tex_name], state.ref_checks, state.invalid_keys
                )
                if not cited_in_file:
                    continue
                try:
                    await overleaf.open_file(session.page, tex_name)
                except Exception:
                    continue
                summary_lines = [f"- {c.citation_key}: {c.reason}" for c in cited_in_file]
                summary = Finding(
                    tag="REFERENCE",
                    quote="",
                    message="Crossref flagged the following references as invalid:\n"
                    + "\n".join(summary_lines),
                    suggestion="Verify each citation against the original source.",
                )
                await _post_finding(session.page, summary, "Document", state)

            current_file = None
            for task in state.section_tasks:
                if not task.review or task.review.failed:
                    continue
                if task.section.file_name != current_file:
                    try:
                        await overleaf.open_file(session.page, task.section.file_name)
                        current_file = task.section.file_name
                    except Exception:
                        continue
                for finding in task.review.findings:
                    await _post_finding(session.page, finding, task.section.title, state)

            _log(f"comments done: posted={state.comments_posted} failed={state.comments_failed}")

        elapsed = time.monotonic() - t0
        _log(f"pipeline finished in {elapsed:.1f}s")

        return PipelineResult(
            files_processed=len(tex_contents),
            sections_processed=len(state.section_tasks),
            sections_failed=sections_failed,
            comments_posted=state.comments_posted,
            comments_failed=state.comments_failed,
            findings=all_findings,
            reference_checks=state.ref_checks,
        )
    except Exception as exc:
        _log(f"pipeline ERROR: {exc}")
        raise
    finally:
        _log("closing browser...")
        await session.close()
