from playwright.async_api import async_playwright

from models.schemas import VenueComplianceIssue, VenueComplianceResult, VenueRules
from services.ai_provider import ai_provider
from services.json_utils import extract_json_object
from services.venue_store import save_venue_option


async def _scrape_page_text(url: str) -> str:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context = await browser.new_context()
        page = await context.new_page()
        await page.route(
            "**/*.{png,jpg,jpeg,gif,svg,ico,css,woff,woff2,ttf,eot}",
            lambda route: route.abort(),
        )
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        text = await page.inner_text("body")
        await browser.close()
    return text[:20_000]


def _infer_requirements_page(rules: VenueRules) -> bool:
    signals = [
        rules.max_pages_main is not None,
        rules.max_pages_references is not None,
        rules.anonymization != "unknown",
        bool(rules.template_required),
        bool(rules.mandatory_sections),
    ]
    return any(signals)


def _rules_summary(rules: VenueRules) -> str:
    main_pages = (
        f"{rules.max_pages_main} pages"
        if rules.max_pages_main is not None
        else "no main-page limit detected"
    )
    refs = (
        f" + {rules.max_pages_references} ref pages"
        if rules.max_pages_references is not None
        else ""
    )
    anonymization = rules.anonymization.replace("-", " ").title()
    template = rules.template_required or "Template not specified"
    sections = ", ".join(rules.mandatory_sections) if rules.mandatory_sections else "No mandatory sections"
    return (
        "I've parsed the link. I detected: "
        f"{main_pages}{refs}, {anonymization}, {template}. "
        f"Mandatory sections: {sections}. Proceeding with check..."
    )


async def extract_venue_rules(url: str) -> VenueRules:
    page_text = await _scrape_page_text(url)
    prompt = f"""You are a research-paper submission expert.
Read the following conference submission guidelines and extract the rules into JSON.

Return ONLY a valid JSON object — no prose, no markdown:
{{
  "venue": "<conference name, e.g. ICSE 2026>",
    "max_pages_main": <integer limit for main text, or null if not mentioned>,
    "max_pages_references": <integer limit for references, or null if not mentioned>,
    "anonymization": "double-blind | single-blind | unknown",
    "template_required": "<ACM | IEEE | Springer | LNCS | other | none | unknown>",
    "mandatory_sections": ["<section name>", ...],
    "is_requirements_page": <true | false>,
    "evidence": "<short justification for your extraction>"
}}

For mandatory_sections include only sections explicitly required (e.g. "Data Availability Statement",
"Ethics Statement"). Leave the list empty if none are stated as mandatory.

GUIDELINES TEXT:
{page_text}

JSON only:"""

    try:
        response = await ai_provider.generate_text(prompt)
        data = extract_json_object(response)
        rules = VenueRules.model_validate(data)
        if rules.is_requirements_page is None:
            rules.is_requirements_page = _infer_requirements_page(rules)
        return rules
    except Exception as exc:
        print(f"[venue] rule extraction failed for {url}: {exc}", flush=True)
        return VenueRules(is_requirements_page=False)


