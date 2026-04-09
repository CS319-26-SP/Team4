# Why This Repository Is Structured This Way

This document explains why each important file/folder exists and what it includes.

## Root-Level Files

- `README.md`
  - Main onboarding guide.
  - Includes Docker startup, full project setup, local development, and team workflow.

- `docker-compose.yml`
  - Defines multi-service runtime (`postgres`, `fastapi-app`, `frontend`).
  - Includes PostgreSQL health checks and service dependencies.

- `.env.example`
  - Safe template of required environment variables.
  - Used to create local `.env` without committing secrets.

- `.gitignore`
  - Prevents committing generated files, caches, local env files, and secrets.

- `.gitmessage`
  - Team commit template based on Conventional Commits.
  - Enforces consistent commit structure and message quality.

- `pyproject.toml`
  - Root `uv` workspace config.
  - Shared Ruff settings and backend workspace membership.

- `explainign.md`
  - This file: quick architectural intent and file-by-file purpose.

## Documentation / AI Governance

- `.ai/agents.md`
  - Mandatory AI coding rules.
  - Enforces async backend patterns, SQLAlchemy async usage, Pydantic v2, and commit standards.

- `.ai/architecture.md`
  - High-level system architecture and runtime design.
  - Describes service interactions and repository boundaries.

## Backend (`backend/`)

- `backend/pyproject.toml`
  - Python package metadata and dependencies.
  - Includes FastAPI, SQLAlchemy 2.0 async stack, Alembic, and dev tooling.

- `backend/Dockerfile`
  - Container image recipe for backend service.
  - Uses Python 3.12 and `uv` for fast dependency sync and startup.

- `backend/app/main.py`
  - FastAPI app entrypoint and router registration.

- `backend/app/api/v1/health.py`
  - Health endpoint implementation.
  - Includes async DB connectivity check.

- `backend/app/core/config.py`
  - Centralized settings model via Pydantic v2 settings.
  - Builds async database URL from environment variables.

- `backend/app/core/db.py`
  - Async SQLAlchemy engine/session setup.
  - Provides dependency-ready async session generator.

- `backend/tests/test_health.py`
  - Baseline backend test for health endpoint.

- `backend/alembic.ini` + `backend/alembic/`
  - Migration framework config and migration script location.

## Frontend (`frontend/`)

- `frontend/package.json`
  - npm scripts (`dev`, `build`, `preview`, formatting checks).
  - Defines Vite + Prettier toolchain.

- `frontend/Dockerfile`
  - Container image recipe for frontend dev server.

- `frontend/index.html`
  - Frontend shell page loaded by Vite.

- `frontend/src/main.js`
  - Frontend JavaScript entrypoint.

- `frontend/.prettierrc`
  - Shared frontend formatting rules.

## Deliverables

- `Deliverables/`
  - Preserved course/project deliverables (`D1`, `D2`, `D3`).
