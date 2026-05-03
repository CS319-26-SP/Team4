from __future__ import annotations

import json
from typing import Any

import asyncpg

from core.config import settings


_pool: asyncpg.Pool | None = None


async def _init_connection(connection: asyncpg.Connection) -> None:
    for type_name in ("json", "jsonb"):
        await connection.set_type_codec(
            type_name,
            encoder=json.dumps,
            decoder=json.loads,
            schema="pg_catalog",
        )


async def init_db() -> None:
    global _pool
    if _pool is not None:
        return
    _pool = await asyncpg.create_pool(
        dsn=settings.postgres_dsn,
        min_size=1,
        max_size=5,
        init=_init_connection,
    )
    await create_tables()


async def close_db() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    return _pool


async def create_tables() -> None:
    pool = get_pool()
    async with pool.acquire() as connection:
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS overleaf_agent_jobs (
                job_id UUID PRIMARY KEY,
                url TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                started_at TIMESTAMPTZ,
                completed_at TIMESTAMPTZ,
                progress JSONB NOT NULL DEFAULT '{}'::jsonb,
                findings JSONB NOT NULL DEFAULT '[]'::jsonb,
                result JSONB,
                empirical_check_results JSONB,
                error TEXT,
                ai_settings JSONB,
                add_comments BOOLEAN NOT NULL DEFAULT false,
                advanced_comments BOOLEAN NOT NULL DEFAULT false
            )
            """
        )
        await connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_overleaf_agent_jobs_active_url
            ON overleaf_agent_jobs (url, created_at)
            WHERE status IN ('queued', 'running')
            """
        )
        await connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_overleaf_agent_jobs_active_url
            ON overleaf_agent_jobs (url)
            WHERE status IN ('queued', 'running')
            """
        )
        await connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_overleaf_agent_jobs_queue
            ON overleaf_agent_jobs (created_at)
            WHERE status = 'queued'
            """
        )
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS overleaf_agent_kv (
                key TEXT PRIMARY KEY,
                value JSONB NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )


def coerce_record(record: asyncpg.Record | None) -> dict[str, Any] | None:
    return dict(record) if record is not None else None
