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

from models.schemas import AuthorInfo, DocumentMetadata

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

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


def _braced_content(text: str, pos: int) -> str:
    """Return content inside balanced braces; pos must point at the opening '{'."""
    depth, buf = 0, []
    for ch in text[pos:]:
        if ch == "{":
            if depth:
                buf.append(ch)
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                break
            buf.append(ch)
        else:
            buf.append(ch)
    return "".join(buf)


def _clean_name(text: str) -> str:
    """Strip LaTeX markup and return plain text name."""
    text = re.sub(r"\\thanks\{[^}]*\}", "", text)
    text = re.sub(r"\\IEEEauthorblockN\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\IEEEauthorblockA\{[^}]*\}", "", text)
    text = re.sub(r"\\[a-zA-Z]+\*?\{[^}]*\}", "", text)
    text = re.sub(r"\\[a-zA-Z]+", "", text)
    text = re.sub(r"[{}\^_~\\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_authors(latex_text: str) -> list[AuthorInfo]:
    # ── Find raw \author{...} block (handle nested braces) ─────────────────
    m = re.search(r"\\author\s*\{", latex_text)
    if not m:
        return []
    raw_block = _braced_content(latex_text, m.end() - 1)

    # ── Strategy A: ACM multi-\author pattern (one \author{} per person) ──────
    # Only activate when there are ≥2 separate \author{} commands AND at least
    # one is immediately followed by \email{}, which confirms ACM-style formatting.
    all_author_cmds = list(re.finditer(r"\\author\s*\{([^}]+)\}", latex_text))
    if len(all_author_cmds) >= 2:
        acm_pairs: list[AuthorInfo] = []
        for am in all_author_cmds:
            name = _clean_name(am.group(1))
            if not name:
                continue
            after = latex_text[am.end():]
            em = re.search(r"\\email\s*\{([^}]+)\}", after[:300])
            email = em.group(1).strip() if em else ""
            acm_pairs.append(AuthorInfo(name=name, email=email))
        if any(a.email for a in acm_pairs):
            return acm_pairs

    # ── Strategy B: IEEE \IEEEauthorblockN + \IEEEauthorblockA ─────────────
    ieee_pairs: list[AuthorInfo] = []
    ieee_blocks = list(re.finditer(r"\\IEEEauthorblockN\{([^}]+)\}", latex_text))
    for bm in ieee_blocks:
        name = _clean_name(bm.group(1))
        if not name:
            continue
        after = latex_text[bm.end():]
        aff_m = re.search(r"\\IEEEauthorblockA\{([^}]+)\}", after[:500])
        email = ""
        if aff_m:
            email_m = _EMAIL_RE.search(aff_m.group(1))
            email = email_m.group(0) if email_m else ""
        ieee_pairs.append(AuthorInfo(name=name, email=email))
    if ieee_pairs:
        return ieee_pairs

    # ── Strategy C: split \author block by \and / \\ and pull inline emails ─
    parts = re.split(r"\\and\b", raw_block)
    result: list[AuthorInfo] = []
    for part in parts:
        # Each part may contain multiple lines; try to get name and email
        lines = [ln.strip() for ln in re.split(r"\\\\", part) if ln.strip()]
        name_raw = lines[0] if lines else part
        name = _clean_name(name_raw)
        if not name:
            continue
        # Look for email anywhere in this author chunk
        email_m = _EMAIL_RE.search(part)
        # Also check \thanks{} for email
        thanks_m = re.search(r"\\thanks\{([^}]*)\}", part)
        if not email_m and thanks_m:
            email_m = _EMAIL_RE.search(thanks_m.group(1))
        email = email_m.group(0) if email_m else ""
        result.append(AuthorInfo(name=name, email=email))

    return result


def extract_document_metadata(latex_text: str) -> DocumentMetadata:
    title_match = re.search(r"\\title\{([^}]*)\}", latex_text, re.DOTALL)
    title = title_match.group(1).strip() if title_match else None

    authors = _extract_authors(latex_text)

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
