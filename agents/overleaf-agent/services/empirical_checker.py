import json
import re
from pathlib import Path

import httpx

from models.schemas import EmpiricalCheckItem, EmpiricalCheckResult
from services.ai_provider import ai_provider
from services.json_utils import extract_json_array

SIGSOFT_RAW_BASE = (
    "https://raw.githubusercontent.com/acmsigsoft/EmpiricalStandards/master/docs/standards"
)

# Prefer vendored standards to avoid requiring outbound network access in restricted environments.
LOCAL_SIGSOFT_STANDARDS_DIR = Path(__file__).resolve().parents[1] / "data" / "sigsoft-standards"

# Maps human-readable standard name → GitHub filename
STANDARD_FILES: dict[str, str] = {
    "General": "General.md",
    "Experiments": "Experiments.md",
    "Case Study": "CaseStudy.md",
    "Engineering Research": "EngineeringResearch.md",
    "Action Research": "ActionResearch.md",
    "Repository Mining": "RepositoryMining.md",
    "Systematic Literature Review": "SystematicLiteratureReview.md",
    "Grounded Theory": "GroundedTheory.md",
    "Mixed Methods": "MixedMethods.md",
    "Questionnaire Surveys": "Questionnaires.md",
    "Replication": "Replication.md",
    "Optimization Studies": "OptimizationStudies.md",
    "Data Science": "DataScience.md",
    "Meta-Science": "MetaScience.md",
    "Qualitative Studies": "QualitativeStudies.md",
}

_MD_INLINE_RE = re.compile(r"\*{1,2}([^*]+)\*{1,2}|\[([^\]]+)\]\([^)]+\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CHECKLIST_BLOCK_RE = re.compile(
    r'<checklist\s+name="(Essential|Desirable)">(.*?)</checklist>',
    re.DOTALL | re.IGNORECASE,
)
_CRITERION_LINE_RE = re.compile(r"^\s*-\s*\[\s*\]\s+(.+)", re.MULTILINE)

_BATCH_SIZE = 15  # criteria per LLM call to avoid truncated responses


def _strip_md_inline(text: str) -> str:
    """Remove bold/italic markers, links, and HTML tags."""
    text = _MD_INLINE_RE.sub(lambda m: m.group(1) or m.group(2), text)
    text = _HTML_TAG_RE.sub("", text)
    return text.strip()


async def detect_applicable_standards(paper_text: str) -> list[str]:
    """Ask AI which SIGSOFT methodology standards apply to this paper."""
    available = [name for name in STANDARD_FILES if name != "General"]
    names_list = "\n".join(f"- {name}" for name in available)

    prompt = f"""You are an expert in empirical software engineering research methods.

Read the abstract and introduction of this paper (first 8000 chars) and identify which of the
following SIGSOFT Empirical Standards best describe the research methodology used.

Available standards:
{names_list}

Return ONLY a JSON array of matching standard names from the list above.
Choose 1-4 that genuinely apply. Do not invent names not in the list.
If no specific methodology standard clearly applies, return [].

Paper text (first 8000 chars):
{paper_text[:8000]}

JSON array only:"""

    try:
        response = await ai_provider.generate_text(prompt)
        detected = extract_json_array(response)
        valid = [name for name in detected if isinstance(name, str) and name in STANDARD_FILES]
        # Always include General; cap methodology standards at 4
        result = list(dict.fromkeys(["General"] + valid[:4]))
        return result
    except Exception as exc:
        print(f"[empirical] standard detection failed: {exc}", flush=True)
        return ["General"]


async def fetch_standard_markdown(filename: str) -> str:
    """Fetch a SIGSOFT standard Markdown file (prefer local, fallback to GitHub)."""
    local_path = LOCAL_SIGSOFT_STANDARDS_DIR / filename
    if local_path.exists():
        return local_path.read_text(encoding="utf-8")

    url = f"{SIGSOFT_RAW_BASE}/{filename}"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text


def parse_criteria_from_markdown(md_text: str) -> dict[str, list[str]]:
    """Extract Essential and Desirable criteria lists from a SIGSOFT Markdown standard."""
    sections: dict[str, list[str]] = {"Essential": [], "Desirable": []}

    for block_match in _CHECKLIST_BLOCK_RE.finditer(md_text):
        section_name = block_match.group(1).capitalize()
        if section_name not in sections:
            continue
        block_content = block_match.group(2)
        for line_match in _CRITERION_LINE_RE.finditer(block_content):
            criterion = _strip_md_inline(line_match.group(1))
            if criterion:
                sections[section_name].append(criterion)

    return sections


