import unittest

from services.ai_reviewer import chunk_by_sections
from services.anchor_utils import is_anchor_unique, refine_anchor_text
from services.scraper import parse_file_order


class ReviewPipelineUnitTests(unittest.TestCase):
    def test_chunk_by_sections_respects_environment_and_paragraph_boundaries(self) -> None:
        latex = """\\section{Intro}
Paragraph one line one.
Paragraph one line two.

\\begin{equation}
E = mc^2
\\end{equation}

Paragraph three starts here.
Another line here.

Paragraph four final.
"""
        chunks = chunk_by_sections(latex, max_chars=90, file_name="main.tex")

        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(all(chunk.file_name == "main.tex" for chunk in chunks))
        self.assertTrue(all(chunk.section_name == "Intro" for chunk in chunks))

        for chunk in chunks:
            self.assertEqual(chunk.text.count("\\begin{equation}"), chunk.text.count("\\end{equation}"))

        starts = [chunk.start_line_in_file for chunk in chunks]
        self.assertEqual(starts, sorted(starts))

    def test_refine_anchor_text_expands_ambiguous_anchor(self) -> None:
        chunk_text = (
            "We propose a novel method for denoising. "
            "In our setup, we propose a novel method with 95% confidence and \\cite{smith2024}."
        )
        raw_anchor = "we propose a novel method"

        refined = refine_anchor_text(chunk_text, raw_anchor)

        self.assertTrue(len(refined) >= len(raw_anchor))
        self.assertTrue(is_anchor_unique(chunk_text, refined) or "95%" in refined or "\\cite" in refined)

    def test_parse_file_order_uses_input_include_sequence(self) -> None:
        root_text = """
\\section{A}
\\input{sections/intro}
\\include{sections/method}
\\input{sections/results.tex}
"""
        ordered = parse_file_order(root_text)
        self.assertEqual(
            ordered,
            ["sections/intro.tex", "sections/method.tex", "sections/results.tex"],
        )


if __name__ == "__main__":
    unittest.main()
