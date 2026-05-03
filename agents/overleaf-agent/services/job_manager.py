from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from core.db import coerce_record, get_pool


ACTIVE_STATUSES = {"queued", "running"}
DEFAULT_PROGRESS = {
    "total_files": 0,
    "files_processed": 0,
    "total_findings": 0,
    "comments_posted": 0,
    "comments_failed": 0,
}

# Queue rules:
# - only one job runs at a time
# - duplicate submissions for the same URL reuse the active job
# - terminal jobs remain queryable until explicit cleanup/pruning


class JobManager:
    """Persistence layer for the durable Overleaf review job queue."""

    async def create_or_reuse_job(
        self,
        *,
        url: str,
        add_comments: bool,
        advanced_comments: bool,
        ai_settings: Any | None,
    ) -> tuple[dict[str, Any], bool]:
        """Insert a queued job unless the same URL already has an active one."""

        pool = get_pool()
        ai_settings_json = ai_settings
        if hasattr(ai_settings, "model_dump"):
            ai_settings_json = ai_settings.model_dump(mode="json")
        async with pool.acquire() as connection:
            async with connection.transaction():
                # Lock any existing active row first so concurrent submissions
                # cannot both conclude that they should create a new job.
                existing = await connection.fetchrow(
                    """
                    SELECT *
                    FROM overleaf_agent_jobs
                    WHERE url = $1 AND status = ANY($2::text[])
                    ORDER BY created_at ASC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    url,
                    list(ACTIVE_STATUSES),
                )
                if existing:
                    return dict(existing), True

                job_id = uuid.uuid4()
                created = await connection.fetchrow(
                    """
                    INSERT INTO overleaf_agent_jobs (
                        job_id,
                        url,
                        status,
                        progress,
                        findings,
                        ai_settings,
                        add_comments,
                        advanced_comments
                    )
                    VALUES ($1, $2, 'queued', $3::jsonb, '[]'::jsonb, $4::jsonb, $5, $6)
                    ON CONFLICT (url) WHERE status IN ('queued', 'running') DO NOTHING
                    RETURNING *
                    """,
                    job_id,
                    url,
                    DEFAULT_PROGRESS,
                    ai_settings_json,
                    add_comments,
                    advanced_comments,
                )
                if not created:
                    # Another process may have inserted the active row after
                    # the initial SELECT but before this INSERT completed.
                    existing = await connection.fetchrow(
                        """
                        SELECT *
                        FROM overleaf_agent_jobs
                        WHERE url = $1 AND status = ANY($2::text[])
                        ORDER BY created_at ASC
                        LIMIT 1
                        """,
                        url,
                        list(ACTIVE_STATUSES),
                    )
                    if existing:
                        return dict(existing), True
                    raise RuntimeError("Failed to create or reuse active Overleaf agent job")
        return dict(created), False

    async def claim_next_job(self) -> dict[str, Any] | None:
        """Mark the oldest queued job as running when the worker is idle."""

        pool = get_pool()
        async with pool.acquire() as connection:
            async with connection.transaction():
                # Serial execution keeps browser automation and progress
                # reporting predictable, and simplifies crash recovery.
                await connection.execute(
                    "LOCK TABLE overleaf_agent_jobs IN SHARE ROW EXCLUSIVE MODE"
                )
                running_exists = await connection.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM overleaf_agent_jobs WHERE status = 'running')"
                )
                if running_exists:
                    return None
                row = await connection.fetchrow(
                    """
                    SELECT job_id
                    FROM overleaf_agent_jobs
                    WHERE status = 'queued'
                    ORDER BY created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                    """
                )
                if not row:
                    return None
                claimed = await connection.fetchrow(
                    """
                    UPDATE overleaf_agent_jobs
                    SET status = 'running', started_at = now(), error = NULL
                    WHERE job_id = $1
                    RETURNING *
                    """,
                    row["job_id"],
                )
        return coerce_record(claimed)

    async def recover_stale_running_jobs(self) -> int:
        """Requeue jobs that were left running by a crashed worker."""

        pool = get_pool()
        async with pool.acquire() as connection:
            result = await connection.execute(
                """
                UPDATE overleaf_agent_jobs
                SET status = 'queued', started_at = NULL, error = NULL
                WHERE status = 'running'
                """
            )
        return int(result.split()[-1])

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        """Fetch one job by ID, returning None for malformed UUIDs."""

        try:
            job_uuid = uuid.UUID(job_id)
        except ValueError:
            return None
        pool = get_pool()
        async with pool.acquire() as connection:
            row = await connection.fetchrow(
                "SELECT * FROM overleaf_agent_jobs WHERE job_id = $1",
                job_uuid,
            )
        return coerce_record(row)

    async def update_job(self, job_id: str, updates: dict[str, Any]) -> None:
        """Update a job's whitelisted fields and stamp terminal completion."""

        if not updates:
            return
        allowed = {
            "status",
            "result",
            "findings",
            "empirical_check_results",
            "error",
            "ai_settings",
        }
        assignments = []
        values: list[Any] = []
        for key, value in updates.items():
            if key not in allowed:
                continue
            values.append(value)
            placeholder = f"${len(values) + 1}"
            if key in {"result", "findings", "empirical_check_results", "ai_settings"}:
                placeholder += "::jsonb"
            assignments.append(f"{key} = {placeholder}")
        if not assignments:
            return
        if updates.get("status") in {"completed", "failed"}:
            assignments.append("completed_at = now()")
        pool = get_pool()
        async with pool.acquire() as connection:
            await connection.execute(
                f"UPDATE overleaf_agent_jobs SET {', '.join(assignments)} WHERE job_id = $1",
                uuid.UUID(job_id),
                *values,
            )

    async def update_progress(self, job_id: str, progress_updates: dict[str, Any]) -> None:
        """Merge partial progress fields into the stored JSON progress blob."""

        job = await self.get_job(job_id)
        if not job:
            return
        progress = dict(job.get("progress") or {})
        progress.update(progress_updates)
        pool = get_pool()
        async with pool.acquire() as connection:
            await connection.execute(
                "UPDATE overleaf_agent_jobs SET progress = $2::jsonb WHERE job_id = $1",
                uuid.UUID(job_id),
                progress,
            )

    async def get_queue_position(self, job_id: str) -> int | None:
        """Return 0 for running jobs, a 1-based position for queued jobs."""

        job = await self.get_job(job_id)
        if not job:
            return None
        if job.get("status") == "running":
            return 0
        if job.get("status") != "queued":
            return None
        pool = get_pool()
        async with pool.acquire() as connection:
            position = await connection.fetchval(
                """
                SELECT COUNT(*)::int
                FROM overleaf_agent_jobs
                WHERE status = 'queued'
                  AND created_at <= (
                      SELECT created_at FROM overleaf_agent_jobs WHERE job_id = $1
                  )
                """,
                uuid.UUID(job_id),
            )
        return position

    async def delete_job(self, job_id: str) -> bool:
        """Delete a terminal job only; queued/running jobs are protected."""

        try:
            job_uuid = uuid.UUID(job_id)
        except ValueError:
            return False
        pool = get_pool()
        async with pool.acquire() as connection:
            result = await connection.execute(
                """
                DELETE FROM overleaf_agent_jobs
                WHERE job_id = $1
                  AND status IN ('completed', 'failed')
                """,
                job_uuid,
            )
        return int(result.split()[-1]) > 0

    async def prune_terminal_jobs(self, *, older_than_hours: int = 24) -> int:
        """Remove old completed/failed jobs to keep the queue table bounded."""

        pool = get_pool()
        async with pool.acquire() as connection:
            result = await connection.execute(
                """
                DELETE FROM overleaf_agent_jobs
                WHERE status IN ('completed', 'failed')
                  AND COALESCE(completed_at, created_at) < now() - $1::interval
                """,
                timedelta(hours=older_than_hours),
            )
        return int(result.split()[-1])


job_manager = JobManager()
