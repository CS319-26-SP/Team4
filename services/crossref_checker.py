import re
from collections import defaultdict

from models.schemas import ReviewFinding


REF_RE = re.compile(r"\\(?:ref|eqref)\{([^}]+)\}")
CITE_RE = re.compile(r"\\cite\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")


def _extract_bib_keys(content: str) -> set[str]:
    keys: set[str] = set()
    entry_re = re.compile(r"@\w+\s*\{\s*([^,\s]+)")
    for match in entry_re.finditer(content or ""):
        key = match.group(1).strip()
        if key:
            keys.add(key)
    return keys


def validate_crossrefs(file_map: dict[str, str]) -> list[ReviewFinding]:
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

        first_file, first_line = locations[0]
        findings.append(
            ReviewFinding(
                issue=f"Duplicate LaTeX label detected: '{label}'",
                suggestion="Rename duplicate labels so each \\label key is globally unique.",
                severity="critical",
                anchor_text=f"\\label{{{label}}}",
                section_name="Cross References",
                target_file=first_file,
                line_hint=first_line,
            )
        )

    for file_name, content in file_map.items():
        lines = (content or "").splitlines()
        for line_number, line in enumerate(lines, start=1):
            if "??" in line:
                findings.append(
                    ReviewFinding(
                        issue="Unresolved rendered reference marker '??' found.",
                        suggestion="Check missing labels/citations and recompile until references resolve.",
                        severity="critical",
                        anchor_text="??",
                        section_name="Cross References",
                        target_file=file_name,
                        line_hint=line_number,
                    )
                )

            for match in REF_RE.finditer(line):
                label = match.group(1).strip()
                if label and label not in known_labels:
                    findings.append(
                        ReviewFinding(
                            issue=f"Broken reference: label '{label}' is not defined.",
                            suggestion=f"Add \\label{{{label}}} at the correct target or update the reference key.",
                            severity="critical",
                            anchor_text=match.group(0),
                            section_name="Cross References",
                            target_file=file_name,
                            line_hint=line_number,
                        )
                    )

            if bib_keys:
                for match in CITE_RE.finditer(line):
                    keys = [key.strip() for key in match.group(1).split(",") if key.strip()]
                    for key in keys:
                        if key not in bib_keys:
                            findings.append(
                                ReviewFinding(
                                    issue=f"Broken citation: key '{key}' not found in bibliography.",
                                    suggestion=f"Add bibliography entry '{key}' in a .bib file or fix the citation key.",
                                    severity="critical",
                                    anchor_text=f"\\cite{{{key}}}",
                                    section_name="Cross References",
                                    target_file=file_name,
                                    line_hint=line_number,
                                )
                            )

    deduped: list[ReviewFinding] = []
    seen: set[tuple[str, str, str]] = set()
    for finding in findings:
        key = (finding.target_file or "", finding.anchor_text, finding.issue)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(finding)

    return deduped
