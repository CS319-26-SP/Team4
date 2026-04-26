# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

R2R (formerly BILSEN) — a monorepo for managing lab paper submissions, reviewer assignments, and review workflows. FastAPI backend + vanilla JS frontend + PostgreSQL 16, orchestrated via Docker Compose.

## Development Commands

### Quickest Start

```bash
./quick-run.sh          # starts postgres, runs migrations, starts both services
# or
docker compose up --build
```

### Local Development (hybrid — recommended for active dev)

```bash
# 1. Database only in Docker
docker compose up postgres -d

# 2. Backend (from backend/)
uv sync --dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# 3. Frontend (from frontend/)
npm install
npm run dev             # Vite dev server on :5173
```

### Backend (`backend/`)

```bash
uv run pytest -q                                             # run all tests
uv run pytest tests/test_health.py                           # run single test file
uv run ruff check .                                          # lint
uv run alembic revision --autogenerate -m "description"      # new migration
uv run alembic upgrade head                                  # apply migrations
uv run alembic downgrade -1                                  # rollback one
```

### Frontend (`frontend/`)

```bash
npm run dev             # dev server
npm run build           # production build
npm run format          # prettier --write
npm run format:check    # used in CI
```

### Overleaf Agent (`agents/overleaf-agent/`)

The agent is isolated — it uses `requirements.txt`, not uv. Run it standalone or via Docker.

```bash
# Start the agent service
docker compose up overleaf-agent --build

# Step 1 (one-time): Seed the Overleaf session
# Opens a real Chrome window via XQuartz — log in and solve the CAPTCHA once.
# Requires XQuartz: brew install --cask xquartz
cd agents/overleaf-agent && bash setup-session.sh

# Step 2: Run the smoke test (uses saved session, no CAPTCHA)
docker compose run --rm overleaf-agent python run_review.py

# Test the API directly
curl -X POST http://localhost:8001/api/v1/submissions \
  -H "Content-Type: application/json" \
  -d '{"overleaf_url": "https://www.overleaf.com/project/...", "add_comments": false}'
curl http://localhost:8001/api/v1/jobs/{job_id}
```

Agent env vars (add to root `.env`): `GEMINI_API_KEY`, `GEMINI_MODEL`, `OVERLEAF_EMAIL`, `OVERLEAF_PASSWORD`, `OVERLEAF_URL`, `AI_PROVIDER`.

Session file persisted at `agents/overleaf-agent/data/overleaf_session.json` (bind-mounted into Docker at `/app/data`). Delete it to force re-login.

### Service URLs (when running locally)

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- Swagger docs: http://localhost:8000/docs
- Overleaf Agent: http://localhost:8001
- Agent Swagger docs: http://localhost:8001/docs

## Architecture

### Backend Structure (`backend/app/`)

```
core/
  config.py          # Pydantic Settings — all env vars loaded here
  db.py              # async engine + get_db_session() FastAPI dependency
  security.py        # hash_password(), verify_password(), JWT create/decode
  dependencies.py    # get_current_user(), get_active_lab(), get_current_director_lab()
models/              # SQLAlchemy ORM models (all inherit DeclarativeBase from base.py)
api/v1/
  auth/              # register, login, verify-email, me — plus nested papers/, assignments/, users/
  dashboard/         # aggregated stats
  labs/              # lab CRUD, invitations, join flows
  venues/            # venue CRUD
  games/             # quiz/wordle scores + leaderboard
utils/email.py       # Resend API wrapper + HTML email template
```

All DB operations are `async/await` with SQLAlchemy 2.0 async sessions. All schemas use Pydantic v2.

### Role Model (derived, not stored as enum)

- `user.is_system_admin = True` → system admin
- A `LabDirector` row (user_id, lab_id) → director of that lab
- `LabMember` row → member/author/reviewer of that lab
- One director per lab (unique constraint on `lab_id` in `LabDirector`)

### Authentication Flow

