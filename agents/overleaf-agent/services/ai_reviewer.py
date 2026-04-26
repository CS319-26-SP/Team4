import asyncio
import json
import re
from dataclasses import dataclass
from typing import Sequence

from services.ai_provider import ai_provider
from services.latex_processor import (
    SectionChunk,
    chunk_by_sections,
    extract_document_metadata,
    strip_generated_review_comments,
    SECTION_PROMPTS,
)
from models.schemas import DocumentMetadata, ReviewResult
from services.anchor_utils import is_anchor_unique, refine_anchor_text
from services.crossref_checker import validate_crossrefs
from services.json_utils import extract_json_object
from services.paper_info import save_paper_info
from services.reference_checker import check_references


def _build_global_state_prompt(latex_text: str) -> str:
    return f"""You are a Senior Peer Reviewer for LaTeX scientific documents.

Your goal is to extract the document's global state before reviewing sections.

Protocol:
- Scan the entire document once.
- Extract global constants that later sections may rely on.
- Focus on:
  - defined variables and their values
  - budgets, totals, or limits
  - constraints, thresholds, or ranges
  - primary acronyms and their expansions
  - key entities, claims, datasets, and units
- Return JSON only.
- Keep the output concise and precise.

Required JSON format:
{{
  "global_constants": [
    {{
      "name": "Variable or concept name",
      "value": "Associated value or definition",
      "anchor_text": "Exact text snippet from the document"
    }}
  ],
  "budgets_and_limits": [
    {{
      "name": "Budget or limit name",
      "value": "Associated value",
      "anchor_text": "Exact text snippet from the document"
    }}
  ],
  "constraints": [
    {{
      "name": "Constraint name",
      "value": "Constraint details",
      "anchor_text": "Exact text snippet from the document"
    }}
  ],
  "acronyms": [
    {{
      "name": "Acronym",
      "value": "Expansion or meaning",
      "anchor_text": "Exact text snippet from the document"
    }}
  ],
  "key_claims": [
    {{
      "name": "Claim or result",
      "value": "Short summary",
      "anchor_text": "Exact text snippet from the document"
    }}
  ]
}}

Document:
{latex_text}

JSON response:"""


def _number_chunk_lines(latex_chunk: str, start_line: int) -> str:
    numbered_lines = []
    for index, line in enumerate(latex_chunk.splitlines(), start=start_line):
        numbered_lines.append(f"{index:04d}: {line}")
    return "\n".join(numbered_lines)


def _resolve_section_prompt(section_name: str) -> str:
    normalized = (section_name or "").strip().lower()
    for key, value in SECTION_PROMPTS.items():
        if key in normalized:
            return value
    return "Apply strict technical review with emphasis on correctness, reproducibility, and evidence-backed claims."


def _build_review_prompt_with_global_state(
    latex_chunk: str,
    chunk_label: str,
    file_name: str,
    start_line: int,
    chunk_index: int,
    chunk_total: int,
    global_state: dict,
    document_metadata: DocumentMetadata,
) -> str:
    numbered_chunk = _number_chunk_lines(latex_chunk, start_line)
    section_specific_instruction = _resolve_section_prompt(chunk_label)
    return f"""You are a Senior Peer Reviewer for LaTeX scientific documents.

You are reviewing the section \"{chunk_label}\" from file \"{file_name}\" (starting at line {start_line}).

Your goal is to find logical, mathematical, and structural inconsistencies.

System Instruction:
- Review the chunk against the document-wide global state.
- Use the metadata and global constants as your reference memory.
- Be strict about contradictions, arithmetic mismatches, unit errors, and claims that do not match the evidence.
- Section-specific guidance: {section_specific_instruction}

Protocol:
Initial Scan (The Global State):
- Use the provided global state as document-wide memory.

Recursive Partitioning:
- If the document is too long for a single-pass logical check, review each chunk independently.

The Audit (Per Part):
- Cross-reference the text against the global state.
- Flag HIGH priority findings if you detect:
  - arithmetic mismatches
  - physical contradictions
  - data/table conflicts
  - unit conversion errors
  - inconsistent definitions or constraints
- Also report important grammar, clarity, and structural issues if they affect correctness.

Output rules:
- Return JSON only.
- Each finding must include:
  - issue
  - suggestion
  - severity
  - anchor_text
  - section_name
    - target_file
- Also include line_hint as the 1-based line number shown in the chunk below whenever the issue can be located on a line.
- If the issue spans multiple lines, use the first line where the mistake appears.
- Anchor text must be copied from the chunk.
- Keep anchor_text short and exact, ideally 4 to 12 words.
- Prefer a short phrase that appears verbatim on the target line.
- Prefer one finding per issue.
- Avoid duplicates across chunks.
- If the chunk has no meaningful issues, return empty arrays.
- Suggestion quality requirements:
    - Start with an imperative verb (e.g., "Replace", "Define", "Quantify", "Cite").
    - Be directly actionable and specific to the identified issue.
    - Include concrete replacement wording when possible.
    - Avoid generic phrases like "improve clarity" without explicit edits.

Global state:
{json.dumps(global_state, indent=2, ensure_ascii=False)}

Document metadata:
{json.dumps(document_metadata.model_dump(), indent=2, ensure_ascii=False)}

Required JSON format:
{{
  "overall_score": 85,
  "major_issues": ["Issue 1", "Issue 2"],
  "typos": ["typo1", "typo2"],
  "findings": [
    {{
      "issue": "Description",
      "suggestion": "Fix",
      "severity": "high",
      "anchor_text": "Exact text from the document",
      "section_name": "Section Name",
            "target_file": "{file_name}",
      "line_hint": 12
    }}
  ]
}}

Chunk {chunk_index} of {chunk_total}
Chunk label: {chunk_label}

Document chunk with line numbers:
{numbered_chunk}

JSON response:"""


