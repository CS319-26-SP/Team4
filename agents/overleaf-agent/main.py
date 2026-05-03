import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import process_submission, router
from core.db import close_db, get_pool, init_db
from models.schemas import ErrorResponse
from services.job_manager import job_manager

logger = logging.getLogger(__name__)

_CHECK_INTERVAL = 12 * 3600  # check every 12 h — never misses the 3-day mark by more than 12 h
_JOB_POLL_INTERVAL = 2
_SESSION_RENEW_LOCK = 81001


async def _session_renewal_loop() -> None:
    """Periodically validate and refresh the Overleaf browser session.

    Runs continuously as a background task for the lifetime of the application.
    Every 12 hours it acquires a PostgreSQL advisory lock so that only one
    replica performs the renewal, checks whether the persisted session is still
    valid, and re-authenticates via HTTP login if the session has expired.
    Credentials must be present in settings; if they are not, a warning is
    logged and the renewal is skipped until the next interval.
    """
    while True:
        lock_connection = None
        try:
            from services.scraper import _ensure_session_fresh, _http_login_to_overleaf
            from core.config import settings
            from services.session_store import (
                load_overleaf_session,
                save_overleaf_session,
            )

            lock_connection = await get_pool().acquire()
            locked = await lock_connection.fetchval(
                "SELECT pg_try_advisory_lock($1)",
                _SESSION_RENEW_LOCK,
            )
            if not locked:
                await get_pool().release(lock_connection)
                lock_connection = None
                await asyncio.sleep(_CHECK_INTERVAL)
                continue

            await _ensure_session_fresh()

            if not await load_overleaf_session():
                if settings.overleaf_email and settings.overleaf_password:
                    cookies = await _http_login_to_overleaf()
                    state = {"cookies": cookies, "origins": []}
                    await save_overleaf_session(state)
                    logger.info("[session-renew] re-logged in — %d cookies saved", len(cookies))
                else:
                    logger.warning("[session-renew] no credentials configured — cannot renew")
        except Exception as exc:
            logger.warning("[session-renew] error (will retry in 12 h): %s", exc)
        finally:
            if lock_connection is not None:
                await lock_connection.execute("SELECT pg_advisory_unlock($1)", _SESSION_RENEW_LOCK)
                await get_pool().release(lock_connection)

        await asyncio.sleep(_CHECK_INTERVAL)


async def _job_worker_loop() -> None:
    """Continuously poll the job queue and process submissions one at a time.

    Runs as a background task during the FastAPI application lifespan. On each
    iteration it attempts to claim the next queued job from the database. If a
    job is available it executes the full review pipeline; otherwise it sleeps
    for ``_JOB_POLL_INTERVAL`` seconds before polling again. Unexpected
    exceptions are caught and logged so the loop can self-recover without
    crashing the worker.
    """
    while True:
        try:
            job = await job_manager.claim_next_job()
            if not job:
                await asyncio.sleep(_JOB_POLL_INTERVAL)
                continue
            await process_submission(
                str(job["job_id"]),
                job["url"],
                job["add_comments"],
                job["advanced_comments"],
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[job-worker] error (will retry): %s", exc)
            await asyncio.sleep(_JOB_POLL_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown of all shared application resources.

    FastAPI lifespan context manager that is executed once on startup and once
    on shutdown. On startup it initialises the database connection pool, prunes
    old terminal jobs, recovers stale running jobs, and launches the background
    session-renewal and job-worker tasks. On shutdown it cancels those tasks
    and closes the database pool cleanly.

    Args:
        app: The FastAPI application instance being started or stopped.

    Yields:
        None — control is yielded to FastAPI while the application is running.
    """
    await init_db()
    pruned = await job_manager.prune_terminal_jobs()
    if pruned:
        logger.info("[job-worker] pruned %d old terminal jobs", pruned)
    recovered = await job_manager.recover_stale_running_jobs()
    if recovered:
        logger.info("[job-worker] recovered %d stale running jobs", recovered)
    tasks = [
        asyncio.create_task(_session_renewal_loop()),
        asyncio.create_task(_job_worker_loop()),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
        await close_db()


app = FastAPI(
    title="Overleaf Review Agent",
    version="2.0.0",
    description="Linear AI review pipeline for Overleaf LaTeX projects",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")


@app.get("/api/v1/health")
async def health() -> dict:
    """Return a lightweight liveness probe for the service.

    Used by load balancers, container orchestrators, and monitoring systems to
    confirm the process is alive and accepting requests. No database or
    downstream calls are made.

    Returns:
        A dict with a single ``"status"`` key set to ``"ok"``.
    """
    return {"status": "ok"}


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch all unhandled exceptions and return a structured JSON error response.

    Registered as a FastAPI exception handler for the base ``Exception`` type so
    that any uncaught error surfacing from a route handler or dependency is
    converted to a consistent ``ErrorResponse`` payload with HTTP 500 rather than
    exposing a raw traceback to the caller.

    Args:
        request: The incoming HTTP request that triggered the exception.
        exc: The unhandled exception instance.

    Returns:
        A ``JSONResponse`` with status code 500 and an ``ErrorResponse`` body
        containing the string representation of the exception.
    """
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(message=str(exc)).model_dump(),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
