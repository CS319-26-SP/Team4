"""Phase 2 / Suite 9 — Overleaf AI Agent.

The agent runs as a separate FastAPI service on port 8001
(`docker compose up overleaf-agent`). These tests focus on the API
contract, not on the actual scrape/AI/comment pipeline — the pipeline
needs a real Overleaf project + valid session and is intentionally not
exercised here.

If the agent isn't reachable the whole suite is skipped (so it's safe to
run `pytest tests/integration` without the agent running).

Override the URL with `TEST_AGENT_URL`. Default: http://localhost:8001.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio

pytestmark = pytest.mark.asyncio(loop_scope="session")

AGENT_URL = os.getenv("TEST_AGENT_URL", "http://localhost:8001")

# A syntactically-valid Overleaf URL. The agent accepts any HttpUrl; the
# scraper will fail later in the background (job → "failed"), but the
# 202-ack contract still holds, which is what we test.
FAKE_OVERLEAF_URL = "https://www.overleaf.com/project/000000000000000000000000"


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def agent() -> AsyncIterator[httpx.AsyncClient]:
    """Yield an httpx client pointed at the agent, or skip the whole suite
    if the service isn't responding."""
    async with httpx.AsyncClient(base_url=AGENT_URL, timeout=10.0) as c:
        try:
            r = await c.get("/docs")  # FastAPI's swagger UI is always served
            if r.status_code >= 500:
                pytest.skip(f"Overleaf agent at {AGENT_URL} returned {r.status_code}")
        except (httpx.ConnectError, httpx.ConnectTimeout):
            pytest.skip(f"Overleaf agent not reachable at {AGENT_URL}")
        yield c


# ---------------------------------------------------------------------------
# POST /api/v1/submissions
# ---------------------------------------------------------------------------
class TestCreateSubmission:
    async def test_submit_valid_url_returns_202(self, agent: httpx.AsyncClient):
        r = await agent.post(
            "/api/v1/submissions",
            json={"overleaf_url": FAKE_OVERLEAF_URL, "add_comments": False},
        )
        assert r.status_code == 202, r.text
        body = r.json()
        assert "job_id" in body
        # Returned id is a real UUID
        uuid.UUID(body["job_id"])
        assert body["status"] == "queued"

    async def test_submit_invalid_url_returns_422(
        self, agent: httpx.AsyncClient
    ):
        r = await agent.post(
            "/api/v1/submissions",
            json={"overleaf_url": "not a url"},
        )
        assert r.status_code == 422

    async def test_submit_missing_url_returns_422(
        self, agent: httpx.AsyncClient
    ):
        r = await agent.post("/api/v1/submissions", json={})
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# GET /api/v1/jobs/{job_id} and GET /api/v1/submissions/{id}
# ---------------------------------------------------------------------------
class TestGetJob:
    async def test_get_job_after_submit(self, agent: httpx.AsyncClient):
        submit = await agent.post(
            "/api/v1/submissions",
            json={"overleaf_url": FAKE_OVERLEAF_URL, "add_comments": False},
        )
        job_id = submit.json()["job_id"]

        # Status may be queued / running / failed depending on scrape speed —
        # the scrape will fail (no real project) but that's OK; we only assert
        # the contract here.
        r = await agent.get(f"/api/v1/jobs/{job_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["job_id"] == job_id
        assert body["status"] in {"queued", "running", "completed", "failed"}
        assert "progress" in body
        assert "findings" in body

    async def test_submissions_alias_returns_same(
        self, agent: httpx.AsyncClient
    ):
        submit = await agent.post(
            "/api/v1/submissions",
            json={"overleaf_url": FAKE_OVERLEAF_URL},
        )
        job_id = submit.json()["job_id"]

        a = await agent.get(f"/api/v1/jobs/{job_id}")
        b = await agent.get(f"/api/v1/submissions/{job_id}")
        assert a.status_code == 200
        assert b.status_code == 200
        assert a.json()["job_id"] == b.json()["job_id"]

    async def test_unknown_job_returns_404(self, agent: httpx.AsyncClient):
        r = await agent.get(f"/api/v1/jobs/{uuid.uuid4()}")
        assert r.status_code == 404
        assert "not found" in r.json()["detail"].lower()

    async def test_unknown_submission_alias_returns_404(
        self, agent: httpx.AsyncClient
    ):
        r = await agent.get(f"/api/v1/submissions/{uuid.uuid4()}")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/v1/jobs/{id}/comments
# ---------------------------------------------------------------------------
class TestDeleteJobComments:
    async def test_delete_unknown_job_returns_404(
        self, agent: httpx.AsyncClient
    ):
        r = await agent.delete(f"/api/v1/jobs/{uuid.uuid4()}/comments")
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Background job lifecycle (loose) — the scrape will fail since the URL is
# fake, but we confirm the job eventually leaves "queued" within a few
# seconds. This keeps the suite green even when scrape fails.
# ---------------------------------------------------------------------------
class TestJobLifecycle:
    async def test_job_eventually_reaches_terminal_or_running(
        self, agent: httpx.AsyncClient
    ):
        submit = await agent.post(
            "/api/v1/submissions",
            json={"overleaf_url": FAKE_OVERLEAF_URL, "add_comments": False},
        )
        job_id = submit.json()["job_id"]

        last_status = None
        for _ in range(15):  # up to ~15s
            r = await agent.get(f"/api/v1/jobs/{job_id}")
            last_status = r.json()["status"]
            if last_status in {"running", "completed", "failed"}:
                break
            await asyncio.sleep(1.0)

        assert last_status in {"running", "completed", "failed"}, (
            f"job stuck in {last_status!r}"
        )
