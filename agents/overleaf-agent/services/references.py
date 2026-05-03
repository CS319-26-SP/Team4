"""Reference parser + Crossref validator."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from models.schemas import ReferenceCheck
from services.crossref_client import CrossrefLookupResult, crossref_client, search_bibliographic


@dataclass
class ParsedRef:
    citation_key: str
    raw: str
    title: str | None = None
    authors: list[str] | None = None
    year: int | None = None


_BIB_ENTRY_RE = re.compile(r"@\w+\s*\{\s*([^,]+),(.+?)\n\}", re.DOTALL)
_BIB_FIELD_RE = re.compile(r"(\w+)\s*=\s*[\{\"](.+?)[\}\"]\s*,?", re.DOTALL)
_BIBITEM_RE = re.compile(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}([^\\]+)")


def parse_bib(bib_text: str) -> list[ParsedRef]:
    """Parse a .bib file. Tolerant of minor formatting noise."""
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
    """Fallback: scrape \\bibitem{key} ...rest... entries from a .tex file."""
    refs: list[ParsedRef] = []
    for m in _BIBITEM_RE.finditer(tex_text):
        key = m.group(1).strip()
        body = re.sub(r"\s+", " ", m.group(2)).strip()
        year_match = re.search(r"\b(19|20)\d{2}\b", body)
        year = int(year_match.group(0)) if year_match else None
        refs.append(ParsedRef(citation_key=key, raw=body, title=body[:200], year=year))
    return refs


def _author_surname(author: str) -> str:
    if "," in author:
        return author.split(",", 1)[0].strip().lower()
    return author.strip().split()[-1].lower() if author.strip() else ""


async def _crossref_lookup(client, ref: ParsedRef) -> CrossrefLookupResult:
    if not ref.title:
        return CrossrefLookupResult(status="not_found")
    return await search_bibliographic(client, ref.title, rows=3)


def _evaluate_match(ref: ParsedRef, lookup: CrossrefLookupResult) -> ReferenceCheck:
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
    """Validate a list of refs against Crossref."""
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
