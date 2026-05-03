from fastapi import APIRouter
from sqlalchemy import text

from app.core.db import engine

router = APIRouter()


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Report whether the API and its database are reachable.

    Acquires a short-lived connection from the async SQLAlchemy engine and
    runs a trivial ``SELECT 1`` to confirm round-trip connectivity to
    PostgreSQL. Used by container orchestrators and uptime probes — any
    non-200 response indicates the backend is unhealthy.

    Returns:
        A dict ``{"status": "ok"}`` when the database round-trip succeeds.

    Raises:
        Exception: Any database-connectivity error (connection refused,
            timeout, auth failure) is allowed to propagate so the probe
            sees a 500 response.
    """
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ok"}
