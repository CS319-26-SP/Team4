# Integration Tests

These tests hit a **running backend** (default `http://localhost:8000`) and a
**live Postgres** to verify end-to-end workflows. Unlike `tests/test_auth.py`,
nothing is mocked — every test creates real users/labs/venues via the HTTP
API and cleans them up via direct SQL after the session.

## Prerequisites

1. Backend running: `docker compose up postgres backend` or `./quick-run.sh`
2. Migrations applied: `uv run alembic upgrade head`
3. **No `RESEND_API_KEY`** in env (or it'll try to send real emails). The
   service silently skips email sends in dev mode when the key is empty.

## Running

```bash
# from backend/
uv run pytest tests/integration -q

# single file
uv run pytest tests/integration/test_auth_flow.py -q

# single test
uv run pytest tests/integration/test_lab_flow.py::TestJoinFlow::test_author_joins_by_code -v
```

## Configuration

All knobs are environment variables (defaults in parens):

| Var | Default | Purpose |
|---|---|---|
| `TEST_BACKEND_URL` | `http://localhost:8000` | Where the FastAPI app is running |
| `POSTGRES_HOST` | `localhost` | DB host (use `localhost` when the API is on host, `postgres` from inside compose) |
| `POSTGRES_PORT` | `5432` | |
| `POSTGRES_USER` | `postgres` | |
| `POSTGRES_PASSWORD` | `postgres` | |
| `POSTGRES_DB` | `lab_papers` | |

## How cleanup works

Each test session generates a random `RUN_ID` (8 hex chars). All emails,
lab names, and venue names are namespaced with that prefix
(`itest_<RUN_ID>_...`, `ITestLab_<RUN_ID>_...`, etc.). At session start
**and** end, a `DELETE` runs against rows matching those prefixes so:

- Production / dev data is never touched.
- Stale rows from a crashed previous run are wiped on the next start.

If a test crashes mid-flight and you want to clean up immediately:

```sql
DELETE FROM venue_requests WHERE name LIKE 'ITestVenue_%';
DELETE FROM venues          WHERE name LIKE 'ITestVenue_%';
DELETE FROM papers          WHERE title LIKE 'ITestPaper_%';
DELETE FROM labs            WHERE name LIKE 'ITestLab_%';
DELETE FROM users           WHERE email LIKE 'itest_%';
```

## Coverage by suite

| File | Workflow |
|---|---|
| `test_auth_flow.py` | Register, login, email verification gate, /auth/me, coordinator registration |
| `test_lab_flow.py` | My-labs, X-Lab-Id permissions, invitations (create/list/revoke), join-by-code/token, member listing & removal |
| `test_venue_flow.py` | Direct venue creation, venue request submit/list/approve/reject |
| `test_paper_flow.py` | Paper create / list / get / update / status transition / file upload — including authorization (only authors edit/upload, only lab members create) |
| `test_assignment_flow.py` | Director creates assignment, accept/decline by reviewer, force-reassign declined, duplicate prevention, conflict-of-interest block, non-member reviewer block |
| `test_extension_flow.py` | Reviewer requests extension; director accepts (deadline updated) or rejects (kept); authorization rules |
| `test_review_flow.py` | Reviewer submits review (must accept first), one review per assignment, GET review, non-assigned blocked |
| `test_evaluation_flow.py` | Evaluation questions list, reviewers-to-evaluate (only those with completed reviews), submit (with score validation), duplicate 409, list evaluations (author vs coordinator), reviewer summary aggregate |
| `test_overleaf_agent.py` | Overleaf agent contract on `:8001` (auto-skips when service is down): POST /submissions, GET /jobs/{id}, alias /submissions/{id}, DELETE /jobs/{id}/comments, job lifecycle leaves "queued" |

## Adding new tests

Use the `Backend` helper from `conftest.py`:

```python
async def test_something(backend, author, coordinator):
    # author and coordinator fixtures handle: register → verify email → login
    r = await backend.c.get(
        "/api/v1/labs/current",
        headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
    )
    assert r.status_code == 200
```

Always derive new emails / lab names / venue names from `unique_email()`,
`unique_lab()`, `unique_venue()` so cleanup catches them.
