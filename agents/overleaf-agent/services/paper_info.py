import json
from pathlib import Path

from models.schemas import DocumentMetadata


PAPER_INFO_FILE = Path(__file__).resolve().parents[1] / "paper_info.json"


def save_paper_info(metadata: DocumentMetadata) -> None:
    payload = {
        "title": metadata.title,
        "authors": metadata.authors,
        "abstract": metadata.abstract,
    }

    try:
        with PAPER_INFO_FILE.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
    except Exception as exc:
        print(f"Could not save paper info: {exc}")
