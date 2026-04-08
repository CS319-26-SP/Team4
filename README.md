# Lab Paper Management System

Professional monorepo scaffold for a lab paper management platform with:

- FastAPI backend (`backend/`)
- JavaScript frontend (`frontend/`)
- PostgreSQL 16 (`docker-compose`)
- Fast Python dependency management with `uv`

## 🚀 Quickstart (Local Development)

The easiest way to run the project is to host the database in Docker and run the Backend and Frontend locally.

**1. Start the Database**
Make sure Docker Desktop is open, then run from the root folder:
```bash
docker compose up postgres -d
```

**2. Start the Backend**
Open a terminal and run:
```bash
cd backend
echo "POSTGRES_HOST=localhost" > .env
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```
Backend API will be running at: `http://localhost:8000/docs`

**3. Start the Frontend**
Open a second terminal and run:
```bash
cd frontend
npm install
npm run dev
```
Frontend will be running at: `http://localhost:5173`

---

## Repository Structure

```text
.
├── .ai/
│   ├── agents.md
│   └── architecture.md
├── backend/
│   ├── alembic/
│   ├── app/
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   ├── Dockerfile
│   └── package.json
├── Deliverables/
├── explainign.md
├── docker-compose.yml
├── pyproject.toml
├── .env.example
├── .gitignore
└── .gitmessage
```

## Why `uv`?

We use `uv` because it is significantly faster than traditional Python package workflows while remaining compatible with modern `pyproject.toml` projects.

- Fast dependency resolution and installation
- Clean project workflows for local dev and CI
- Consistent command surface (`uv sync`, `uv run`)

## Full Setup Guide

### Prerequisites

- Docker Desktop (macOS/Windows) or Docker Engine (Linux)
- Git
- Node.js 20+ (only for non-Docker frontend local development)
- `uv` (only for non-Docker backend local development)

---

## Option A: Run Everything with Docker (Recommended)

### 1) Start Docker daemon

#### macOS (Docker Desktop)

```bash
open -a Docker
```

#### Windows (Docker Desktop)

- Open **Docker Desktop** from Start Menu.
- Wait for **Engine running**.

#### Linux (Docker Engine)

```bash
sudo systemctl start docker
sudo systemctl enable docker
```

### 2) Confirm Docker is ready

```bash
docker info
```

If you see `Cannot connect to the Docker daemon`, Docker is not running yet.

> Note: `docker daemon` is not the startup command for Docker Desktop users.

### 3) Create local environment file

```bash
cp .env.example .env
```

### 4) Build and start all services

```bash
docker compose up --build
```

If your system only supports legacy syntax:

```bash
docker-compose up --build
```

### 5) Verify application

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- API docs: `http://localhost:8000/docs`

> **Note:** PostgreSQL is reachable by the backend inside Docker network as `postgres:5432`. It is not exposed to your host machine by default.

### 6) Stop services

```bash
docker compose down
```

or

```bash
docker-compose down
```

---

## Option B: Local Development (Without Docker)

### Prerequisites

Before starting, ensure you have:

- **PostgreSQL 16** installed locally
- **Python 3.12+** installed
- **Node.js 20+** installed
- **uv** package manager installed ([installation guide](https://docs.astral.sh/uv/getting-started/installation/))

### 1) Install and start PostgreSQL 16

#### macOS (Homebrew)

```bash
# Install PostgreSQL 16
brew install postgresql@16

# Start PostgreSQL service
brew services start postgresql@16

# Create database and user
psql postgres -c "CREATE USER postgres WITH PASSWORD 'postgres' SUPERUSER;"
psql postgres -c "CREATE DATABASE lab_papers OWNER postgres;"
```

#### Linux (Ubuntu/Debian)

```bash
# Install PostgreSQL 16
sudo apt update
sudo apt install postgresql-16 postgresql-contrib-16

# Start PostgreSQL service
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Create database and user
sudo -u postgres psql -c "CREATE USER postgres WITH PASSWORD 'postgres' SUPERUSER;"
sudo -u postgres psql -c "CREATE DATABASE lab_papers OWNER postgres;"
```

#### Windows

1. Download PostgreSQL 16 installer from [postgresql.org](https://www.postgresql.org/download/windows/)
2. Run installer and follow setup wizard
3. Set password for `postgres` user during installation
4. Open SQL Shell (psql) and run:

```sql
CREATE DATABASE lab_papers OWNER postgres;
```

### 2) Create environment file

```bash
cp .env.example .env
```

Edit `.env` and update `POSTGRES_HOST` for local development:

```bash
# Change this line:
POSTGRES_HOST=localhost
```

### 3) Install uv (if not already installed)

```bash
# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# Or via pip
pip install uv
```

### 4) Backend setup with `uv`

```bash
cd backend

# Sync dependencies (installs everything including dev tools)
uv sync --dev

# Run database migrations (create tables)
uv run alembic upgrade head

# Start backend server with hot reload
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Backend will be running at:**
- API: `http://localhost:8000`
- API docs: `http://localhost:8000/docs`

### 5) Frontend setup with npm

Open a **second terminal** (keep backend running):

```bash
cd frontend

# Install dependencies
npm install

# Start frontend dev server
npm run dev
```

**Frontend will be running at:** `http://localhost:5173`

### 6) Verify local dev services

Open your browser and check:

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs
- Health check: http://localhost:8000/api/v1/health

### 7) Running tests locally

**Backend tests:**

```bash
cd backend
uv run pytest -v
```

**Frontend formatting check:**

```bash
cd frontend
npm run format:check
```

### Troubleshooting Local Development

**PostgreSQL connection refused:**
- Verify PostgreSQL is running: `brew services list` (macOS) or `sudo systemctl status postgresql` (Linux)
- Check if PostgreSQL is listening on port 5432: `lsof -i :5432` (macOS/Linux) or `netstat -an | findstr 5432` (Windows)
- Verify credentials in `.env` match your PostgreSQL setup

**Port already in use:**
- Backend (8000): Check if another app is using port 8000 and stop it
- Frontend (5173): Check if another Vite app is running
- PostgreSQL (5432): You may have Docker postgres container running - stop it with `docker compose down`

**uv command not found:**
- Restart your terminal after installing `uv`
- Add to PATH manually: `export PATH="$HOME/.cargo/bin:$PATH"` (macOS/Linux)

**Import errors in backend:**
- Ensure you're in the `backend/` directory
- Re-run: `uv sync --dev`
- Check Python version: `python3 --version` (should be 3.12+)

---

## Development Commands

### Backend (`uv`)

```bash
cd backend
uv run ruff check .
uv run pytest -q
```

### Frontend (`npm`)

```bash
cd frontend
npm run format:check
npm run build
```

## Environment Files

- `.env.example`: committed template with non-secret defaults
- `.env`: local-only real values (ignored by Git)

Why keep `.env.example`?

- Helps every teammate bootstrap instantly
- Documents all required environment variables
- Prevents committing real secrets

## Git Commit Template (Conventional Commits)

Activate the shared commit template:

```bash
git config commit.template .gitmessage
```

Commit format:

```text
<type>(<scope>): <description>
```

Allowed types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

## Branching Strategy

Use this flow for collaboration:

1. Feature branches
   - Branch from `development` (example: `feature/paper-upload`)
2. Development branch
   - Merge feature branches into `development` via pull requests
3. Main branch
   - Promote stable releases from `development` to `main`
4. Merge policy
   - Use **Squash and Merge** for clean history

## Tooling Standards

- Python lint/format: Ruff
- JavaScript format: Prettier
- Python package manager: `uv`
- Node package manager: npm
