"""Persist extracted paper metadata for later review steps."""

import json
import os
from pathlib import Path

from models.schemas import DocumentMetadata


_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
PAPER_INFO_FILE = _DATA_DIR / "paper_info.json"


def save_paper_info(metadata: DocumentMetadata) -> None:
    """Write the paper title and abstract to the agent data directory."""

    payload = {
        "title": metadata.title,
        "abstract": metadata.abstract,
    }

    try:
        with PAPER_INFO_FILE.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
    except Exception as exc:
        print(f"Could not save paper info: {exc}")
