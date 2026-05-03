"""LLM review with paper memory: Gemini primary, Ollama fallback, retry-with-strict-JSON."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from core.config import settings
from models.schemas import Finding, ReferenceCheck
from services.ai_context import get_ai_settings
from services.ai_provider import _guardrailed_prompt


@dataclass
class PaperMemory:
    thesis: str = ""
    claims: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    open_issues: list[str] = field(default_factory=list)
    prior_findings: list[str] = field(default_factory=list)

    def to_prompt_block(self) -> str:
        if not any([self.thesis, self.claims, self.methods, self.open_issues, self.prior_findings]):
            return "(No prior context — this is the first section.)"
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)

    def approx_tokens(self) -> int:
        return max(1, len(self.to_prompt_block()) // 4)


_REVIEW_SCHEMA_HINT = """
Return a strict JSON object with this shape (no prose outside the JSON, no markdown fences):
{
  "thesis": "<one-sentence updated thesis of the whole paper so far>",
  "claims": ["<key claim added or reinforced in this section>", "..."],
  "methods": ["<method/technique introduced or used>", "..."],
  "open_issues": ["<unresolved question or risk>", "..."],
  "section_summary": "<one-sentence summary of this section>",
  "findings": [
    {
      "tag": "CITATION" | "CLARITY" | "LOGIC" | "REFERENCE" | "STYLE",
      "quote": "<exact verbatim sentence/phrase from the section to anchor the comment to>",
      "message": "<what is wrong or worth flagging>",
      "suggestion": "<concrete fix>"
    }
  ]
}
Comment on EVERY issue you see — do not filter by severity. Use the tags strictly as defined.
For invalid references that we have flagged for you, emit a finding with tag REFERENCE.
"""


def _build_prompt(
    section_title: str,
    section_body: str,
    memory: PaperMemory,
    invalid_refs_in_section: list[ReferenceCheck],
) -> str:
    invalid_block = ""
    if invalid_refs_in_section:
        bullet = "\n".join(
            f"- {r.citation_key}: {r.reason}" for r in invalid_refs_in_section
        )
        invalid_block = (
            "\n\nKnown invalid references the AUTHOR cited in this section "
            "(comment on each with tag REFERENCE):\n" + bullet
        )

    return f"""You are reviewing a section of an academic paper. Use the running paper memory
for context but focus your review on the CURRENT section.

PAPER MEMORY (running context from prior sections):
{memory.to_prompt_block()}

CURRENT SECTION TITLE: {section_title}

CURRENT SECTION BODY:
\"\"\"
{section_body}
\"\"\"
{invalid_block}

