from typing import Literal

from playwright.async_api import async_playwright
from pydantic import BaseModel, Field

from services.ai_provider import ai_provider
from services.json_utils import extract_json_object


class VenueRules(BaseModel):
    venue: str = ""
    limit_pages: int | None = None
    limit_references: str = "unlimited"
    is_double_blind: bool = False
    mandatory_sections: list[str] = Field(default_factory=list)


class VenueComplianceIssue(BaseModel):
    field: str
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    message: str


class VenueComplianceResult(BaseModel):
    venue_rules: VenueRules
    issues: list[VenueComplianceIssue]
    desk_rejection_risk: bool
    summary: str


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


async def extract_venue_rules(url: str) -> VenueRules:
    page_text = await _scrape_page_text(url)
    prompt = f"""You are a research-paper submission expert.
Read the following conference submission guidelines and extract the rules into JSON.

Return ONLY a valid JSON object — no prose, no markdown:
{{
  "venue": "<conference name, e.g. ICSE 2026>",
  "limit_pages": <integer page limit for research papers, or null if not mentioned>,
  "limit_references": "<'unlimited' or a number as string>",
  "is_double_blind": <true | false>,
  "mandatory_sections": ["<section name>", ...]
}}

For mandatory_sections include only sections explicitly required (e.g. "Data Availability Statement",
"Ethics Statement"). Leave the list empty if none are stated as mandatory.

GUIDELINES TEXT:
{page_text}

JSON only:"""

    try:
        response = await ai_provider.generate_text(prompt)
        data = extract_json_object(response)
        return VenueRules.model_validate(data)
    except Exception as exc:
        print(f"[venue] rule extraction failed for {url}: {exc}", flush=True)
        return VenueRules()


def check_paper_compliance(rules: VenueRules, paper: dict) -> VenueComplianceResult:
    issues: list[VenueComplianceIssue] = []

    pages = paper.get("text_length_pages")
    if rules.limit_pages and pages is not None:
        if pages > rules.limit_pages:
            issues.append(VenueComplianceIssue(
                field="page_limit",
                status="FAIL",
                message=(
                    f"Desk Rejection Risk: Paper is {pages} pages; "
                    f"{rules.venue} limit is {rules.limit_pages} pages."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="page_limit",
                status="PASS",
                message=f"Page count ({pages}) is within the {rules.limit_pages}-page limit.",
            ))

    if rules.is_double_blind:
        if paper.get("has_author_names"):
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="FAIL",
                message=(
                    f"Desk Rejection Risk: {rules.venue} requires double-blind submission "
                    "but paper contains author names."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field="anonymity",
                status="PASS",
                message="Paper appears anonymised (no author names detected).",
            ))

    section_key_map = {
        "data": "has_data_statement",
        "ethics": "has_ethics_statement",
    }
    for section in rules.mandatory_sections:
        key = next((v for k, v in section_key_map.items() if k in section.lower()), None)
        if key is None:
            issues.append(VenueComplianceIssue(
                field=section,
                status="UNKNOWN",
                message=f"Cannot automatically verify '{section}' — please check manually.",
            ))
        elif not paper.get(key, False):
            issues.append(VenueComplianceIssue(
                field=section,
                status="FAIL",
                message=(
                    f"Desk Rejection Risk: {rules.venue} requires a '{section}' "
                    "but it is missing from the paper."
                ),
            ))
        else:
            issues.append(VenueComplianceIssue(
                field=section,
                status="PASS",
                message=f"'{section}' is present.",
            ))

    desk_rejection = any(i.status == "FAIL" for i in issues)
    fail_msgs = [i.message for i in issues if i.status == "FAIL"]
    unknown_msgs = [i.message for i in issues if i.status == "UNKNOWN"]
    if fail_msgs:
        summary = "DESK REJECTION LIKELY: " + " | ".join(fail_msgs)
        if unknown_msgs:
            summary += " | UNVERIFIED: " + " | ".join(unknown_msgs)
    elif unknown_msgs:
        summary = "Manually verify: " + " | ".join(unknown_msgs)
    else:
        summary = "Paper satisfies all detectable submission requirements."
    return VenueComplianceResult(
        venue_rules=rules,
        issues=issues,
        desk_rejection_risk=desk_rejection,
        summary=summary,
    )


async def perform_venue_compliance_check(url: str, paper: dict) -> dict:
    rules = await extract_venue_rules(url)
    result = check_paper_compliance(rules, paper)
    return result.model_dump()
