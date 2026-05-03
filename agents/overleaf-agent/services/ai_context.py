from __future__ import annotations

from contextlib import asynccontextmanager
from contextvars import ContextVar

from models.schemas import AISettings


_CURRENT_AI_SETTINGS: ContextVar[AISettings | None] = ContextVar(
    "overleaf_agent_current_ai_settings", default=None
)


def get_ai_settings() -> AISettings | None:
    return _CURRENT_AI_SETTINGS.get()


@asynccontextmanager
async def use_ai_settings(ai_settings: AISettings | None):
    token = _CURRENT_AI_SETTINGS.set(ai_settings)
    try:
        yield
    finally:
        _CURRENT_AI_SETTINGS.reset(token)

