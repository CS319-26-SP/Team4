"""Small JSON-backed store for recently seen venue names and links."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path


_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
VENUE_OPTIONS_FILE = _DATA_DIR / "venue_options.json"


def _load_venue_options() -> list[dict]:
    """Load persisted venue options, returning an empty list on read failure."""

    if not VENUE_OPTIONS_FILE.exists():
        return []
    try:
        with VENUE_OPTIONS_FILE.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, list):
            return data
    except Exception as exc:
        print(f"Could not read venue options: {exc}")
    return []


def _write_venue_options(options: list[dict]) -> None:
    """Persist the current venue-option list to disk."""

    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        with VENUE_OPTIONS_FILE.open("w", encoding="utf-8") as handle:
            json.dump(options, handle, indent=2, ensure_ascii=False)
    except Exception as exc:
        print(f"Could not write venue options: {exc}")


def save_venue_option(name: str, url: str) -> None:
    """Upsert a venue option by name or URL and refresh its timestamp."""

    if not name or not url:
        return
    options = _load_venue_options()
    now = datetime.now(timezone.utc).isoformat()

    for entry in options:
        if entry.get("name") == name or entry.get("url") == url:
            entry["name"] = name
            entry["url"] = url
            entry["updated_at"] = now
            _write_venue_options(options)
            return

    options.append({"name": name, "url": url, "updated_at": now})
    _write_venue_options(options)
