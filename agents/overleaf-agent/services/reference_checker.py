import asyncio
import re
from difflib import SequenceMatcher

from models.schemas import ReferenceFinding
from services.crossref_client import CrossrefLookupResult, crossref_client, lookup_work_by_doi, search_bibliographic


def _strip_latex(text: str) -> str:
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?", " ", text)
    text = re.sub(r"\$[^$]*\$", " ", text)
    text = re.sub(r"[{}]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# \bibitem parser (inline bibliography in .tex)
# ---------------------------------------------------------------------------

def _extract_bibitems(latex_text: str) -> list[tuple[str | None, str]]:
    matches = list(
        re.finditer(
            r"\\bibitem(?:\[[^\]]*\])?\{(?P<key>[^}]+)\}(?P<body>.*?)(?=(?:\\bibitem|\\end\{thebibliography\}|\\bibliography\{|\\end\{document\}|$))",
            latex_text,
            re.DOTALL,
        )
    )
    if not matches:
        return []

    entries: list[tuple[str | None, str]] = []
    for match in matches:
        citation_key = match.group("key").strip()
        body = match.group("body").strip()
        if body:
            entries.append((citation_key, body))
    return entries


def _extract_title_guess(entry_text: str) -> str | None:
    """Guess title from a \\bibitem body (LaTeX formatting clues)."""
    for pattern in [
        r"\\textit\{([^{}]+)\}",
        r"\\emph\{([^{}]+)\}",
        r"“([^”]+)”",
        r"\"([^\"]+)\"",
        r"‘([^’]+)’",
        r"'([^']+)'",
    ]:
        match = re.search(pattern, entry_text)
        if match:
            title = re.sub(r"\s+", " ", match.group(1)).strip()
            if len(title) > 5:
                return title
    return None


# ---------------------------------------------------------------------------
# BibTeX parser (.bib files)
# ---------------------------------------------------------------------------

def _extract_bib_entries(bib_text: str) -> list[tuple[str | None, str]]:
    """Parse BibTeX @type{key, fields} entries into (citation_key, body) pairs."""
    entries = []
    # Split at the start of each @type{ block, skipping comment/string/preamble
    blocks = re.split(r"(?=^@(?!comment|string|preamble)\w)", bib_text, flags=re.MULTILINE | re.IGNORECASE)
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        m = re.match(r"@\w+\s*\{\s*([^,\s]+)\s*,(.*)", block, re.DOTALL | re.IGNORECASE)
        if not m:
            continue
        key = m.group(1).strip()
        body = m.group(2).strip()
        if key and body:
            entries.append((key, body))
    return entries


def _extract_bib_title(body: str) -> str | None:
    """Extract the title field value from a BibTeX entry body."""
    # Handles one level of nesting: title = {{Double braced}} or title = {Single}
    m = re.search(r"\btitle\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}", body, re.IGNORECASE)
    if m:
        title = _strip_latex(m.group(1))
        if len(title) > 5:
            return title
    m = re.search(r'\btitle\s*=\s*"([^"]+)"', body, re.IGNORECASE)
    if m:
        title = _strip_latex(m.group(1))
        if len(title) > 5:
            return title
    return None


def _extract_bib_doi(body: str) -> str | None:
    """Extract the doi field value from a BibTeX entry body."""
    m = re.search(r'\bdoi\s*=\s*[{"]([^}"]+)[}"]', body, re.IGNORECASE)
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# Crossref lookups
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def check_references(latex_text: str, bib_text: str = "") -> list[ReferenceFinding]:
    entries = _extract_bibitems(latex_text)
    is_bibtex = False
    if not entries and bib_text:
        entries = _extract_bib_entries(bib_text)
        is_bibtex = True

    if not entries:
        return []

    cache: dict[str, CrossrefLookupResult] = {}
    findings: list[ReferenceFinding] = [None] * len(entries)  # type: ignore[list-item]

    async def _check_one(idx: int, citation_key: str | None, raw_entry: str) -> None:
        cleaned_entry = _strip_latex(raw_entry)

        if is_bibtex:
            extracted_title = _extract_bib_title(raw_entry)
            doi = _extract_bib_doi(raw_entry)
        else:
            extracted_title = _extract_title_guess(raw_entry)
            doi = None

        # DOI direct lookup — bypass similarity scoring entirely
        if doi:
            result = await lookup_work_by_doi(client, doi)
            if result.status == "ok":
                matched = result.item or {}
                matched_title_list = matched.get("title", [])
                findings[idx] = ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    matched_title=matched_title_list[0] if matched_title_list else None,
                    matched_doi=matched.get("DOI"),
                    matched_url=matched.get("URL"),
                    status="verified",
                    confidence=1.0,
                    reason="DOI verified directly via Crossref.",
                )
            elif result.status == "unverified":
                findings[idx] = ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    status="unverified",
                    confidence=0.0,
                    reason=result.reason,
                )
            else:
                findings[idx] = ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    status="hallucinated",
                    confidence=1.0,
                    reason="DOI not found in Crossref — reference may be incorrect or fabricated.",
                )
            return

        # Title-based search
        query = extracted_title or cleaned_entry
        if not query:
            findings[idx] = ReferenceFinding(
                raw_entry=cleaned_entry,
                citation_key=citation_key,
                extracted_title=None,
                status="hallucinated",
                confidence=1.0,
                reason="Could not parse a usable bibliography entry.",
            )
            return

        if query in cache:
            result = cache[query]
        else:
            result = await search_bibliographic(client, query)
            cache[query] = result

        if result.status == "unverified":
            findings[idx] = ReferenceFinding(
                raw_entry=cleaned_entry,
                citation_key=citation_key,
                extracted_title=extracted_title,
                status="unverified",
                confidence=0.0,
                reason=result.reason,
            )
            return

        matched = result.item
        if result.status != "ok" or not matched:
            findings[idx] = ReferenceFinding(
                raw_entry=cleaned_entry,
                citation_key=citation_key,
                extracted_title=extracted_title,
                status="hallucinated",
                confidence=1.0,
                reason="No matching record found in Crossref.",
            )
            return

        matched_title = matched.get("title", [])
        matched_title_text = matched_title[0] if matched_title else None
        matched_doi = matched.get("DOI")
        matched_url = matched.get("URL")

        title_similarity = _similarity(query, matched_title_text or "")
        if extracted_title:
            title_similarity = max(title_similarity, _similarity(extracted_title, matched_title_text or ""))

        author_similarity = 0.0
        if matched.get("author"):
            first_author = matched["author"][0]
            matched_author_text = " ".join(
                part for part in [first_author.get("given"), first_author.get("family")] if part
            )
            author_similarity = _similarity(cleaned_entry, matched_author_text)

        confidence = round(max(title_similarity, author_similarity), 2)
        if confidence >= 0.6:
            findings[idx] = ReferenceFinding(
                raw_entry=cleaned_entry,
                citation_key=citation_key,
                extracted_title=extracted_title,
                matched_title=matched_title_text,
                matched_doi=matched_doi,
                matched_url=matched_url,
                status="verified",
                confidence=confidence,
                reason="Crossref returned a strong bibliographic match.",
            )
        else:
            findings[idx] = ReferenceFinding(
                raw_entry=cleaned_entry,
                citation_key=citation_key,
                extracted_title=extracted_title,
                matched_title=matched_title_text,
                matched_doi=matched_doi,
                matched_url=matched_url,
                status="hallucinated",
                confidence=confidence,
                reason="Crossref returned no match or a weak match.",
            )

    async with crossref_client() as client:
        await asyncio.gather(
            *(_check_one(i, citation_key, raw_entry) for i, (citation_key, raw_entry) in enumerate(entries))
        )

    return [f for f in findings if f is not None]
