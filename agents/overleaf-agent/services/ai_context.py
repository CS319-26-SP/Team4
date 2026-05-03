from __future__ import annotations

from contextlib import asynccontextmanager
from contextvars import ContextVar

from models.schemas import AISettings


_CURRENT_AI_SETTINGS: ContextVar[AISettings | None] = ContextVar(
    "overleaf_agent_current_ai_settings", default=None
)


def get_ai_settings() -> AISettings | None:
    """Return the AI settings bound to the current async context, if any.

    Reads from the ``_CURRENT_AI_SETTINGS`` context variable, which is
    populated for the duration of a request by :func:`use_ai_settings`.
    When called outside a managed context (e.g. during startup or in
    background tasks that were not spawned inside ``use_ai_settings``),
    returns ``None`` and the caller should fall back to global environment
    settings.

    Returns:
        The :class:`~models.schemas.AISettings` instance injected for the
        current async task, or ``None`` if no override is active.
    """
    return _CURRENT_AI_SETTINGS.get()


@asynccontextmanager
async def use_ai_settings(ai_settings: AISettings | None):
    """Async context manager that pins AI settings to the current task context.

    Sets the ``_CURRENT_AI_SETTINGS`` context variable for the duration of
    the ``async with`` block, then restores the previous value on exit.
    This makes per-request AI configuration (provider, model, API key, etc.)
    available to any downstream coroutine without threading globals or
    passing arguments through every call site.

    Example::

        async with use_ai_settings(request_ai_settings):
            result = await generate_review(latex_text)

    Args:
        ai_settings: The :class:`~models.schemas.AISettings` to activate for
            the duration of the block, or ``None`` to explicitly clear any
            inherited override.

    Yields:
        Nothing; the context variable is set as a side effect.
    """
    token = _CURRENT_AI_SETTINGS.set(ai_settings)
    try:
        yield
    finally:
        _CURRENT_AI_SETTINGS.reset(token)

