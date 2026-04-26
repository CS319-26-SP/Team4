# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Coding Guidelines

**Think Before Coding** — State assumptions explicitly. If uncertain, ask. If multiple interpretations exist, present them. If a simpler approach exists, say so.

**Simplicity First** — Minimum code that solves the problem. No speculative features, abstractions for single use, or impossible-scenario error handling. If you write 200 lines and it could be 50, rewrite it.

**Surgical Changes** — Touch only what you must. Don't "improve" adjacent code, comments, or formatting. Match existing style. When your changes create orphan imports/variables, remove them; don't touch pre-existing dead code unless asked.

**Goal-Driven Execution** — Transform tasks into verifiable goals. For multi-step tasks, state a brief plan with verify steps before implementing.

## Project Overview

Lab Paper Management System - A monorepo containing a FastAPI backend and JavaScript frontend for managing lab papers, orchestrated with Docker Compose and PostgreSQL 16.

## Essential Development Commands

### Docker-based Development (Recommended)

```bash
# Start all services (backend, frontend, postgres)
docker compose up --build

# Stop all services
docker compose down

# View logs for specific service
docker compose logs -f fastapi-app
docker compose logs -f frontend
```

### Local Backend Development (uv)

```bash
cd backend

# Install/sync dependencies (including dev dependencies)
uv sync --dev

# Run backend server with hot reload
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run linting
uv run ruff check .

# Run tests
uv run pytest -q

# Run tests with verbose output
uv run pytest -v

# Run specific test file
uv run pytest tests/test_health.py

# Database migrations
uv run alembic revision --autogenerate -m "description"
uv run alembic upgrade head
uv run alembic downgrade -1
```

### Local Frontend Development (npm)

```bash
cd frontend

# Install dependencies
npm install

# Run dev server with hot reload
npm run dev

# Build for production
npm run build

# Format code
npm run format

# Check formatting
npm run format:check
```

## Architecture Overview

### Backend Structure (`backend/`)

**FastAPI application with SQLAlchemy 2.0 async + Pydantic v2**

- `app/main.py`: FastAPI application factory with route registration
- `app/api/v1/`: Versioned API endpoints (e.g., `health.py`)
- `app/core/config.py`: Pydantic Settings for environment configuration
- `app/core/db.py`: SQLAlchemy async engine and session management
- `alembic/`: Database migration scripts and versioning
- `tests/`: Unit and integration tests using pytest

**Key patterns:**

- All database operations must use `async/await` end-to-end
- Use `get_db_session()` dependency for database access
- Settings loaded from `.env` via `pydantic_settings.BaseSettings`
- Database URL: `postgresql+asyncpg://user:pass@host:port/db`

### Frontend Structure (`frontend/`)

Minimal JavaScript frontend with Vite:

- `index.html`: Application shell
- `src/main.js`: Frontend entrypoint
- Communicates with backend at `http://localhost:8000/api/v1`

### Database Layer

- PostgreSQL 16 (container name: `lpm-postgres`)
- SQLAlchemy 2.0 with async engine/session
- Alembic for schema migrations
- Health checks gate backend startup in docker-compose

### Environment Configuration

- `.env.example`: Template with all required variables (committed)
- `.env`: Local values (gitignored)
- Bootstrap: `cp .env.example .env`

Default database credentials:

- User: `postgres`
- Password: `postgres`
- Database: `lab_papers`
- Host: `postgres` (Docker) or `localhost` (local dev)
- Port: `5432`

## Backend Engineering Requirements

**MANDATORY patterns from `.ai/agents.md`:**

1. **All backend code must use `async/await` throughout**
2. **Database access must use SQLAlchemy 2.0 async engine and async sessions**
3. **All data validation and schema models must use Pydantic v2**
4. **New endpoints must include tests in `backend/tests/`**

Example test structure:

```python
from fastapi.testclient import TestClient
from app.main import app

def test_example() -> None:
    client = TestClient(app)
    response = client.get("/api/v1/endpoint")
    assert response.status_code == 200
```

## Git Workflow

### Commit Message Format (Conventional Commits)

**Format:** `<type>(<scope>): <description>`

**Allowed types:** `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

**Requirements:**

- Use imperative mood ("add" not "added")
- Max 50 characters for subject line
- Example: `feat(auth): add login endpoint`

**Activate template:**

```bash
git config commit.template .gitmessage
```

### Branching Strategy

1. Feature branches: branch from `development` (e.g., `feature/paper-upload`)
2. Development branch: merge features via pull requests
3. Main branch: promote stable releases from `development`
4. Merge policy: **Squash and Merge** for clean history

## Code Quality Standards

### Python (Backend)

- Linter/Formatter: **Ruff**
- Line length: 100 characters
- Target: Python 3.12+
- Lint rules: E, F, I, UP, B (see `pyproject.toml`)

### JavaScript (Frontend)

- Formatter: **Prettier**
- Config in `package.json`

## Testing

- Test framework: **pytest** with **pytest-asyncio**
- Test client: `TestClient` from FastAPI
- All new backend endpoints require tests
- Run with: `uv run pytest -v` (from root or `backend/`)

**Test patterns:**

- Unit tests should mock database connections for speed
- Integration tests that require real database should be marked as skippable
- Use `unittest.mock.patch` and `AsyncMock` for async database operations
- See `backend/tests/test_health.py` for examples

## Service Endpoints

When running:

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs
- PostgreSQL: localhost:5432

## Package Management

- **Backend:** `uv` (fast Python dependency management with `pyproject.toml`)
- **Frontend:** `npm` (standard Node.js package manager)
- **Workspace:** Root `pyproject.toml` defines `uv.workspace` with backend member
