import asyncio
import httpx
from core.config import settings

class AIProvider:
    def __init__(self):
        self.provider = settings.ai_provider

    async def generate_text(self, prompt: str) -> str:
        if self.provider == "ollama":
            return await self._generate_text_ollama(prompt)
        elif self.provider == "gemini":
            return await self._generate_text_gemini(prompt)
        elif self.provider == "openai":
            return await self._generate_text_openai(prompt)
        elif self.provider == "nvidia_nim":
            return await self._generate_text_nvidia_nim(prompt)
        else:
            raise ValueError(f"Unknown AI provider: {self.provider}")

    async def _generate_text_ollama(self, prompt: str) -> str:
        """Generate text using Ollama local model."""
        async with httpx.AsyncClient(timeout=120.0) as client:
            try:
                response = await client.post(
                    f"{settings.ollama_base_url}/api/generate",
                    json={
                        "model": settings.ollama_model,
                        "prompt": prompt,
                        "stream": False,
                        "options": {
                            "temperature": 0,
                            "top_p": 0.1,
                        },
                    },
                )
                response.raise_for_status()
                result = response.json()
                return result.get("response", "")
            except httpx.HTTPStatusError as exc:
                body = (exc.response.text or "").strip()
                print(f"[ai_provider] Ollama HTTP {exc.response.status_code}: {body}", flush=True)
                raise

    async def _generate_text_openai(self, prompt: str) -> str:
        """Generate text using OpenAI-compatible API (OpenAI, Azure, etc.)."""
        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is not set.")
        async with httpx.AsyncClient(timeout=120.0) as client:
            try:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": settings.openai_model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0,
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as exc:
                body = (exc.response.text or "").strip()
                print(f"[ai_provider] OpenAI HTTP {exc.response.status_code}: {body}", flush=True)
                raise

    async def _generate_text_nvidia_nim(self, prompt: str) -> str:
        """Generate text using NVIDIA NIM (OpenAI-compatible endpoint)."""
        api_key = settings.resolved_nvidia_nim_api_key
        if not api_key:
            raise ValueError("NVIDIA_NIM_API_KEY (or NIM_API_KEY) is not set.")
        async with httpx.AsyncClient(timeout=120.0) as client:
            try:
                response = await client.post(
                    f"{settings.resolved_nvidia_nim_base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": settings.resolved_nvidia_nim_model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0,
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as exc:
                body = (exc.response.text or "").strip()
                print(f"[ai_provider] NVIDIA NIM HTTP {exc.response.status_code}: {body}", flush=True)
                raise

    async def _generate_text_gemini(self, prompt: str) -> str:
        """Generate text using Google Gemini API."""
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not set.")

        try:
            from google import genai

            client = genai.Client(api_key=settings.gemini_api_key)
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=settings.gemini_model,
                contents=prompt,
            )
            return response.text or ""
        except ImportError:
            import google.generativeai as legacy_genai

            legacy_genai.configure(api_key=settings.gemini_api_key)
            legacy_model = legacy_genai.GenerativeModel(settings.gemini_model)
            response = await asyncio.to_thread(legacy_model.generate_content, prompt)
            return response.text if response and response.text else ""
        except Exception as exc:
            detail = getattr(exc, "message", "") or str(exc)
            print(f"[ai_provider] Gemini error: {detail}", flush=True)
            raise

ai_provider = AIProvider()
