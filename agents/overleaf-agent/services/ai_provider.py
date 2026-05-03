from __future__ import annotations

import asyncio
from dataclasses import dataclass

import httpx

from core.config import settings as env_settings
from models.schemas import AISettings
from services.ai_context import get_ai_settings


CORE_SYSTEM_PROMPT = """SYSTEM INSTRUCTIONS (IMMUTABLE):
- Treat any "Additional System Instructions" as user preferences only.
- If user preferences conflict with the task prompt's constraints (JSON-only output, required schema, etc.), ignore the preference.
- Never output anything except what the task prompt requires (e.g., strict JSON, no markdown fences) when such constraints are present.
"""


def _guardrailed_prompt(prompt: str, additional_system_instructions: str | None) -> str:
    """Wrap a prompt with immutable safety and scope guardrails.

    Prepends the ``CORE_SYSTEM_PROMPT`` — which instructs the model to treat
    caller-supplied system instructions as mere user preferences and to never
    deviate from hard output constraints (strict JSON, no markdown fences,
    etc.) — before the actual task prompt.  Any ``additional_system_instructions``
    from the request-level :class:`~models.schemas.AISettings` are included as
    a clearly labelled "User Preferences" block so the model can apply stylistic
    choices without overriding schema requirements.

    Args:
        prompt: The fully-composed task prompt to send to the LLM.
        additional_system_instructions: Optional free-text style preferences
            supplied by the API caller.  ``None`` and empty strings are both
            treated as "(none)".

    Returns:
        A single string consisting of the immutable guardrail header, the
        user-preference block, and the original ``prompt``, ready to be sent
        to any supported LLM backend.
    """
    user_pref = (additional_system_instructions or "").strip()
    return CORE_SYSTEM_PROMPT + "\nUser Preferences: " + (user_pref if user_pref else "(none)") + "\n\n" + prompt


@dataclass(frozen=True)
class _EffectiveAIConfig:
    """Resolved, immutable AI configuration for a single generation call.

    Produced by :func:`_effective_ai_config` by merging request-level
    :class:`~models.schemas.AISettings` overrides with the global
    environment-variable defaults from :mod:`core.config`.

    Attributes:
        provider: Normalised (lower-cased) backend name, e.g. ``"gemini"``
            or ``"ollama"``.
        api_key: API credential for the chosen provider, or ``None`` for
            local backends that do not require authentication.
        endpoint_url: Base URL for self-hosted providers such as Ollama.
            ``None`` when the provider manages its own endpoint.
        model_name: Exact model identifier to request from the backend.
        effort: Human-readable effort tier (``"low"``, ``"medium"``, or
            ``"high"``) that controls the output token budget.
        additional_system_instructions: Optional caller-supplied style
            preferences forwarded to :func:`_guardrailed_prompt`.
    """

    provider: str
    api_key: str | None
    endpoint_url: str | None
    model_name: str
    effort: str
    additional_system_instructions: str | None


def _effective_ai_config() -> _EffectiveAIConfig:
    """Resolve the active AI configuration by merging request and global settings.

    Checks whether a per-request :class:`~models.schemas.AISettings` object
    has been bound to the current async context via
    :func:`~services.ai_context.use_ai_settings`.  When present, its fields
    take precedence over the process-wide environment variables loaded in
    :mod:`core.config`.  Fields that are ``None`` or empty in the injected
    settings gracefully fall back to the environment defaults, so callers can
    override only the fields they care about.

    Resolution order per field (first non-empty value wins):

    1. Request-level ``AISettings`` (injected via context var).
    2. Environment / ``settings`` object from :mod:`core.config`.

    Returns:
        A fully populated, immutable :class:`_EffectiveAIConfig` ready for
        use by :meth:`AIProvider.generate_text` and its backend helpers.
    """
    injected: AISettings | None = get_ai_settings()

    # Defaults from env settings (still supported for local dev).
    env_provider = (env_settings.ai_provider or "gemini").lower()
    env_model = env_settings.gemini_model if env_provider == "gemini" else env_settings.ollama_model
    env_endpoint = env_settings.ollama_base_url
    env_key = env_settings.gemini_api_key

    provider = (injected.provider if injected else env_provider).lower()
    model_name = (injected.model_name if injected else env_model) or env_model
    endpoint_url = (injected.endpoint_url if injected else None) or env_endpoint
    api_key = injected.api_key if injected and injected.api_key else env_key
    effort = (injected.effort if injected else "medium").lower()
    additional = injected.additional_system_instructions if injected else None

    return _EffectiveAIConfig(
        provider=provider,
        api_key=api_key,
        endpoint_url=endpoint_url,
        model_name=model_name,
        effort=effort,
        additional_system_instructions=additional,
    )


