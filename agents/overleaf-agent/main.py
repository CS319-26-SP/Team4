import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import router
from models.schemas import ErrorResponse

logger = logging.getLogger(__name__)

_CHECK_INTERVAL = 12 * 3600  # check every 12 h — never misses the 3-day mark by more than 12 h


async def _session_renewal_loop() -> None:
    """Runs 24/7. Every 12 h: validates the Overleaf session; re-logs in if expired."""
    while True:
        try:
            from services.scraper import _DATA_DIR, _http_login_to_overleaf, _ensure_session_fresh
            from core.config import settings

            session_file = os.path.join(_DATA_DIR, "overleaf_session.json")

            # Validate: touches mtime if still valid, deletes file if expired
            await _ensure_session_fresh(session_file)

            # If file is gone (expired or never existed), re-login via HTTP
            if not os.path.exists(session_file):
                if settings.overleaf_email and settings.overleaf_password:
                    cookies = await _http_login_to_overleaf()
                    state = {"cookies": cookies, "origins": []}
                    with open(session_file, "w") as f:
                        json.dump(state, f, indent=2)
                    logger.info("[session-renew] re-logged in — %d cookies saved", len(cookies))
                else:
                    logger.warning("[session-renew] no credentials configured — cannot renew")
        except Exception as exc:
            logger.warning("[session-renew] error (will retry in 12 h): %s", exc)

        await asyncio.sleep(_CHECK_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_session_renewal_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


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
    return {"status": "ok"}


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(message=str(exc)).model_dump(),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
