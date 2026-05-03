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
    user_pref = (additional_system_instructions or "").strip()
    return CORE_SYSTEM_PROMPT + "\nUser Preferences: " + (user_pref if user_pref else "(none)") + "\n\n" + prompt


@dataclass(frozen=True)
class _EffectiveAIConfig:
    provider: str
    api_key: str | None
    endpoint_url: str | None
    model_name: str
    effort: str
    additional_system_instructions: str | None


def _effective_ai_config() -> _EffectiveAIConfig:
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