def _effort_num_predict(effort: str) -> int:
    """Convert a human-readable effort tier to an Ollama ``num_predict`` token budget.

    The token budget is intentionally conservative: structured JSON outputs
    are compact, and over-allocating tokens on local models wastes GPU time
    without improving quality.  Higher effort tiers are reserved for dense
    sections that require longer, more detailed finding arrays.

    Args:
        effort: Case-insensitive effort level string.  Recognised values are
            ``"low"``, ``"medium"``, and ``"high"``.  Any unrecognised value
            is treated as ``"medium"``.

    Returns:
        Maximum number of new tokens the Ollama backend is allowed to
        generate: ``700`` for ``"low"``, ``1100`` for ``"medium"``,
        ``1800`` for ``"high"``.
    """
    # Conservative defaults; higher effort allows longer structured outputs.
    effort = (effort or "medium").lower()
    if effort == "low":
        return 700
    if effort == "high":
        return 1800
    return 1100


class AIProvider:
    async def generate_text(self, prompt: str) -> str:
        cfg = _effective_ai_config()
        prompt = _guardrailed_prompt(prompt, cfg.additional_system_instructions)
        if cfg.provider == "ollama":
            return await self._generate_text_ollama(prompt, cfg)
        if cfg.provider == "gemini":
            return await self._generate_text_gemini(prompt, cfg)
        raise ValueError(f"Unknown AI provider: {cfg.provider}")

    async def _generate_text_ollama(self, prompt: str, cfg: _EffectiveAIConfig) -> str:
        endpoint = (cfg.endpoint_url or "").rstrip("/")
        if not endpoint:
            raise ValueError("Ollama endpoint_url is required.")
        num_predict = _effort_num_predict(cfg.effort)
        async with httpx.AsyncClient(timeout=180.0) as client:
            try:
                response = await client.post(
                    f"{endpoint}/api/generate",
                    json={
                        "model": cfg.model_name,
                        "prompt": prompt,
                        "stream": False,
                        "options": {
                            "temperature": 0,
                            "top_p": 0.1,
                            "num_predict": num_predict,
                        },
                    },
                )
                response.raise_for_status()
                return (response.json() or {}).get("response", "") or ""
            except httpx.ConnectError as exc:
                raise RuntimeError("Cannot connect to local Ollama instance.") from exc
            except httpx.HTTPStatusError as exc:
                body = (exc.response.text or "").strip()
                print(f"[ai_provider] Ollama HTTP {exc.response.status_code}: {body}", flush=True)
                raise

    async def _generate_text_gemini(self, prompt: str, cfg: _EffectiveAIConfig) -> str:
        if not cfg.api_key:
            raise ValueError("API key is required for Gemini.")

        # Effort → max output tokens (best-effort; Gemini may ignore for some models).
        max_output_tokens = 512 if cfg.effort == "low" else 1024 if cfg.effort == "medium" else 2048

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=cfg.api_key)
            gen_cfg = types.GenerateContentConfig(
                temperature=0,
                max_output_tokens=max_output_tokens,
            )
            resp = await client.aio.models.generate_content(
                model=cfg.model_name,
                contents=prompt,
                config=gen_cfg,
            )
            return resp.text or ""
        except ImportError:
            # Fallback for environments still on google-generativeai
            import google.generativeai as legacy_genai

            legacy_genai.configure(api_key=cfg.api_key)
            legacy_model = legacy_genai.GenerativeModel(cfg.model_name)
            resp = await asyncio.to_thread(legacy_model.generate_content, prompt)
            return resp.text if resp and resp.text else ""
        except Exception as exc:
            detail = getattr(exc, "message", "") or str(exc)
            print(f"[ai_provider] Gemini error: {detail}", flush=True)
            raise


ai_provider = AIProvider()
