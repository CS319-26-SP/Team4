#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo "Docker Compose is required but was not found." >&2
  exit 1
fi

POSTGRES_USER="${POSTGRES_USER:-postgres}"
POSTGRES_DB="${POSTGRES_DB:-lab_papers}"

echo "Starting PostgreSQL..."
"${COMPOSE[@]}" up -d postgres

echo "Waiting for PostgreSQL to become ready..."
ready=0
for _ in {1..60}; do
  if "${COMPOSE[@]}" exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 2
done

if [[ "$ready" -ne 1 ]]; then
  echo "PostgreSQL did not become ready in time." >&2
  exit 1
fi

echo "Running Alembic migrations..."
"${COMPOSE[@]}" run --rm fastapi-app uv run alembic upgrade head

echo "Building and starting backend and frontend..."
# Only rebuild the services that change during active development.
# overleaf-agent is excluded here — its image is heavy (Playwright + Chromium)
# and rarely changes. Run `docker compose build overleaf-agent` manually when needed.
"${COMPOSE[@]}" up -d --build fastapi-app frontend
"${COMPOSE[@]}" up -d overleaf-agent

echo
echo "Services are up:"
echo "  Backend:  http://localhost:8000"
echo "  Docs:     http://localhost:8000/docs"
echo "  Frontend: http://localhost:5173"
