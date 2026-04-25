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
        else:
            raise ValueError(f"Unknown AI provider: {self.provider}")

    async def _generate_text_ollama(self, prompt: str) -> str:
        """Generate text using Ollama local model."""
        async with httpx.AsyncClient(timeout=120.0) as client:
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

ai_provider = AIProvider()
