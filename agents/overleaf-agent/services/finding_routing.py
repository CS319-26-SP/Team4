def best_file_for_finding(
    *,
    file_name_hint: str | None,
    target_text: str | None,
    file_map: dict[str, str],
) -> str | None:
    """Pick the most likely Overleaf file containing a finding's target text.

    Pure helper (no Playwright dependency) so it can be unit-tested offline.
    """
    explicit = (file_name_hint or "").strip()
    if explicit and explicit in file_map:
        return explicit

    target = (target_text or "").strip()
    if not target:
        return None

    def _fold_spaces(text: str) -> str:
        return " ".join((text or "").split()).strip().lower()

    folded_target = _fold_spaces(target)

    best_name: str | None = None
    best_score = -1
    for name, text in file_map.items():
        if not text:
            continue
        if target in text:
            score = 10_000 + len(target)
        else:
            score = 1 if folded_target and folded_target in _fold_spaces(text) else 0
        if score > best_score:
            best_score = score
            best_name = name

    return best_name


def with_chunk_file_name(item: dict, chunk_file_name: str) -> dict:
    """Return a copy of a raw finding dict with `file_name` set to the chunk's file."""
    return {**item, "file_name": chunk_file_name}