{_REVIEW_SCHEMA_HINT}
"""


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _strip_json(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = _JSON_OBJECT_RE.search(text)
    return m.group(0) if m else text


def _parse_response(raw: str) -> dict[str, Any]:
    return json.loads(_strip_json(raw))


# ============================================================
# Provider calls
# ============================================================


async def _call_gemini(prompt: str, temperature: float) -> str:
    from google import genai
    from google.genai import types

    injected = get_ai_settings()
    api_key = (injected.api_key if injected and injected.api_key else settings.gemini_api_key) or ""
    model_name = (injected.model_name if injected else settings.gemini_model) or settings.gemini_model
    additional = injected.additional_system_instructions if injected else None
    prompt = _guardrailed_prompt(prompt, additional)
    if not api_key:
        raise RuntimeError("Gemini API key not set")

    client = genai.Client(api_key=api_key)
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        response_mime_type="application/json",
    )
    resp = await client.aio.models.generate_content(
        model=model_name,
        contents=prompt,
        config=cfg,
    )
    return resp.text or ""


async def _call_ollama(prompt: str, temperature: float) -> str:
    import ollama

    injected = get_ai_settings()
    endpoint = injected.endpoint_url if injected and injected.endpoint_url else settings.ollama_base_url
    model_name = (injected.model_name if injected else settings.ollama_model) or settings.ollama_model
    additional = injected.additional_system_instructions if injected else None
    prompt = _guardrailed_prompt(prompt, additional)

    client = ollama.AsyncClient(host=endpoint)
    resp = await client.generate(
        model=model_name,
        prompt=prompt,
        format="json",
        options={"temperature": temperature},
    )
    return resp.get("response", "")


async def _call_nvidia_nim(prompt: str, temperature: float) -> str:
    if not settings.nvidia_nim_api_key:
        raise RuntimeError("NVIDIA_NIM_API_KEY not set")

    payload = {
        "model": settings.nvidia_nim_model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.nvidia_nim_api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{settings.nvidia_nim_base_url.rstrip('/')}/chat/completions",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


def _primary_caller():
    provider = settings.ai_provider.lower()
    if provider == "nvidia_nim":
        return _call_nvidia_nim, "nvidia_nim"
    if provider == "ollama":
        return _call_ollama, "ollama"
    return _call_gemini, "gemini"


# ============================================================
# Public API
# ============================================================


@dataclass
class SectionReview:
    section_title: str
    findings: list[Finding]
    section_summary: str
    new_thesis: str
    new_claims: list[str]
    new_methods: list[str]
    new_open_issues: list[str]
    failed: bool = False
    fallback_used: bool = False


async def _retry_loop(prompt: str, *, use_ollama: bool) -> tuple[dict[str, Any] | None, bool]:
    if use_ollama:
        caller, name = _call_ollama, "ollama"
    else:
        caller, name = _primary_caller()
    for attempt in range(settings.llm_max_retries):
        temperature = 0.2 + 0.2 * attempt
        try:
            raw = await caller(prompt, temperature=temperature)
            if not raw.strip():
                continue
            return _parse_response(raw), False
        except (json.JSONDecodeError, ValueError):
            continue
        except Exception as exc:
            print(f"[llm] {name} attempt {attempt + 1} error: {exc}")
            continue
    return None, True


async def review_section(
    section_title: str,
    section_body: str,
    memory: PaperMemory,
    invalid_refs_in_section: list[ReferenceCheck],
    *,
    use_ollama: bool = False,
) -> SectionReview:
    prompt = _build_prompt(section_title, section_body, memory, invalid_refs_in_section)
    parsed, failed = await _retry_loop(prompt, use_ollama=use_ollama)

    if failed or parsed is None:
        return SectionReview(
            section_title=section_title,
            findings=[],
            section_summary="",
            new_thesis="",
            new_claims=[],
            new_methods=[],
            new_open_issues=[],
            failed=True,
            fallback_used=use_ollama,
        )

    raw_findings = parsed.get("findings") or []
    findings: list[Finding] = []
    for f in raw_findings:
        try:
            findings.append(Finding(**f))
        except Exception:
            continue

    return SectionReview(
        section_title=section_title,
        findings=findings,
        section_summary=parsed.get("section_summary", ""),
        new_thesis=parsed.get("thesis", ""),
        new_claims=list(parsed.get("claims") or []),
        new_methods=list(parsed.get("methods") or []),
        new_open_issues=list(parsed.get("open_issues") or []),
        fallback_used=use_ollama,
    )


async def _summarize_memory(memory: PaperMemory) -> PaperMemory:
    """Compress a bloated PaperMemory back under the cap. Best-effort via Gemini, fallback truncate."""
    body = memory.to_prompt_block()
    prompt = (
        "Summarize this running paper-review memory back into the same JSON shape "
        "(thesis, claims, methods, open_issues, prior_findings). Keep the most important entries, "
        "merge duplicates, and aim for ~1000 tokens total. Output strict JSON only.\n\n"
        f"{body}"
    )
    try:
        parsed, failed = await _retry_loop(prompt, use_ollama=False)
        if not failed and parsed:
            return PaperMemory(
                thesis=parsed.get("thesis", memory.thesis),
                claims=list(parsed.get("claims") or [])[:10],
                methods=list(parsed.get("methods") or [])[:10],
                open_issues=list(parsed.get("open_issues") or [])[:10],
                prior_findings=list(parsed.get("prior_findings") or [])[:15],
            )
    except Exception:
        pass

    return PaperMemory(
        thesis=memory.thesis,
        claims=memory.claims[-8:],
        methods=memory.methods[-8:],
        open_issues=memory.open_issues[-8:],
        prior_findings=memory.prior_findings[-10:],
    )


async def update_memory(memory: PaperMemory, review: SectionReview) -> PaperMemory:
    if review.failed:
        return memory

    if review.new_thesis:
        memory.thesis = review.new_thesis
    for c in review.new_claims:
        if c and c not in memory.claims:
            memory.claims.append(c)
    for m in review.new_methods:
        if m and m not in memory.methods:
            memory.methods.append(m)
    for o in review.new_open_issues:
        if o and o not in memory.open_issues:
            memory.open_issues.append(o)
    if review.section_summary:
        memory.prior_findings.append(f"{review.section_title}: {review.section_summary}")

    if memory.approx_tokens() > settings.paper_memory_token_cap:
        memory = await _summarize_memory(memory)
    return memory
