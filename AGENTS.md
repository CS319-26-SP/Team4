# AGENTS.md

## Quick Start

```bash
./quick-run.sh                    # starts postgres, runs migrations, starts both services
docker compose up --build        # alternative: full Docker
```

## Local Dev Commands

### Backend
```bash
cd backend
uv sync --dev                    # install deps (--dev required for pytest)
uv run alembic upgrade head      # apply migrations first time
uv run uvicorn app.main:app --reload --port 8000
uv run ruff check .              # lint
uv run pytest -q                # tests
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Overleaf Agent (isolated)
```bash
cd agents/overleaf-agent
source .venv/bin/activate        # ACTIVATE BEFORE any commands
pip install -r requirements.txt
playwright install chromium      # required after install
uvicorn main:app --reload --port 8001
```

## Critical Context

- **Order matters**: Start postgres (Docker) BEFORE alembic. Set `POSTGRES_HOST=localhost` for local, `postgres` for Docker.
- **Lab context**: Frontend stores `active_lab_id` in localStorage. Every protected request must include `X-Lab-Id` header.
- **Role model**: Not stored as enum. `user.is_system_admin` → system admin, `LabDirector` table → director, `LabMember` row → member.
- **In-memory services**: Overleaf agent job/dedup state lost on restart. Overleaf session file at `data/overleaf_session.json`.

## Running Individual Tests

```bash
cd backend
uv run pytest tests/test_health.py           # single file
uv run pytest tests/ -k "test_name_pattern"  # pattern match
```

## Code Quality

- Ruff: line-length 100, rules E/F/I/UP/B, target Python 3.12
- Prettier: semi: true, double quotes, printWidth: 100