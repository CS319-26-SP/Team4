"""Helpers for refining target text anchors before posting Overleaf comments."""

import re
from typing import Iterable


def is_anchor_unique(chunk_text: str, anchor: str) -> bool:
    """Return True when the anchor appears exactly once in the chunk."""

    if not chunk_text or not anchor:
        return False
    matches = list(re.finditer(re.escape(anchor), chunk_text, flags=re.IGNORECASE))
    return len(matches) == 1


def _find_anchor_matches(chunk_text: str, anchor: str) -> list[re.Match[str]]:
    """Find all case-insensitive occurrences of an anchor in the chunk."""

    if not chunk_text or not anchor:
        return []
    return list(re.finditer(re.escape(anchor), chunk_text, flags=re.IGNORECASE))


def _sentence_bounds(text: str, index: int) -> tuple[int, int]:
    """Approximate the sentence boundaries surrounding a character offset."""

    sentence_enders = re.compile(r"[.!?]\s|\n\n")

    left = 0
    for match in sentence_enders.finditer(text):
        if match.end() <= index:
            left = match.end()
        else:
            break

    right = len(text)
    for match in sentence_enders.finditer(text, pos=index):
        right = match.end()
        break

    return left, right


def _extract_sentence_containing(text: str, anchor: str) -> str:
    """Extract the sentence that contains the first occurrence of the anchor."""

    matches = _find_anchor_matches(text, anchor)
    if not matches:
        return anchor
    left, right = _sentence_bounds(text, matches[0].start())
    return text[left:right].strip()


def _contains_specific_tokens(text: str) -> bool:
    """Prefer anchors that include identifiers, numbers, cites, or refs."""

    if re.search(r"\d", text):
        return True
    if re.search(r"\\cite\{[^}]+\}", text):
        return True
    if re.search(r"\\ref\{[^}]+\}|\\eqref\{[^}]+\}", text):
        return True
    if re.search(r"\b[A-Z][A-Za-z0-9_-]{2,}\b", text):
        return True
    return False


def _word_spans(text: str) -> list[tuple[str, int, int]]:
    """Return non-whitespace tokens with their character spans."""

    return [(match.group(0), match.start(), match.end()) for match in re.finditer(r"\S+", text)]


def _candidate_ngrams_around_anchor(chunk_text: str, anchor: str, n: int = 5) -> Iterable[str]:
    """Generate local n-gram candidates near the anchor for disambiguation."""

    matches = _find_anchor_matches(chunk_text, anchor)
    if not matches:
        return []

    words = _word_spans(chunk_text)
    if not words:
        return []

    char_index = matches[0].start()
    anchor_word_index = 0
    for idx, (_, start, end) in enumerate(words):
        if start <= char_index < end:
            anchor_word_index = idx
            break

    candidates: list[str] = []
    for start_idx in range(max(0, anchor_word_index - n), min(len(words), anchor_word_index + n + 1)):
        end_idx = min(len(words), start_idx + n)
        if end_idx - start_idx < n:
            continue
        candidate = " ".join(word for word, _, _ in words[start_idx:end_idx]).strip()
        if candidate:
            candidates.append(candidate)

    return candidates


def refine_anchor_text(chunk_text: str, raw_anchor: str, context_window: int = 100) -> str:
    """Choose a more unique anchor string for robust comment placement."""

    anchor = (raw_anchor or "").strip()
    if not anchor:
        return anchor

    candidates: list[str] = [anchor]

    if len(anchor) < 20 or not is_anchor_unique(chunk_text, anchor):
        sentence = _extract_sentence_containing(chunk_text, anchor)
        if sentence:
            if len(sentence) > context_window * 2:
                sentence = sentence[: context_window * 2].strip()
            candidates.append(sentence)

    if not any(is_anchor_unique(chunk_text, c) for c in candidates if c):
        for ngram in _candidate_ngrams_around_anchor(chunk_text, anchor, n=5):
            candidates.append(ngram)

    unique_candidates = [candidate for candidate in candidates if candidate and is_anchor_unique(chunk_text, candidate)]
    if unique_candidates:
        unique_candidates.sort(key=lambda candidate: (_contains_specific_tokens(candidate), len(candidate)), reverse=True)
        return unique_candidates[0]

    candidates.sort(key=lambda candidate: (_contains_specific_tokens(candidate), len(candidate)), reverse=True)
    return candidates[0] if candidates else anchor
