# System Architecture

## Overview

`lab-paper-management-system` (R2R) is a monorepo with three independently deployable application services and one AI agent service.

- Backend API: FastAPI (`backend/`)
- Frontend: JavaScript + Vite (`frontend/`)
- Database: PostgreSQL 16 (`postgres` container)
- Overleaf Agent: Standalone FastAPI + Playwright (`agents/overleaf-agent/`)

## High-Level Design

```
User Browser
    │
    ▼
frontend :5173  ──── REST (JWT + X-Lab-Id) ────►  fastapi-app :8000
                                                         │
                                                         └── PostgreSQL :5432

frontend :5173  ──── REST ────────────────────►  overleaf-agent :8001
                                                         │
                                                         └── Overleaf (external, via Playwright)
                                                         └── Gemini / Ollama API (external)
```

1. User accesses UI on the frontend service.
2. Frontend communicates with `fastapi-app` for all domain operations (papers, reviews, labs, auth).
3. `fastapi-app` persists data to PostgreSQL.
4. Frontend (or any HTTP client) calls `overleaf-agent` directly to trigger AI-powered paper reviews from Overleaf. The agent is fire-and-forget: submit a URL, poll for results.

## Backend Architecture (`backend/`)

- `app/main.py`: FastAPI application factory and route registration.
- `app/api/v1/`: Versioned REST endpoints grouped by domain (auth, papers, assignments, labs, dashboard, venues, games).
- `app/core/`: Pydantic Settings config, async SQLAlchemy engine/session, JWT security, and request dependencies.
- `app/models/`: SQLAlchemy ORM models (all async, all inherit `DeclarativeBase`).
- `alembic/`: Schema migration scripts.
- `tests/`: pytest unit tests (async mocks, no live DB required).

## Overleaf Agent Architecture (`agents/overleaf-agent/`)

An isolated FastAPI service (port 8001) that is **not** part of the root uv workspace. Its own `requirements.txt` lists Playwright, google-genai, and other AI/scraping deps.

- `main.py`: FastAPI app factory, CORS, global error handler.
- `api/routes.py`: `POST /api/v1/submissions` (async job creation) + `GET /api/v1/jobs/{id}` (polling).
- `core/config.py`: Pydantic Settings — loads AI provider and Overleaf credentials from env vars.
- `services/scraper.py`: Playwright headless Chromium — logs into Overleaf, traverses file tree, extracts `.tex` content. Saves browser session to `AGENT_DATA_DIR/overleaf_session.json`.
- `services/ai_reviewer.py`: Sends LaTeX to Gemini (or Ollama), parses structured review findings.
- `services/editor.py`: Posts review findings as comments back into the Overleaf editor.
- `services/job_manager.py`: In-memory job lifecycle tracker (lost on restart).
- `services/dedup.py`: In-memory deduplication cache to prevent duplicate comments per project.

## Frontend Architecture (`frontend/`)

- `index.html`: Single application shell; multiple page sections toggled via CSS `hidden` class.
- `src/services/api.js`: Centralized fetch wrapper — attaches `Authorization: Bearer` and `X-Lab-Id` headers.
- `src/pages/`: One JS module per view; routing is manual DOM visibility toggling.

## Data Layer

- PostgreSQL 16 is the primary relational store for all domain data.
- SQLAlchemy 2.0 async engine/session is required for all backend DB operations.
- Alembic handles schema evolution and versioning.
- The Overleaf Agent has **no database** — all job state is in-memory.

## Runtime & Orchestration

`docker-compose.yml` orchestrates four services: `postgres`, `fastapi-app`, `frontend`, `overleaf-agent`.

- `postgres` health check gates `fastapi-app` startup.
- `overleaf-agent` depends on `fastapi-app` (for network co-location) but has no hard data dependency on the main backend.
- `overleaf_agent_data` named volume persists the Overleaf session file and debug screenshots across container restarts.
- All environment variables flow from the root `.env` (bootstrapped from `.env.example`).
