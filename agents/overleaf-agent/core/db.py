from __future__ import annotations

import json
from typing import Any

import asyncpg

from core.config import settings


_pool: asyncpg.Pool | None = None


async def _init_connection(connection: asyncpg.Connection) -> None:
    """Register JSON/JSONB codecs on a freshly opened asyncpg connection.

    Installs ``json.dumps``/``json.loads`` as the encoder and decoder for both
    the ``json`` and ``jsonb`` PostgreSQL types so that columns such as
    ``progress``, ``findings``, ``ai_settings``, and ``empirical_check_results``
    round-trip transparently as Python dicts/lists rather than raw strings.

    Args:
        connection: The newly created ``asyncpg.Connection`` provided by the
            pool's ``init`` hook.
    """
    for type_name in ("json", "jsonb"):
        await connection.set_type_codec(
            type_name,
            encoder=json.dumps,
            decoder=json.loads,
            schema="pg_catalog",
        )


async def init_db() -> None:
    """Initialise the global asyncpg connection pool and ensure tables exist.

    Idempotent — if the pool has already been created the call is a no-op.
    Pool size is capped between 1 and 5 connections, which is sufficient for
    the agent's mostly-serial workload (one pipeline at a time plus a handful
    of API queries). After the pool is up, ``create_tables`` is invoked to
    apply the schema for first-time deployments.
    """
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
    """Close the global asyncpg connection pool, if one is open.

    Safe to call multiple times. Used by the FastAPI shutdown hook in
    :mod:`main` to release Postgres connections cleanly when the service
    is terminated.
    """
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    """Return the active asyncpg connection pool.

    Returns:
        The shared ``asyncpg.Pool`` initialised by :func:`init_db`.

    Raises:
        RuntimeError: If the pool has not been initialised yet (i.e. the
            FastAPI startup hook has not run).
    """
    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    return _pool


async def create_tables() -> None:
    """Create the agent's Postgres schema if it does not already exist.

    Runs ``CREATE TABLE IF NOT EXISTS`` and ``CREATE INDEX IF NOT EXISTS``
    statements for the two tables the agent owns:

    * ``overleaf_agent_jobs`` — one row per submission, with progress,
      findings, results and lifecycle timestamps. Two unique indexes prevent
      more than one active (queued/running) job per Overleaf URL, plus a
      queue index ordered by ``created_at`` for fast FIFO claiming.
    * ``overleaf_agent_kv`` — generic key/value store used for the
      Overleaf session cookie blob.

    Safe to run on every startup; existing tables and indexes are left
    untouched.
    """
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
    """Convert an ``asyncpg.Record`` to a plain ``dict`` while preserving ``None``.

    A small adapter used by the job manager to return JSON-serialisable
    rows from query helpers. ``None`` (i.e. "no row found") is propagated
    unchanged so callers can distinguish "absent" from "empty record".

    Args:
        record: The row returned by ``connection.fetchrow``/``fetch``, or
            ``None`` if no row matched.

    Returns:
        ``dict(record)`` when a record is supplied, otherwise ``None``.
    """
    return dict(record) if record is not None else None
