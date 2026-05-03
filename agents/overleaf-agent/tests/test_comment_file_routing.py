"""Unit tests for mapping findings back to the correct Overleaf source file."""

import unittest

from services.finding_routing import best_file_for_finding, with_chunk_file_name


class CommentFileRoutingTests(unittest.TestCase):
    """Exercise the routing heuristics used before posting inline comments."""

    def test_with_chunk_file_name_sets_file_name(self) -> None:
        item = {"target_text": "Some LaTeX", "comment_body": "x"}
        out = with_chunk_file_name(item, "sections/intro.tex")
        self.assertEqual(out["file_name"], "sections/intro.tex")

    def test_best_file_for_finding_prefers_explicit_file_name(self) -> None:
        file_map = {"a.tex": "alpha", "b.tex": "beta"}
        self.assertEqual(
            best_file_for_finding(file_name_hint="b.tex", target_text="alpha", file_map=file_map),
            "b.tex",
        )

    def test_best_file_for_finding_falls_back_to_target_text_search(self) -> None:
        file_map = {"a.tex": "alpha UNIQUE_PHRASE omega", "b.tex": "beta"}
        self.assertEqual(
            best_file_for_finding(file_name_hint=None, target_text="UNIQUE_PHRASE", file_map=file_map),
            "a.tex",
        )


if __name__ == "__main__":
    unittest.main()
