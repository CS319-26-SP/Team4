"""Offline regression tests for empirical-standards loading and parsing."""

import asyncio
import unittest

from services.empirical_checker import fetch_standard_markdown, parse_criteria_from_markdown


class EmpiricalCheckerOfflineTests(unittest.TestCase):
    """Verify the checker can operate from vendored standards without network access."""

    def test_fetch_standard_markdown_prefers_local_copy(self) -> None:
        md = asyncio.run(fetch_standard_markdown("General.md"))
        self.assertIn("<checklist", md)

    def test_parse_criteria_from_markdown_extracts_checklists(self) -> None:
        md = asyncio.run(fetch_standard_markdown("General.md"))
        criteria = parse_criteria_from_markdown(md)
        self.assertGreaterEqual(len(criteria.get("Essential", [])), 1)
        self.assertGreaterEqual(len(criteria.get("Desirable", [])), 1)


if __name__ == "__main__":
    unittest.main()