def check_paper_compliance(rules: VenueRules, paper: dict) -> VenueComplianceResult:
    issues: list[VenueComplianceIssue] = []

    main_pages = paper.get("main_text_pages") or paper.get("text_length_pages")
    ref_pages = paper.get("reference_pages") or paper.get("references_pages")
    if rules.max_pages_main is not None:
        if main_pages is None:
            issues.append(VenueComplianceIssue(
                field="page_limit_main",
                status="UNKNOWN",
                severity="Warning",
                message=(
                    f"Main text page count missing; {rules.venue} limit is "
                    f"{rules.max_pages_main} pages."
                ),
            ))
        elif main_pages > rules.max_pages_main:
            issues.append(VenueComplianceIssue(
                field="page_limit_main",
                status="FAIL",
                severity="Critical",
                message=(
                    f"Desk Rejection Risk: Main text is {main_pages} pages; "
                    f"{rules.venue} limit is {rules.max_pages_main} pages."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="page_limit_main",
                status="PASS",
                severity="Info",
                message=(
                    f"Main text page count ({main_pages}) is within the "
                    f"{rules.max_pages_main}-page limit."
                ),
            ))

    if rules.max_pages_references is not None:
        if ref_pages is None:
            issues.append(VenueComplianceIssue(
                field="page_limit_references",
                status="UNKNOWN",
                severity="Warning",
                message=(
                    f"Reference page count missing; {rules.venue} allows "
                    f"{rules.max_pages_references} reference pages."
                ),
            ))
        elif ref_pages > rules.max_pages_references:
            issues.append(VenueComplianceIssue(
                field="page_limit_references",
                status="FAIL",
                severity="Critical",
                message=(
                    f"Desk Rejection Risk: References are {ref_pages} pages; "
                    f"{rules.venue} limit is {rules.max_pages_references} pages."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="page_limit_references",
                status="PASS",
                severity="Info",
                message=(
                    f"Reference pages ({ref_pages}) are within the "
                    f"{rules.max_pages_references}-page limit."
                ),
            ))

    if rules.anonymization == "double-blind":
        if paper.get("has_author_names"):
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="FAIL",
                severity="Critical",
                message=(
                    f"Desk Rejection Risk: {rules.venue} requires double-blind submission "
                    "but paper contains author names."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="PASS",
                severity="Info",
                message="Paper appears anonymised (no author names detected).",
            ))
    elif rules.anonymization == "single-blind":
        if paper.get("has_author_names") is None:
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="UNKNOWN",
                severity="Info",
                message="Single-blind detected but author-name signal is missing.",
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="PASS",
                severity="Info",
                message="Single-blind submission detected; author names allowed.",
            ))

    if rules.template_required and rules.template_required.lower() not in {"none", "unknown"}:
        paper_template = paper.get("template") or paper.get("template_name")
        if not paper_template:
            issues.append(VenueComplianceIssue(
                field="template",
                status="UNKNOWN",
                severity="Warning",
                message=(
                    f"Template required ({rules.template_required}) but paper template is unknown."
                ),
            ))
        elif rules.template_required.lower() not in str(paper_template).lower():
            issues.append(VenueComplianceIssue(
                field="template",
                status="FAIL",
                severity="Critical",
                message=(
                    f"Desk Rejection Risk: {rules.venue} requires {rules.template_required} template; "
                    f"paper uses {paper_template}."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="template",
                status="PASS",
                severity="Info",
                message=f"Template matches requirement ({rules.template_required}).",
            ))

    for section in rules.mandatory_sections:
        section_lower = section.lower()
        if "data" in section_lower:
            key = "has_data_statement"
        elif "ethics" in section_lower:
            key = "has_ethics_statement"
        elif "artifact" in section_lower:
            key = "has_artifact_statement"
        else:
            key = None

        if key is None:
            issues.append(VenueComplianceIssue(
                field=section,
                status="UNKNOWN",
                severity="Warning",
                message=(
                    f"Mandatory section '{section}' detected but no paper signal available."
                ),
            ))
            continue

        present = paper.get(key)
        if not present:
            issues.append(VenueComplianceIssue(
                field=section,
                status="FAIL",
                severity="Critical",
                message=(
                    f"Desk Rejection Risk: {rules.venue} requires a '{section}' "
                    "but it is missing from the paper."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field=section,
                status="PASS",
                severity="Info",
                message=f"'{section}' is present.",
            ))

    desk_rejection = any(i.status == "FAIL" for i in issues)
    fail_msgs = [i.message for i in issues if i.status == "FAIL"]
    summary = (
        "DESK REJECTION LIKELY: " + " | ".join(fail_msgs)
        if fail_msgs
        else "Paper satisfies all detectable submission requirements."
    )
    return VenueComplianceResult(
        venue_rules=rules,
        issues=issues,
        desk_rejection_risk=desk_rejection,
        summary=summary,
    )


async def perform_venue_compliance_check(url: str, paper: dict) -> dict:
    rules = await extract_venue_rules(url)
    manual_verification = _rules_summary(rules)

    if not rules.is_requirements_page:
        return {
            "status": "needs_valid_url",
            "message": (
                "I couldn't find submission criteria on this page. "
                "Please ensure you provided the Research Track link."
            ),
            "manual_verification": manual_verification,
            "venue_rules": rules.model_dump(),
            "issues": [],
            "desk_rejection_risk": False,
            "summary": "No compliance check performed due to missing criteria.",
        }

    if rules.venue:
        save_venue_option(rules.venue, url)

    result = check_paper_compliance(rules, paper)
    critical = [i.model_dump() for i in result.issues if i.severity == "Critical" and i.status == "FAIL"]
    response = result.model_dump()
    response.update({
        "status": "ok",
        "manual_verification": manual_verification,
        "critical_issues": critical,
    })
    return response
