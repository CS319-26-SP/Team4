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


def _log(msg: str) -> None:
    print(f"[pipeline] {msg}", flush=True)


@dataclass
class _SectionTask:
    section: Section
    invalid_refs: list[ReferenceCheck]
    review: SectionReview | None = None


@dataclass
class _PipelineState:
    bib_refs: list[ParsedRef] = field(default_factory=list)
    inline_refs: list[ParsedRef] = field(default_factory=list)
    ref_checks: list[ReferenceCheck] = field(default_factory=list)
    invalid_keys: set[str] = field(default_factory=set)
    section_tasks: list[_SectionTask] = field(default_factory=list)
    posted_bodies: set[str] = field(default_factory=set)
    comments_posted: int = 0
    comments_failed: int = 0


def _invalid_refs_cited_in(body: str, all_checks: list[ReferenceCheck], invalid_keys: set[str]) -> list[ReferenceCheck]:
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
    """Linear, top-to-bottom run. Browser is closed in finally regardless of outcome."""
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

        all_refs = state.bib_refs or state.inline_refs
        _log(f"validating {len(all_refs)} references via Crossref...")
        state.ref_checks = await validate_references(all_refs)
        state.invalid_keys = {c.citation_key for c in state.ref_checks if c.status == "invalid"}
        _log(f"ref validation done: {len(state.invalid_keys)} invalid, {sum(1 for c in state.ref_checks if c.status=='valid')} valid")

        from core.config import settings
        _log(f"LLM provider: {settings.ai_provider}")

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
