"""Reference parser + Crossref validator."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from models.schemas import ReferenceCheck
from services.crossref_client import CrossrefLookupResult, crossref_client, search_bibliographic


@dataclass
class ParsedRef:
    """A structured representation of a single bibliography entry.

    Attributes:
        citation_key: The BibTeX citation key (e.g. ``Smith2020``).
        raw: The full raw source text of the entry, used for display and fallback
            matching when structured fields are absent.
        title: The paper title extracted from the entry, or ``None`` if not found.
        authors: List of author strings in the format found in the source (e.g.
            ``"Smith, John"`` or ``"John Smith"``), or ``None`` if not found.
        year: Four-digit publication year, or ``None`` if not parseable.
    """

    citation_key: str
    raw: str
    title: str | None = None
    authors: list[str] | None = None
    year: int | None = None


_BIB_ENTRY_RE = re.compile(r"@\w+\s*\{\s*([^,]+),(.+?)\n\}", re.DOTALL)
_BIB_FIELD_RE = re.compile(r"(\w+)\s*=\s*[\{\"](.+?)[\}\"]\s*,?", re.DOTALL)
_BIBITEM_RE = re.compile(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}([^\\]+)")


def parse_bib(bib_text: str) -> list[ParsedRef]:
    """Parse a BibTeX ``.bib`` file into a list of structured references.

    Scans the input for ``@type{key, fields}`` blocks using a tolerant regex
    that recovers gracefully from minor formatting noise (extra whitespace,
    missing trailing commas, etc.). Each matching block is decoded into a
    ``ParsedRef`` with ``title``, ``authors``, and ``year`` extracted from
    the BibTeX field map.

    Args:
        bib_text: Raw string content of the ``.bib`` file.

    Returns:
        List of ``ParsedRef`` objects, one per bibliography entry found. Returns
        an empty list when no valid entries are detected.
    """
    refs: list[ParsedRef] = []
    for match in _BIB_ENTRY_RE.finditer(bib_text):
        key = match.group(1).strip()
        body = match.group(2)
        fields: dict[str, str] = {}
        for fm in _BIB_FIELD_RE.finditer(body):
            fields[fm.group(1).lower()] = fm.group(2).strip()
        year_str = fields.get("year", "")
        year = int(year_str) if year_str.isdigit() else None
        title = fields.get("title", "").strip().strip("{}")
        authors_str = fields.get("author", "")
        authors = [a.strip() for a in re.split(r"\s+and\s+", authors_str) if a.strip()] or None
        refs.append(
            ParsedRef(
                citation_key=key,
                raw=match.group(0),
                title=title or None,
                authors=authors,
                year=year,
            )
        )
    return refs


def parse_inline_bibitems(tex_text: str) -> list[ParsedRef]:
    r"""Parse inline ``\bibitem`` entries from a LaTeX ``.tex`` file.

    Used as a fallback when no separate ``.bib`` file is available. Matches
    ``\bibitem[label]{key}`` blocks and treats the following free-form text
    body (up to the next ``\`` command) as the raw reference string. A year
    is heuristically extracted by searching for a four-digit year pattern in
    the range 1900–2099. The first 200 characters of the body are used as a
    proxy title for Crossref matching.

    Args:
        tex_text: Full string content of the ``.tex`` source file.

    Returns:
        List of ``ParsedRef`` objects, one per ``\bibitem`` entry found.
        Returns an empty list when no ``\bibitem`` entries are present.
    """
    refs: list[ParsedRef] = []
    for m in _BIBITEM_RE.finditer(tex_text):
        key = m.group(1).strip()
        body = re.sub(r"\s+", " ", m.group(2)).strip()
        year_match = re.search(r"\b(19|20)\d{2}\b", body)
        year = int(year_match.group(0)) if year_match else None
        refs.append(ParsedRef(citation_key=key, raw=body, title=body[:200], year=year))
    return refs


def _author_surname(author: str) -> str:
    """Extract the last name (surname) from an author string.

    Handles two common author formats:

    * **Comma-separated** (``"Smith, John"``): returns the token before the
      first comma, lowercased.
    * **Space-separated** (``"John Smith"``): returns the final whitespace-
      delimited token, lowercased.

    Args:
        author: A single author string in either ``"Surname, Given"`` or
            ``"Given Surname"`` format.

    Returns:
        Lowercased surname string, or an empty string if ``author`` is blank.
    """
    if "," in author:
        return author.split(",", 1)[0].strip().lower()
    return author.strip().split()[-1].lower() if author.strip() else ""


async def _crossref_lookup(client, ref: ParsedRef) -> CrossrefLookupResult:
    """Query the Crossref REST API for a single bibliography reference.

    Uses the reference title as the bibliographic search query. References
    without a title are returned immediately as ``not_found`` without
    consuming a network request.

    Args:
        client: An active ``httpx.AsyncClient`` instance (obtained from the
            ``crossref_client()`` context manager).
        ref: The parsed reference to look up.

    Returns:
        A ``CrossrefLookupResult`` with ``status="not_found"`` when the
        reference has no title, otherwise the result from
        ``search_bibliographic()`` (which may be ``"ok"``, ``"not_found"``,
        or ``"unverified"``).
    """
    if not ref.title:
        return CrossrefLookupResult(status="not_found")
    return await search_bibliographic(client, ref.title, rows=3)


def _evaluate_match(ref: ParsedRef, lookup: CrossrefLookupResult) -> ReferenceCheck:
    """Score the similarity between a local bib entry and a Crossref result.

    Applies a multi-stage validation pipeline:

    1. **Unverified / not found** — propagates the upstream status directly.
    2. **Title similarity** — requires a ``rapidfuzz.fuzz.ratio`` score of at
       least 85 between the local title and the Crossref hit title (both
       lowercased).
    3. **Author surname overlap** — when both the local entry and the Crossref
       hit list authors, at least one surname must match (case-insensitive).
    4. **Year proximity** — when both sides supply a year, they must agree
       within ±1 year.

    All four checks must pass for a reference to receive ``status="valid"``.
    Any single failure produces ``status="invalid"`` with an explanatory
    reason string.

    Args:
        ref: The locally parsed bibliography entry.
        lookup: The result returned by ``_crossref_lookup()`` for this entry.

    Returns:
        A ``ReferenceCheck`` with one of the following statuses:

        * ``"valid"`` — all checks passed; ``matched_doi`` is populated when
          available.
        * ``"invalid"`` — at least one check failed; ``reason`` describes the
          first failure encountered.
        * ``"unverified"`` — the Crossref lookup itself was inconclusive (e.g.
          rate-limited or network error).
    """
    if lookup.status == "unverified":
        return ReferenceCheck(
            citation_key=ref.citation_key,
            raw_entry=ref.raw[:300],
            status="unverified",
            reason=lookup.reason,
        )

    if lookup.status != "ok" or lookup.item is None:
        return ReferenceCheck(
            citation_key=ref.citation_key,
            raw_entry=ref.raw[:300],
            status="invalid",
            reason="No Crossref result for this title",
        )

    hit = lookup.item
    hit_title = " ".join(hit.get("title") or []).strip()
    title_score = fuzz.ratio((ref.title or "").lower(), hit_title.lower()) if hit_title else 0
    if title_score < 85:
        return ReferenceCheck(
            citation_key=ref.citation_key,
            raw_entry=ref.raw[:300],
            status="invalid",
            reason=f"Title similarity {title_score} < 85 (Crossref top hit: {hit_title!r})",
            matched_doi=hit.get("DOI"),
        )

    if ref.authors:
        hit_authors = hit.get("author") or []
        hit_surnames = {(a.get("family") or "").lower() for a in hit_authors}
        ref_surnames = {_author_surname(a) for a in ref.authors}
        if hit_surnames and ref_surnames and not (hit_surnames & ref_surnames):
            return ReferenceCheck(
                citation_key=ref.citation_key,
                raw_entry=ref.raw[:300],
                status="invalid",
                reason="No author surname overlap with Crossref hit",
                matched_doi=hit.get("DOI"),
            )

    if ref.year:
        date_parts = (
            (hit.get("issued") or {}).get("date-parts")
            or (hit.get("published-print") or {}).get("date-parts")
            or (hit.get("published-online") or {}).get("date-parts")
            or [[None]]
        )
        hit_year = date_parts[0][0] if date_parts and date_parts[0] else None
        if hit_year and abs(int(hit_year) - ref.year) > 1:
            return ReferenceCheck(
                citation_key=ref.citation_key,
                raw_entry=ref.raw[:300],
                status="invalid",
                reason=f"Year mismatch (ref {ref.year} vs Crossref {hit_year})",
                matched_doi=hit.get("DOI"),
            )

    return ReferenceCheck(
        citation_key=ref.citation_key,
        raw_entry=ref.raw[:300],
        status="valid",
        matched_doi=hit.get("DOI"),
    )


async def validate_references(refs: list[ParsedRef]) -> list[ReferenceCheck]:
    """Validate a list of parsed references against the Crossref database.

    Iterates over every ``ParsedRef``, looks each one up via the Crossref
    bibliographic search API, and evaluates the match quality. Results are
    de-duplicated through an in-process title-keyed cache so that repeated
    references to the same paper only consume one network round-trip.

    All requests are made through a single shared ``httpx.AsyncClient``
    session (managed by ``crossref_client()``) to benefit from HTTP
    keep-alive connection reuse.

    Args:
        refs: List of ``ParsedRef`` objects produced by ``parse_bib()`` or
            ``parse_inline_bibitems()``.

    Returns:
        List of ``ReferenceCheck`` results in the same order as the input.
        Returns an empty list immediately when ``refs`` is empty.
    """
    if not refs:
        return []

    cache: dict[str, CrossrefLookupResult] = {}
    async with crossref_client() as client:
        results: list[ReferenceCheck] = []
        for ref in refs:
            cache_key = ref.title or ref.raw
            lookup = cache.get(cache_key)
            if lookup is None:
                lookup = await _crossref_lookup(client, ref)
                cache[cache_key] = lookup
            results.append(_evaluate_match(ref, lookup))
        return results
