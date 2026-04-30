"""Section parser: split a .tex file into ordered review units (preamble/abstract/intro/sections)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.config import settings


@dataclass
class Section:
    title: str
    body: str
    file_name: str
    chunk_index: int = 0
    chunk_count: int = 1
    children: list["Section"] = field(default_factory=list)


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _split_at_paragraphs(title: str, body: str, file_name: str, threshold: int) -> list[Section]:
    paragraphs = re.split(r"\n\s*\n", body)
    if len(paragraphs) <= 1:
        return [Section(title=title, body=body, file_name=file_name)]

    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for para in paragraphs:
        para_tokens = _approx_tokens(para)
        if current and current_tokens + para_tokens > threshold:
            chunks.append("\n\n".join(current))
            current = [para]
            current_tokens = para_tokens
        else:
            current.append(para)
            current_tokens += para_tokens
    if current:
        chunks.append("\n\n".join(current))

    if len(chunks) == 1:
        return [Section(title=title, body=chunks[0], file_name=file_name)]

    return [
        Section(
            title=title,
            body=chunk,
            file_name=file_name,
            chunk_index=i,
            chunk_count=len(chunks),
        )
        for i, chunk in enumerate(chunks)
    ]


_SECTION_RE = re.compile(r"^\s*\\section\*?\{([^}]*)\}", re.MULTILINE)
_ABSTRACT_RE = re.compile(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", re.DOTALL)


def parse_sections(tex: str, file_name: str) -> list[Section]:
    """
    Split tex into review units in document order:
      1. Abstract block (if any) — separate unit titled 'Abstract'
      2. Pre-section content after the abstract — 'Introduction (preamble)'
      3. Each top-level \\section{} as its own unit

    Sections exceeding the token threshold are split at paragraph boundaries.
    """
    units: list[tuple[str, str]] = []

    abstract_match = _ABSTRACT_RE.search(tex)
    if abstract_match:
        units.append(("Abstract", abstract_match.group(1).strip()))

    section_matches = list(_SECTION_RE.finditer(tex))

    pre_start = abstract_match.end() if abstract_match else 0
    pre_end = section_matches[0].start() if section_matches else len(tex)
    preamble = tex[pre_start:pre_end].strip()
    if preamble and len(preamble) > 80:
        units.append(("Introduction (preamble)", preamble))

    for i, m in enumerate(section_matches):
        title = m.group(1).strip() or f"Section {i + 1}"
        start = m.end()
        end = section_matches[i + 1].start() if i + 1 < len(section_matches) else len(tex)
        body = tex[start:end].strip()
        if body:
            units.append((title, body))

    if not units:
        return [Section(title="Document", body=tex.strip(), file_name=file_name)]

    threshold = settings.section_split_token_threshold
    out: list[Section] = []
    for title, body in units:
        if _approx_tokens(body) <= threshold:
            out.append(Section(title=title, body=body, file_name=file_name))
        else:
            out.extend(_split_at_paragraphs(title, body, file_name, threshold))
    return out
