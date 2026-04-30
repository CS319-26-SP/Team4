# (at the top of the file)
import re
from dataclasses import dataclass
from typing import Sequence

SECTION_PROMPTS: dict[str, str] = {
    "abstract": "Verify length is 150-250 words. Flag jargon and claims not supported in the paper body.",
    "introduction": "Check for clear problem statement, gap analysis, and explicit contribution list.",
    "related work": "Check for missing recent work (2023-2026), fair comparison, and proper taxonomy.",
    "methodology": "Check reproducibility: Are hyperparameters listed? Is training setup detailed? Are equations well-defined?",
    "experiments": "Check for statistical significance tests, fair baselines, ablation studies, and metric clarity.",
    "conclusion": "Flag any new claims not supported by the body. Check for strong vs. warranted conclusions.",
}

from models.schemas import DocumentMetadata

@dataclass(slots=True)
class SectionChunk:
    text: str
    section_name: str
    file_name: str
    start_line_in_file: int

SECTION_HEADING_RE = re.compile(
    r"^\s*\\(?:chapter|section|subsection|subsubsection|paragraph)\*?\{([^}]*)\}",
    re.IGNORECASE,
)
# Also detect \begin{thebibliography} as a section boundary
BIB_ENV_RE = re.compile(r"^\s*\\begin\{thebibliography\}", re.IGNORECASE)
BEGIN_ENV_RE = re.compile(r"\\begin\{([^}]+)\}")
END_ENV_RE = re.compile(r"\\end\{([^}]+)\}")

def extract_document_metadata(latex_text: str) -> DocumentMetadata:
    title_match = re.search(r"\\title\{([^}]*)\}", latex_text, re.DOTALL)
    title = title_match.group(1).strip() if title_match else None

    authors: list[str] = []
    author_match = re.search(r"\\author\{([^}]*)\}", latex_text, re.DOTALL)
    if author_match:
        raw_authors = author_match.group(1)
        for author in re.split(r"\\\\|\\and|,", raw_authors):
            cleaned = re.sub(r"\s+", " ", author).strip()
            if cleaned:
                authors.append(cleaned)

    abstract_match = re.search(
        r"\\begin\{abstract\}(.*?)\\end\{abstract\}",
        latex_text,
        re.DOTALL | re.IGNORECASE,
    )
    abstract = None
    if abstract_match:
        abstract = re.sub(r"\s+", " ", abstract_match.group(1)).strip()

    return DocumentMetadata(title=title, authors=authors, abstract=abstract)


def extract_keywords(latex_text: str) -> list[str]:
    kw_match = re.search(r"\\keywords\{([^}]*)\}", latex_text, re.DOTALL | re.IGNORECASE)
    if not kw_match:
        return []
    return [p.strip() for p in re.split(r"[,;]", kw_match.group(1)) if p.strip()]


def _iter_section_spans(lines: Sequence[str]) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    current_name = "Document"
    section_start = 1

    for line_number, line in enumerate(lines, start=1):
        match = SECTION_HEADING_RE.match(line)
        if match:
            if line_number > section_start:
                spans.append((current_name, section_start, line_number - 1))
            current_name = match.group(1).strip() or "Document"
            section_start = line_number
            continue

        if BIB_ENV_RE.match(line):
            if line_number > section_start:
                spans.append((current_name, section_start, line_number - 1))
            current_name = "References"
            section_start = line_number

    if lines:
        spans.append((current_name, section_start, len(lines)))

    return spans or [("Document", 1, max(len(lines), 1))]

def _inside_environment_delta(line: str) -> int:
    begins = len(BEGIN_ENV_RE.findall(line))
    ends = len(END_ENV_RE.findall(line))
    return begins - ends

def _find_safe_breakpoints(lines: Sequence[str]) -> set[int]:
    breakpoints: set[int] = set()
    env_depth = 0

    for index, line in enumerate(lines, start=1):
        env_depth += _inside_environment_delta(line)
        env_depth = max(0, env_depth)

        if env_depth == 0 and not line.strip():
            breakpoints.add(index)

    return breakpoints

def _split_section_lines(
    section_lines: Sequence[str],
    section_name: str,
    file_name: str,
    section_start_line: int,
    max_chars: int,
) -> list[SectionChunk]:
    safe_breakpoints = _find_safe_breakpoints(section_lines)
    chunks: list[SectionChunk] = []

    current_lines: list[str] = []
    current_start_line = section_start_line

    def flush_chunk() -> None:
        if not current_lines:
            return

        chunk_text = "\n".join(current_lines).strip("\n")
        if not chunk_text.strip():
            return

        chunks.append(
            SectionChunk(
                text=chunk_text,
                section_name=section_name or "Document",
                file_name=file_name,
                start_line_in_file=current_start_line,
            )
        )

    for index, line in enumerate(section_lines, start=1):
        if not current_lines:
            current_start_line = section_start_line + index - 1

        candidate_lines = [*current_lines, line]
        candidate_text = "\n".join(candidate_lines)

        if current_lines and len(candidate_text) > max_chars and (index - 1) in safe_breakpoints:
            flush_chunk()
            current_lines = []
            current_start_line = section_start_line + index - 1

        current_lines.append(line)

    flush_chunk()
    return chunks

def chunk_by_sections(latex_text: str, max_chars: int = 4000, file_name: str = "main.tex") -> list[SectionChunk]:
    lines = latex_text.splitlines()
    if not lines:
        return [SectionChunk(text="", section_name="Document", file_name=file_name, start_line_in_file=1)]

    chunks: list[SectionChunk] = []
    for section_name, start_line, end_line in _iter_section_spans(lines):
        section_lines = lines[start_line - 1 : end_line]
        split_chunks = _split_section_lines(
            section_lines=section_lines,
            section_name=section_name,
            file_name=file_name,
            section_start_line=start_line,
            max_chars=max_chars,
        )
        chunks.extend(split_chunks)

    if not chunks:
        return [
            SectionChunk(
                text=latex_text,
                section_name="Document",
                file_name=file_name,
                start_line_in_file=1,
            )
        ]

    return chunks

def strip_generated_review_comments(latex_text: str) -> str:
    cleaned_lines = []
    for line in latex_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("% FINDING") or stripped.startswith("% Suggestion:"):
            continue
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines)
