# AI Assistance Rules

These rules are mandatory for all AI-generated code and guidance in this repository.

## Backend Engineering Rules

1. Backend implementations must use `async/await` end-to-end.
2. Database access must use SQLAlchemy 2.0 with the async engine and async sessions.
3. Pydantic v2 must be used for every data validation and schema model.
4. New backend endpoints must include tests under `backend/tests/`.

## Git Commit Rules

All commits must follow Conventional Commits format:

`<type>(<scope>): <description>`

Allowed `type` values:

- `feat`
- `fix`
- `docs`
- `style`
- `refactor`
- `test`
- `chore`

Commit message requirements:

- Use imperative mood.
- Correct example: `feat(auth): add login`
- Incorrect example: `feat(auth): added login`

## DevOps Rules

1. Keep services container-first and reproducible via `docker-compose`.
2. Do not commit secrets; use `.env` files and environment variables.
3. Keep linting and formatting standards enforced with Ruff (Python) and Prettier (JavaScript).

---

## Overleaf Agent (`agents/overleaf-agent/`)

### Purpose

An autonomous AI review agent that accepts Overleaf project URLs, scrapes the LaTeX source via a headless Chromium browser (Playwright), sends the content to an AI model (Gemini or Ollama), and optionally posts structured review comments directly back into the Overleaf editor.

### Isolation

The agent is **not** a uv workspace member. It is a standalone Python service with its own `requirements.txt`. Do not add it to the root `pyproject.toml` workspace. Manage its dependencies separately inside `agents/overleaf-agent/`.

### Communication Protocol

The agent exposes its own FastAPI service on **port 8001** (the main backend owns 8000). All interaction is over HTTP REST:

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/submissions` | Submit an Overleaf URL for review. Returns `202 Accepted` with `{ job_id, status: "queued" }` immediately. |
| `GET` | `/api/v1/jobs/{job_id}` | Poll job status and retrieve findings. Status transitions: `queued → running → completed / failed`. |
| `GET` | `/api/v1/submissions/{id}` | Alias for the jobs endpoint. |
| `DELETE` | `/api/v1/jobs/{job_id}/comments` | Remove all AI-posted comments from the Overleaf project. |

**Request body for POST /submissions:**
```json
{
  "overleaf_url": "https://www.overleaf.com/project/...",
  "add_comments": false,
  "advanced_comments": false
}
```

**Polling response:**
```json
{
  "job_id": "...",
  "status": "completed",
  "progress": { "total_files": 3, "files_processed": 3, "total_findings": 12, "comments_posted": 0, "comments_failed": 0 },
  "findings": [ { "file": "main.tex", "line": 42, "severity": "major", "message": "..." } ],
  "error": null
}
```

### Key Implementation Facts

- **In-memory state only**: `JobManager` uses a plain Python dict. All job data is lost on container restart.
- **Playwright per-request**: A fresh Chromium browser is launched for each scrape. No pooling.
- **Session persistence**: After a successful Overleaf login, the browser storage state is saved to `AGENT_DATA_DIR/overleaf_session.json` (a named Docker volume). Subsequent requests reuse this session to avoid repeated logins.
- **CAPTCHA handling**: If a CAPTCHA is detected during login, the agent raises an error and saves a debug screenshot to `AGENT_DATA_DIR/debug_login_failed.png`.
- **Deduplication**: The `services/dedup.py` cache prevents posting the same finding twice to the same project within a session.

### Environment Variables

All injected via docker-compose from the root `.env`:

| Variable | Required | Description |
|----------|----------|-------------|
| `AI_PROVIDER` | No (default: `gemini`) | `gemini` or `ollama` |
| `GEMINI_API_KEY` | If using Gemini | Google Gemini API key |
| `GEMINI_MODEL` | No | Model name (default: `gemini-2.5-pro`) |
| `OVERLEAF_EMAIL` | For private projects | Overleaf login email |
| `OVERLEAF_PASSWORD` | For private projects | Overleaf login password |
| `AGENT_DATA_DIR` | No (default: `/app/data`) | Path for session + debug files |

### Engineering Rules for the Agent

1. Keep the agent isolated — no shared code with `backend/`.
2. All service functions must be `async`.
3. The `AGENT_DATA_DIR` environment variable must be used for all file I/O; never hardcode paths relative to CWD.
4. If you add dependencies, add them to `agents/overleaf-agent/requirements.txt` only.