def _merge_review_results(results: list[dict]) -> dict:
    if not results:
        return {"overall_score": 0, "major_issues": [], "typos": [], "findings": []}

    score_total = 0
    score_count = 0
    major_issues: list[str] = []
    typos: list[str] = []
    findings: list[dict] = []
    seen_findings: set[tuple[str, str]] = set()
    seen_issues: set[str] = set()
    seen_typos: set[str] = set()

    for result in results:
        score = result.get("overall_score")
        if isinstance(score, int):
            score_total += score
            score_count += 1

        for issue in result.get("major_issues", []) or []:
            if issue not in seen_issues:
                major_issues.append(issue)
                seen_issues.add(issue)

        for typo in result.get("typos", []) or []:
            if typo not in seen_typos:
                typos.append(typo)
                seen_typos.add(typo)

        for finding in result.get("findings", []) or []:
            issue_key = str(finding.get("issue", "")).strip().lower()
            anchor_key = str(finding.get("anchor_text", "")).strip().lower()
            key = (issue_key, anchor_key)
            if issue_key and key not in seen_findings:
                findings.append(finding)
                seen_findings.add(key)

    overall_score = round(score_total / score_count) if score_count else 0
    return {
        "overall_score": overall_score,
        "major_issues": major_issues,
        "typos": typos,
        "findings": findings,
    }


def _empty_chunk_result() -> dict:
    return {
        "file_name": "main.tex",
        "start_line": 1,
        "overall_score": 0,
        "major_issues": [],
        "typos": [],
        "findings": [],
    }


def _normalize_severity_value(value: str) -> str:
    normalized = (value or "").strip().lower()
    mapping = {
        "high": "major",
        "medium": "minor",
        "low": "suggestion",
    }
    return mapping.get(normalized, normalized if normalized in {"critical", "major", "minor", "suggestion"} else "minor")


def _normalize_finding_shape(finding: dict, file_name: str, start_line: int, section_name: str) -> dict:
    normalized = dict(finding)
    normalized["severity"] = _normalize_severity_value(str(normalized.get("severity", "minor")))
    normalized["target_file"] = str(normalized.get("target_file") or file_name)
    normalized["section_name"] = str(normalized.get("section_name") or section_name)

    line_hint = normalized.get("line_hint")
    if isinstance(line_hint, int) and line_hint >= 1:
        if line_hint < start_line:
            normalized["line_hint"] = start_line + line_hint - 1
    else:
        normalized["line_hint"] = None

    return normalized


def _line_hint_from_anchor(chunk_text: str, anchor_text: str, chunk_start_line: int) -> int | None:
    if not chunk_text or not anchor_text:
        return None

    match = re.search(re.escape(anchor_text), chunk_text, flags=re.IGNORECASE)
    if not match:
        return None

    line_offset = chunk_text[: match.start()].count("\n")
    return chunk_start_line + line_offset


def _refine_chunk_findings(findings: list[dict], chunk: SectionChunk) -> list[dict]:
    refined: list[dict] = []
    for finding in findings:
        anchor_text = str(finding.get("anchor_text") or "").strip()
        improved_anchor = refine_anchor_text(chunk.text, anchor_text)
        finding["anchor_text"] = improved_anchor

        if not is_anchor_unique(chunk.text, improved_anchor):
            if not finding.get("line_hint"):
                finding["line_hint"] = _line_hint_from_anchor(chunk.text, improved_anchor or anchor_text, chunk.start_line_in_file)

        refined.append(finding)

    return refined


