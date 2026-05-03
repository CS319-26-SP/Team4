from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.auth.assignments.router import router as assignments_router
from app.api.v1.auth.evaluations.router import router as evaluations_router
from app.api.v1.auth.papers.router import router as papers_router
from app.api.v1.auth.reviews.router import router as reviews_router
from app.api.v1.admin.router import router as admin_router
from app.api.v1.auth.router import router as auth_router
from app.api.v1.auth.users.router import router as users_router
from app.api.v1.badges.router import router as badges_router
from app.api.v1.dashboard.router import router as dashboard_router
from app.api.v1.games.router import router as games_router
from app.api.v1.health import router as health_router
from app.api.v1.labs.router import router as labs_router
from app.api.v1.venues.router import router as venues_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance.

    Registers CORS middleware to allow requests from the Vite frontend dev
    server and mounts all versioned API routers under the ``/api/v1`` prefix.

    Returns:
        A fully configured :class:`fastapi.FastAPI` application ready to be
        served by an ASGI server such as Uvicorn.
    """
    app = FastAPI(title="BILSEN Review Automation API", version="0.1.0")

    # CORS — allow frontend dev server
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Routers ---
    app.include_router(health_router, prefix="/api/v1", tags=["health"])
    app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
    app.include_router(dashboard_router, prefix="/api/v1/dashboard", tags=["dashboard"])
    app.include_router(papers_router, prefix="/api/v1/auth/papers", tags=["papers"])
    app.include_router(users_router, prefix="/api/v1/auth/users", tags=["users"])
    app.include_router(assignments_router, prefix="/api/v1/auth/assignments", tags=["assignments"])
    app.include_router(reviews_router, prefix="/api/v1/auth/assignments", tags=["reviews"])
    app.include_router(evaluations_router, prefix="/api/v1/auth", tags=["evaluations"])
    app.include_router(venues_router, prefix="/api/v1/venues", tags=["venues"])
    app.include_router(labs_router, prefix="/api/v1/labs", tags=["labs"])
    app.include_router(games_router, prefix="/api/v1/games", tags=["games"])
    app.include_router(badges_router, prefix="/api/v1/badges", tags=["badges"])
    app.include_router(admin_router, prefix="/api/v1/admin", tags=["admin"])

    return app


app = create_app()
