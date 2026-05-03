# First-Run Health Guide

This guide is for someone running the repo for the first time and wanting the
whole system in a known-good state:

- PostgreSQL healthy
- backend healthy
- frontend healthy
- Overleaf agent healthy
- AI provider reachable
- Overleaf session seeded so scraping and comment posting can actually work

This is the path that avoids the most common first-run failures.

## 1. Prerequisites

Install and confirm:

- Docker Desktop / Docker Engine
- Node.js
- Python 3.12+
- `uv`

From the repo root, verify:

```bash
docker compose version
node --version
python3 --version
uv --version
```

## 2. Create `.env`

If `.env` does not exist:

```bash
cp .env.example .env
```

At minimum, set these values in the root `.env`:

```env
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=lab_papers

AI_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemma-4-31b-it

OVERLEAF_EMAIL=your_overleaf_email
OVERLEAF_PASSWORD=your_overleaf_password
```

Notes:

- `OVERLEAF_EMAIL` and `OVERLEAF_PASSWORD` are required for the Overleaf agent.
- A valid AI key is required if you want AI review or empirical checks.
- The agent currently depends on a valid saved Overleaf session for reliable
  operation. Credentials alone are not enough because Overleaf may block
  automatic login with reCAPTCHA.

## 3. Start the stack

From the repo root:

```bash
./quick-run.sh
```

What this does:

- starts `postgres`
- waits for DB readiness
- runs backend migrations
- starts `fastapi-app`
- starts `frontend`
- starts `overleaf-agent`

## 4. Seed the Overleaf session

This is the critical first-run step for a healthy agent.

Without a seeded session, the agent may fail later with Overleaf reCAPTCHA when
it tries to log in automatically.

Run:

```bash
cd agents/overleaf-agent
bash setup-session-docker.sh
```

What to do:

1. A real Chromium window opens.
2. Solve any CAPTCHA if Overleaf shows one.
3. Complete login.
4. Close the browser when the session is saved.

This creates:

- local session file: `agents/overleaf-agent/data/overleaf_session.json`

Then seed the running Docker container volume:

```bash
cd /path/to/Team4
docker cp agents/overleaf-agent/data/overleaf_session.json \
  lpm-overleaf-agent:/app/runtime-data/overleaf_session.json
```

This repo currently runs the agent container with `AGENT_DATA_DIR=/app/runtime-data`.

## 5. Verify service health

Check container state:

```bash
docker compose ps
```

Expected:

- `lpm-postgres` healthy
- `lpm-backend` healthy
- `lpm-overleaf-agent` healthy
- `lpm-frontend` up

Check backend health from inside the backend container:

```bash
docker compose exec -T fastapi-app python3 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=10).read().decode())"
```

Expected:

```json
{"status":"ok"}
```

Check Overleaf agent health from inside the agent container:

```bash
docker compose exec -T overleaf-agent python3 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/api/v1/health', timeout=10).read().decode())"
```

Expected:

```json
{"status":"ok"}
```

## 6. Verify backend-to-agent connectivity

The backend and frontend rely on the agent service being reachable on the Docker
network.

Run:

```bash
docker compose exec -T fastapi-app python3 -c "import urllib.request; print(urllib.request.urlopen('http://overleaf-agent:8001/api/v1/health', timeout=10).read().decode())"
```

Expected:

```json
{"status":"ok"}
```

## 7. Verify database connectivity for the agent

Run:

```bash
docker compose exec -T postgres psql -U postgres -d lab_papers -c "select count(*) as job_rows from overleaf_agent_jobs;"
```

This confirms the agent job table exists and Postgres is wired correctly.

## 8. Verify AI provider connectivity

Run a minimal model call from inside the agent container:

```bash
docker compose exec -T overleaf-agent python3 - <<'PY'
import asyncio
from services.ai_provider import ai_provider

async def main():
    text = await ai_provider.generate_text("Reply with exactly: pong")
    print(text[:200])

asyncio.run(main())
PY
```

Expected:

- a short model response, ideally `pong`

If this fails, the system is not in a healthy AI-ready state.

## 9. Verify Overleaf session viability

Do not rely only on env vars. Check that the browser session is usable.

The most practical validation is to submit a simple Overleaf job and confirm the
agent reaches the review phase without login failure.

Example:

```bash
docker compose exec -T overleaf-agent python3 -c "import json, urllib.request; data=json.dumps({'overleaf_url':'https://www.overleaf.com/your_project_here','add_comments':False,'advanced_comments':False}).encode(); req=urllib.request.Request('http://127.0.0.1:8001/api/v1/submissions', data=data, headers={'Content-Type':'application/json'}); print(urllib.request.urlopen(req, timeout=30).read().decode())"
```

Then inspect the job table:

```bash
docker compose exec -T postgres psql -U postgres -d lab_papers -c "select job_id, status, progress, error from overleaf_agent_jobs order by created_at desc limit 5;"
```

Healthy behavior:

- job is created
- status moves from `queued` to `running`
- no immediate login-related failure

## 10. Healthy-state checklist

The repo is in a healthy first-run state when all of these are true:

- `docker compose ps` shows backend, agent, and postgres healthy
- backend health endpoint returns `{"status":"ok"}`
- agent health endpoint returns `{"status":"ok"}`
- backend can reach `http://overleaf-agent:8001`
- AI provider test returns a real response
- Overleaf session has been seeded manually at least once
- a test Overleaf submission can enter `running` without immediate auth failure

## 11. Common failure modes

### Agent is healthy but Overleaf jobs fail later

Likely cause:

- saved Overleaf session is missing or expired
- automatic login hit reCAPTCHA

Fix:

- re-run `bash agents/overleaf-agent/setup-session-docker.sh`
- copy the session file into the running container again

### AI review jobs stay `running` with poor progress visibility

Likely cause:

- the worker is active, but progress updates are coarse and only written at
  large phase boundaries

This is a known observability gap, not always a deadlock.

### Host `curl localhost:8000/8001` fails but containers look healthy

In this environment, host-to-container localhost checks can be unreliable.
Prefer in-container checks with `docker compose exec`.

## 12. Useful commands

Show service status:

```bash
docker compose ps
```

Show agent logs:

```bash
docker compose logs --tail 100 overleaf-agent
```

Show backend logs:

```bash
docker compose logs --tail 100 fastapi-app
```

Show current agent jobs:

```bash
docker compose exec -T postgres psql -U postgres -d lab_papers -c "select job_id, status, progress, error, created_at, started_at, completed_at from overleaf_agent_jobs order by created_at desc limit 10;"
```

Stop all services:

```bash
docker compose down
```

Stop all services and remove volumes:

```bash
docker compose down -v
```

Be careful with `down -v`: it can remove the persisted Overleaf session volume.