def _improve_suggestion_text(issue: str, suggestion: str, anchor_text: str) -> str:
    cleaned_issue = (issue or "").strip()
    cleaned_suggestion = (suggestion or "").strip()
    cleaned_anchor = (anchor_text or "").strip()

    if not cleaned_suggestion:
        if cleaned_anchor:
            return f"Rewrite the passage containing '{cleaned_anchor}' to resolve: {cleaned_issue}."
        return f"Revise this section to resolve: {cleaned_issue}."

    generic_markers = [
        "improve clarity",
        "be clearer",
        "fix this",
        "correct this",
        "make this better",
        "revise this",
    ]
    lowered = cleaned_suggestion.lower()

    if any(marker in lowered for marker in generic_markers) and cleaned_issue:
        return f"{cleaned_suggestion.rstrip('.')} Specifically, implement an explicit edit that resolves: {cleaned_issue}."

    return cleaned_suggestion


def _normalize_finding_suggestions(findings: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for finding in findings or []:
        if not isinstance(finding, dict):
            continue

        issue = str(finding.get("issue", "")).strip()
        suggestion = str(finding.get("suggestion", "")).strip()
        anchor_text = str(finding.get("anchor_text", "")).strip()

        finding["suggestion"] = _improve_suggestion_text(issue, suggestion, anchor_text)
        normalized.append(finding)

    return normalized


async def _extract_global_state(latex_text: str) -> dict:
    prompt = _build_global_state_prompt(latex_text)
    
    try:
        text = await ai_provider.generate_text(prompt)
        return extract_json_object(text)
    except Exception:
        return {
            "global_constants": [],
            "budgets_and_limits": [],
            "constraints": [],
            "acronyms": [],
            "key_claims": [],
        }


async def generate_review_for_files(files: list[tuple[str, str]]) -> dict:
    cleaned_files = [(file_name, strip_generated_review_comments(content)) for file_name, content in files]
    combined_text = "\n\n".join(content for _, content in cleaned_files)

    all_chunks: list[SectionChunk] = []
    for file_name, file_text in cleaned_files:
        all_chunks.extend(chunk_by_sections(file_text, file_name=file_name))

    if not all_chunks:
        all_chunks = [SectionChunk(text="", section_name="Document", file_name="main.tex", start_line_in_file=1)]

    raw_results: list[dict] = []
    global_state = await _extract_global_state(combined_text)
    document_metadata = extract_document_metadata(combined_text)
    save_paper_info(document_metadata)
    reference_findings = await check_references(combined_text)

    for index, chunk in enumerate(all_chunks, start=1):
        prompt = _build_review_prompt_with_global_state(
            chunk.text,
            chunk.section_name,
            chunk.file_name,
            chunk.start_line_in_file,
            index,
            len(all_chunks),
            global_state,
            document_metadata,
        )

        try:
            text = await ai_provider.generate_text(prompt)
        except Exception as e:
            print(f"AI provider error: {e}")
            text = ""

        try:
            parsed = extract_json_object(text)
            parsed["file_name"] = chunk.file_name
            parsed["start_line"] = chunk.start_line_in_file
            findings = parsed.get("findings") or []
            parsed["findings"] = [
                _normalize_finding_shape(
                    finding,
                    file_name=chunk.file_name,
                    start_line=chunk.start_line_in_file,
                    section_name=chunk.section_name,
                )
                for finding in findings
                if isinstance(finding, dict)
            ]
            parsed["findings"] = _refine_chunk_findings(parsed["findings"], chunk)
            validated = ReviewResult.model_validate(parsed)
            raw_results.append(validated.model_dump())
        except Exception as exc:
            print(f"Chunk {index} JSON parse failed, using empty fallback: {exc}")
            print(f"Raw model output preview: {text[:400]}")
            raw_results.append(_empty_chunk_result())

    merged = _merge_review_results(raw_results)
    merged["findings"] = _normalize_finding_suggestions(merged.get("findings", []))

    crossref_findings = validate_crossrefs({file_name: content for file_name, content in cleaned_files})
    existing_keys = {
        (
            str(finding.get("target_file") or ""),
            str(finding.get("anchor_text") or "").lower(),
            str(finding.get("issue") or "").lower(),
        )
        for finding in merged.get("findings", [])
        if isinstance(finding, dict)
    }
    for finding in crossref_findings:
        finding_payload = finding.model_dump()
        key = (
            str(finding_payload.get("target_file") or ""),
            str(finding_payload.get("anchor_text") or "").lower(),
            str(finding_payload.get("issue") or "").lower(),
        )
        if key not in existing_keys:
            merged.setdefault("findings", []).append(finding_payload)
            existing_keys.add(key)

    merged["file_name"] = cleaned_files[0][0] if cleaned_files else "main.tex"
    merged["start_line"] = 1
    merged["document_metadata"] = document_metadata.model_dump()
    merged["reference_findings"] = [finding.model_dump() for finding in reference_findings]
    return merged


async def generate_review(latex_text: str) -> dict:
    return await generate_review_for_files([("main.tex", latex_text)])