def _build_evaluation_prompt(
    paper_text: str,
    standard_name: str,
    batch: list[tuple[str, str, str]],  # (id, criterion, severity)
) -> str:
    criteria_json = json.dumps(
        [{"id": id_, "criterion": crit, "severity": sev} for id_, crit, sev in batch],
        indent=2,
    )
    return f"""You are a rigorous academic reviewer applying the SIGSOFT "{standard_name}" Empirical Standard.

Evaluate the paper text below against each criterion in the list and return a JSON array.
For EVERY criterion in the input list, produce exactly one output object.

Rules:
- status "PASS": the paper clearly satisfies this criterion — cite the specific section or text
- status "FAIL": the paper genuinely omits or violates this criterion — be direct, no softening
- status "UNCERTAIN": the paper partially addresses it or the text is ambiguous
- evidence: 1-2 sentences, specific — name sections, quote short phrases, or state what is absent
- Do NOT generate extra criteria; evaluate only the ones given

CRITERIA:
{criteria_json}

PAPER TEXT (first 15000 chars):
{paper_text[:15000]}

Return ONLY a valid JSON array — no markdown, no prose:
[
  {{
    "id": "E1",
    "criterion": "...",
    "status": "PASS|FAIL|UNCERTAIN",
    "evidence": "...",
    "severity": "Essential|Desirable"
  }},
  ...
]"""


async def evaluate_criteria(
    paper_text: str,
    standard_name: str,
    criteria_by_severity: dict[str, list[str]],
) -> list[EmpiricalCheckItem]:
    """Evaluate all criteria for one standard, batching at most _BATCH_SIZE per LLM call."""
    # Build flat list of (id, criterion, severity) tuples
    flat: list[tuple[str, str, str]] = []
    counter = 1
    for severity in ("Essential", "Desirable"):
        for criterion in criteria_by_severity.get(severity, []):
            flat.append((f"{severity[0]}{counter}", criterion, severity))
            counter += 1

    if not flat:
        return []

    items: list[EmpiricalCheckItem] = []
    for batch_start in range(0, len(flat), _BATCH_SIZE):
        batch = flat[batch_start: batch_start + _BATCH_SIZE]
        prompt = _build_evaluation_prompt(paper_text, standard_name, batch)
        try:
            response = await ai_provider.generate_text(prompt)
            raw = extract_json_array(response)
        except Exception as exc:
            print(f"[empirical] AI evaluation failed for '{standard_name}' batch {batch_start}: {exc}", flush=True)
            continue

        for entry in raw:
            if not isinstance(entry, dict):
                continue
            try:
                items.append(EmpiricalCheckItem.model_validate(entry))
            except Exception:
                continue

    return items


async def perform_empirical_check(paper_text: str) -> list[dict]:
    """
    Orchestrate the full SIGSOFT empirical standards check for a paper.
    Returns a list of EmpiricalCheckResult dicts (one per applicable standard).
    """
    if not paper_text or not paper_text.strip():
        return []

    standard_names = await detect_applicable_standards(paper_text)
    print(f"[empirical] applicable standards: {standard_names}", flush=True)

    results: list[EmpiricalCheckResult] = []

    for name in standard_names:
        filename = STANDARD_FILES[name]
        print(f"[empirical] checking '{name}' ({filename})", flush=True)

        try:
            md_text = await fetch_standard_markdown(filename)
        except Exception as exc:
            print(f"[empirical] could not fetch {filename}: {exc}", flush=True)
            continue

        criteria = parse_criteria_from_markdown(md_text)
        essential_count = len(criteria.get("Essential", []))
        desirable_count = len(criteria.get("Desirable", []))
        print(f"[empirical] '{name}': {essential_count} essential, {desirable_count} desirable criteria", flush=True)

        checks = await evaluate_criteria(paper_text, name, criteria)
        print(f"[empirical] '{name}': {len(checks)} checks returned", flush=True)

        results.append(
            EmpiricalCheckResult(
                standard_source=filename,
                standard_name=name,
                checks=checks,
            )
        )

    return [r.model_dump() for r in results]
