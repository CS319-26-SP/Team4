# System Architecture

## Overview

`lab-paper-management-system` is structured as a lightweight monorepo with independently deployable frontend and backend services.

- Backend: FastAPI (`backend/`)
- Frontend: JavaScript + npm (`frontend/`)
- Database: PostgreSQL 16 (`postgres` container)

## High-Level Design

1. User accesses UI on the frontend service.
2. Frontend communicates with FastAPI REST endpoints.
3. FastAPI persists and retrieves domain data from PostgreSQL.

## Backend Architecture (`backend/`)

- `app/main.py`: FastAPI application factory and route registration.
- `app/api/`: Versioned API modules.
- `app/core/`: Configuration and database engine/session management.
- `tests/`: Unit and integration tests.
- `alembic/`: Migration scripts and versioning.

## Frontend Architecture (`frontend/`)

- `index.html`: Application shell.
- `src/main.js`: Frontend entrypoint.
- `package.json`: npm scripts and tooling.

## Data Layer

- PostgreSQL 16 is the primary relational store.
- SQLAlchemy 2.0 async engine/session is required.
- Alembic handles schema evolution and version tracking.

## Runtime & Orchestration

- `docker-compose.yml` orchestrates `postgres`, `fastapi-app`, and `frontend` services.
- PostgreSQL health checks gate backend startup.
- Environment variables are defined in `.env` (bootstrapped from `.env.example`).
