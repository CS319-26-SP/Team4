import re
from difflib import SequenceMatcher

import httpx

from models.schemas import ReferenceFinding


CRX_BASE_URL = "https://api.crossref.org/works"


def _strip_latex(text: str) -> str:
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?", " ", text)
    text = re.sub(r"\$[^$]*\$", " ", text)
    text = re.sub(r"[{}]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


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


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


async def _search_crossref(query: str) -> dict | None:
    async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "sandbox_app/1.0"}) as client:
        response = await client.get(
            CRX_BASE_URL,
            params={
                "query.bibliographic": query,
                "rows": 5,
            },
        )
        response.raise_for_status()
        data = response.json()
        items = data.get("message", {}).get("items", [])
        return items[0] if items else None


async def check_references(latex_text: str) -> list[ReferenceFinding]:
    entries = _extract_bibitems(latex_text)
    findings: list[ReferenceFinding] = []

    for citation_key, raw_entry in entries:
        cleaned_entry = _strip_latex(raw_entry)
        extracted_title = _extract_title_guess(raw_entry)
        query = extracted_title or cleaned_entry

        if not query:
            findings.append(
                ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=None,
                    status="hallucinated",
                    confidence=1.0,
                    reason="Could not parse a usable bibliography entry.",
                )
            )
            continue

        try:
            matched = await _search_crossref(query)
        except Exception as exc:
            findings.append(
                ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    status="uncertain",
                    confidence=0.0,
                    reason=f"Crossref lookup failed: {exc}",
                )
            )
            continue

        if not matched:
            findings.append(
                ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    status="hallucinated",
                    confidence=1.0,
                    reason="No matching record found in Crossref.",
                )
            )
            continue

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
        if confidence < 0.35:
            findings.append(
                ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    matched_title=matched_title_text,
                    matched_doi=matched_doi,
                    matched_url=matched_url,
                    status="hallucinated",
                    confidence=confidence,
                    reason="Crossref returned an unrelated or very weak match.",
                )
            )
        elif confidence < 0.6:
            findings.append(
                ReferenceFinding(
                    raw_entry=cleaned_entry,
                    citation_key=citation_key,
                    extracted_title=extracted_title,
                    matched_title=matched_title_text,
                    matched_doi=matched_doi,
                    matched_url=matched_url,
                    status="uncertain",
                    confidence=confidence,
                    reason="Crossref found a weak match that should be manually verified.",
                )
            )
        else:
            findings.append(
                ReferenceFinding(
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
            )

    return findings