- JWT Bearer (HS256, python-jose). Login returns `{ access_token, token_type: "bearer", user: {...} }`.
- All protected routes use `get_current_user()` dependency (decodes JWT → DB lookup → checks `is_active`).
- Email verification is required before first login; verification emails sent via Resend API.

### Lab Context Pattern

- Frontend stores `active_lab_id` in `localStorage` and sends `X-Lab-Id: <uuid>` on every request.
- `get_active_lab()` dependency validates the user is a member of that lab.
- `get_current_director_lab()` additionally checks the `LabDirector` table.

### Key Data Model Notes

- `Paper.author_ids` is a PostgreSQL `UUID[]` array column (not a join table).
- `Assignment` links a paper to a reviewer; `Review` is 1:1 with `Assignment`.
- `GameScore` enforces one play per game type per user per day.
- `LabInvitation` uses an 8-char code + 64-char token; supports `max_uses`, `expires_at`, `revoked`.

### Frontend Architecture (`frontend/src/`)

Single `index.html` SPA — multiple hidden page sections toggled by CSS `hidden` class. No JS framework.

```
services/api.js        # centralized fetch wrapper — attaches Authorization + X-Lab-Id headers
services/auth.js       # auth flows, localStorage token management
services/lab-api.js    # lab-related API calls
pages/                 # one module per view; functions like showDashboard() toggle visibility
```

Token stored in `localStorage` under key `"access_token"`. Routing is manual DOM visibility toggling.

### Overleaf Agent Structure (`agents/overleaf-agent/`)

Isolated FastAPI service on port 8001. Not part of the uv workspace. Uses `requirements.txt`.

```
main.py                  # FastAPI app factory
core/config.py           # Pydantic Settings — AI provider + Overleaf credentials
api/routes.py            # POST /submissions, GET /jobs/{id}, DELETE /jobs/{id}/comments
services/
  scraper.py             # Playwright Chromium — scrapes Overleaf file tree → tex content
  ai_reviewer.py         # Sends tex to Gemini/Ollama, parses structured findings
  editor.py              # Posts findings as comments back into Overleaf editor
  job_manager.py         # In-memory job lifecycle (lost on restart)
  dedup.py               # In-memory dedup cache (prevents duplicate comments per project)
```

- All file I/O (session file, debug screenshots) goes to `AGENT_DATA_DIR` (`/app/data` in Docker), backed by a named volume.
- Job flow: `POST /submissions` → 202 with `job_id` → background task runs → poll `GET /jobs/{id}` until `completed`/`failed`.

## API Route Map

| Prefix | Functionality |
|---|---|
| `/api/v1/auth` | Register, login, verify-email, me |
| `/api/v1/auth/papers` | Paper CRUD, file upload, status lifecycle |
| `/api/v1/auth/users` | Profile get/update, lab-members list |
| `/api/v1/auth/assignments` | Reviewer assignment + review submission |
| `/api/v1/dashboard` | Aggregated user/lab/admin stats |
| `/api/v1/labs` | Lab overview, members, invitations |
| `/api/v1/venues` | Venue list and create |
| `/api/v1/games` | Quiz/Wordle scores, leaderboard, today-status |

## Environment Configuration

Copy `.env.example` to `.env`. Key variables:

```
POSTGRES_HOST=postgres      # use "localhost" for local dev outside Docker
SECRET_KEY=                 # JWT signing secret — change in production
RESEND_API_KEY=             # optional: email verification (skipped if not set)
FRONTEND_BASE_URL=http://localhost:5173   # used for verification email links
```

## Code Quality

- **Python:** Ruff, line-length 100, rules E/F/I/UP/B, target Python 3.12
- **JavaScript:** Prettier, semi: true, double quotes, printWidth: 100, trailingComma: es5
- **Tests:** pytest + pytest-asyncio; mock DB with `AsyncMock`/`MagicMock`; `TestClient` from FastAPI; new endpoints require tests

## Git Workflow

- Conventional Commits: `<type>(<scope>): <description>` — types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`
- Branch from `development`; merge via PR with **Squash and Merge**
- Activate commit template: `git config commit.template .gitmessage`
