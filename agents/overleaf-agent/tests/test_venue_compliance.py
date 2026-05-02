#!/usr/bin/env python3
"""
Venue compliance smoke-test.
Usage (from agents/overleaf-agent/):
    python tests/test_venue_compliance.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
        print(f"  limit_pages    : {rules.limit_pages}")
        print(f"  limit_refs     : {rules.limit_references}")
        print(f"  double_blind   : {rules.is_double_blind}")
        print(f"  mandatory sects: {rules.mandatory_sections}")

        result = check_paper_compliance(rules, MOCK_PAPER)
        print(f"\nCOMPLIANCE REPORT (mock paper: {MOCK_PAPER}):")
        for issue in result.issues:
            flag = "x FAIL" if issue.status == "FAIL" else "v PASS"
            print(f"  [{flag}] {issue.field}: {issue.message}")
        print(f"\n  -> {result.summary}")


if __name__ == "__main__":
    asyncio.run(main())
