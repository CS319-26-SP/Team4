#!/usr/bin/env python3
"""
Venue compliance smoke-test.
Usage (from agents/overleaf-agent/):
    python tests/test_venue_compliance.py
"""
import asyncio
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

try:
    import playwright  # noqa: F401
except ModuleNotFoundError as exc:
    venv_python = project_root / ".venv" / "bin" / "python"
    hint = (
        "Missing dependency 'playwright'. Activate the venv and re-run:\n"
        f"  source {project_root}/.venv/bin/activate\n"
        "  python tests/test_venue_compliance.py\n"
    )
    if venv_python.exists():
        hint += f"\nOr run directly:\n  {venv_python} tests/test_venue_compliance.py\n"
    raise SystemExit(hint) from exc

from services.venue_compliance_checker import check_paper_compliance, extract_venue_rules

MOCK_PAPER = {
    "text_length_pages": 11,
    "has_author_names": True,
    "has_data_statement": False,
}

TEST_URLS = [
    ("ICSE 2026", "https://conf.researchr.org/track/icse-2026/icse-2026-research-track?#Call-for-Papers"),
    ("FSE 2026", "https://conf.researchr.org/track/fse-2026/fse-2026-how-to-submit"),
    ("ASE 2026", "https://conf.researchr.org/track/ase-2026/ase-2026-research-track"),
]


async def main() -> None:
    for label, url in TEST_URLS:
        print(f"\n{'='*60}")
        print(f"VENUE : {label}")
        print(f"URL   : {url}")
        rules = await extract_venue_rules(url)
        print("PARSED RULES:")
        print(f"  venue          : {rules.venue}")
        print(f"  max_pages_main : {rules.max_pages_main}")
        print(f"  max_pages_refs : {rules.max_pages_references}")
        print(f"  anonymization  : {rules.anonymization}")
        print(f"  template       : {rules.template_required}")
        print(f"  mandatory sects: {rules.mandatory_sections}")
        print(f"  requirements? : {rules.is_requirements_page}")

        result = check_paper_compliance(rules, MOCK_PAPER)
        print(f"\nCOMPLIANCE REPORT (mock paper: {MOCK_PAPER}):")
        for issue in result.issues:
            if issue.status == "FAIL":
                flag = "x FAIL"
            elif issue.status == "PASS":
                flag = "v PASS"
            else:
                flag = "? UNKNOWN"
            print(f"  [{flag}] ({issue.severity}) {issue.field}: {issue.message}")
        print(f"\n  -> {result.summary}")


if __name__ == "__main__":
    asyncio.run(main())
