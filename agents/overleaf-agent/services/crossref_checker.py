"""Detect broken LaTeX labels, refs, and citation keys across project files."""

import re
from collections import defaultdict

from models.schemas import ReviewFinding


REF_RE = re.compile(r"\\(?:ref|eqref)\{([^}]+)\}")
CITE_RE = re.compile(r"\\cite\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")


def _extract_bib_keys(content: str) -> set[str]:
    """Collect bibliography entry keys from a .bib file's raw contents."""

    keys: set[str] = set()
    entry_re = re.compile(r"@\w+\s*\{\s*([^,\s]+)")
    for match in entry_re.finditer(content or ""):
        key = match.group(1).strip()
        if key:
            keys.add(key)
    return keys


def validate_crossrefs(file_map: dict[str, str]) -> list[ReviewFinding]:
    """Return review findings for duplicate labels and unresolved refs/cites."""

    findings: list[ReviewFinding] = []

    label_locations: dict[str, list[tuple[str, int]]] = defaultdict(list)
    bib_keys: set[str] = set()

    for file_name, content in file_map.items():
        if file_name.lower().endswith(".bib"):
            bib_keys.update(_extract_bib_keys(content))

        for line_number, line in enumerate((content or "").splitlines(), start=1):
            for match in LABEL_RE.finditer(line):
                label = match.group(1).strip()
                if label:
                    label_locations[label].append((file_name, line_number))

    known_labels = set(label_locations.keys())

    for label, locations in label_locations.items():
        if len(locations) <= 1:
            continue
        findings.append(
            ReviewFinding(
                target_text=f"\\label{{{label}}}",
                comment_type="reference",
                comment_body=f"Duplicate LaTeX label detected: '{label}'. Rename duplicate labels so each \\label key is globally unique.",
                internal_reasoning="crossref_checker: duplicate label found in multiple files",
            )
        )

    for file_name, content in file_map.items():
        lines = (content or "").splitlines()
        for line_number, line in enumerate(lines, start=1):
            if "??" in line:
                findings.append(
                    ReviewFinding(
                        target_text="??",
                        comment_type="reference",
                        comment_body="Unresolved reference marker '??' found. Check missing labels/citations and recompile until references resolve.",
                        internal_reasoning="crossref_checker: ?? marker indicates unresolved reference",
                    )
                )

            for match in REF_RE.finditer(line):
                label = match.group(1).strip()
                if label and label not in known_labels:
                    findings.append(
                        ReviewFinding(
                            target_text=match.group(0)[:60],
                            comment_type="reference",
                            comment_body=f"Broken reference: label '{label}' is not defined anywhere in the project. Add \\label{{{label}}} at the correct target or update the reference key.",
                            internal_reasoning=f"crossref_checker: \\ref{{{label}}} has no matching \\label",
                        )
                    )

            if bib_keys:
                for match in CITE_RE.finditer(line):
                    keys = [key.strip() for key in match.group(1).split(",") if key.strip()]
                    for key in keys:
                        if key not in bib_keys:
                            findings.append(
                                ReviewFinding(
                                    target_text=f"\\cite{{{key}}}",
                                    comment_type="reference",
                                    comment_body=f"Broken citation: key '{key}' not found in bibliography. Add a .bib entry for '{key}' or correct the citation key.",
                                    internal_reasoning=f"crossref_checker: \\cite{{{key}}} has no matching bib entry",
                                )
                            )

    # Multiple passes can surface the same user-facing issue more than once;
    # collapse exact duplicates before returning findings to the pipeline.
    deduped: list[ReviewFinding] = []
    seen: set[tuple[str, str]] = set()
    for finding in findings:
        key = (finding.target_text, finding.comment_body[:60])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(finding)

    return deduped
