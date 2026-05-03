from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from core.db import get_pool


_SESSION_KEY = "overleaf_session"
_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
_SESSION_FILE = _DATA_DIR / "overleaf_session.json"


async def load_overleaf_session() -> dict[str, Any] | None:
    row = await load_overleaf_session_record()
    return row["value"] if row else await _import_file_session()


async def load_overleaf_session_record() -> dict[str, Any] | None:
    pool = get_pool()
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT value, updated_at FROM overleaf_agent_kv WHERE key = $1",
            _SESSION_KEY,
        )
    return dict(row) if row else None


async def save_overleaf_session(state: dict[str, Any]) -> None:
    pool = get_pool()
    async with pool.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO overleaf_agent_kv (key, value)
            VALUES ($1, $2::jsonb)
            ON CONFLICT (key) DO UPDATE
            SET value = EXCLUDED.value, updated_at = now()
            """,
            _SESSION_KEY,
            state,
        )


async def delete_overleaf_session() -> None:
    pool = get_pool()
    async with pool.acquire() as connection:
        await connection.execute("DELETE FROM overleaf_agent_kv WHERE key = $1", _SESSION_KEY)


async def touch_overleaf_session() -> None:
    pool = get_pool()
    async with pool.acquire() as connection:
        await connection.execute(
            "UPDATE overleaf_agent_kv SET updated_at = now() WHERE key = $1",
            _SESSION_KEY,
        )


async def _import_file_session() -> dict[str, Any] | None:
    if not _SESSION_FILE.exists():
        return None
    try:
        state = json.loads(_SESSION_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    await save_overleaf_session(state)
    try:
        _SESSION_FILE.unlink()
    except OSError:
        pass
    return state


def session_age_seconds(updated_at: datetime) -> float:
    return (datetime.now(updated_at.tzinfo) - updated_at).total_seconds()
