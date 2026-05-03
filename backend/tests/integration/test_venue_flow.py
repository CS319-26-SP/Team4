"""Phase 2 / Suite 3 — Venues & Venue Requests.

Two flows are tested:
  1. Coordinator creates venues directly (POST /venues).
  2. Author submits a venue request → coordinator approves or rejects it.
"""
from __future__ import annotations

import uuid

import pytest

from .conftest import Backend, unique_venue

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _author_in_lab(backend: Backend, coordinator: dict) -> dict:
    """Register a fresh author and add them to the coordinator's lab."""
    author = await backend.register_author(slug="venue-member")
    create = await backend.c.post(
        "/api/v1/labs/current/invitations",
        json={"max_uses": 1, "expires_in_days": 1},
        headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
    )
    code = create.json()["code"]
    join = await backend.c.post(
        "/api/v1/labs/join-by-code",
        json={"code": code},
        headers=backend.headers(author["token"]),
    )
    assert join.status_code == 200
    return author


# ---------------------------------------------------------------------------
# Direct venue creation (coordinator)
# ---------------------------------------------------------------------------
class TestVenueCreate:
    async def test_coordinator_creates_venue(
        self, backend: Backend, coordinator: dict
    ):
        name = unique_venue()
        r = await backend.c.post(
            "/api/v1/venues",
            json={"name": name, "type": "conference"},
            headers=backend.headers(coordinator["token"]),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["name"] == name
        assert body["type"] == "conference"
        assert "venue_id" in body

    async def test_list_venues_includes_created(
        self, backend: Backend, coordinator: dict
    ):
        name = unique_venue()
        await backend.c.post(
            "/api/v1/venues",
            json={"name": name},
            headers=backend.headers(coordinator["token"]),
        )

        r = await backend.c.get(
            "/api/v1/venues", headers=backend.headers(coordinator["token"])
        )
        assert r.status_code == 200
        names = [v["name"] for v in r.json()]
        assert name in names

    async def test_list_venues_requires_auth(self, backend: Backend):
        r = await backend.c.get("/api/v1/venues")
        assert r.status_code == 401


# ---------------------------------------------------------------------------
# Venue request flow
# ---------------------------------------------------------------------------
class TestVenueRequests:
    async def test_author_submits_request(
        self, backend: Backend, coordinator: dict
    ):
        author = await _author_in_lab(backend, coordinator)
        name = unique_venue()

        r = await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": name, "type": "journal"},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["name"] == name
        assert body["status"] == "pending"
        assert body["lab_id"] == coordinator["lab_id"]
        assert body["requested_by"] == author["user"]["user_id"]

    async def test_non_member_cannot_submit_request(
        self, backend: Backend, author: dict
    ):
        # author is not a lab member at all → 400
        r = await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": unique_venue()},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 400
        assert "lab member" in r.json()["detail"].lower()

    async def test_coordinator_lists_pending_requests(
        self, backend: Backend, coordinator: dict
    ):
        author = await _author_in_lab(backend, coordinator)
        name = unique_venue()
        await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": name},
            headers=backend.headers(author["token"]),
        )

        r = await backend.c.get(
            "/api/v1/venues/requests/lab",
            headers=backend.headers(coordinator["token"]),
        )
        assert r.status_code == 200
        names = [req["name"] for req in r.json()]
        assert name in names

    async def test_non_coordinator_cannot_list_requests(
        self, backend: Backend, author: dict
    ):
        # author is not director of any lab → 403
        r = await backend.c.get(
            "/api/v1/venues/requests/lab",
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 403

    async def test_coordinator_approves_request(
        self, backend: Backend, coordinator: dict
    ):
        author = await _author_in_lab(backend, coordinator)
        name = unique_venue()
        submit = await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": name, "type": "workshop"},
            headers=backend.headers(author["token"]),
        )
        request_id = submit.json()["request_id"]

        r = await backend.c.patch(
            f"/api/v1/venues/requests/{request_id}/approve",
            headers=backend.headers(coordinator["token"]),
        )
        assert r.status_code == 200, r.text
        assert r.json()["name"] == name

        # Approved venue is now in the venues list
        venues = await backend.c.get(
            "/api/v1/venues", headers=backend.headers(coordinator["token"])
        )
        assert any(v["name"] == name for v in venues.json())

    async def test_coordinator_rejects_request(
        self, backend: Backend, coordinator: dict
    ):
        author = await _author_in_lab(backend, coordinator)
        name = unique_venue()
        submit = await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": name},
            headers=backend.headers(author["token"]),
        )
        request_id = submit.json()["request_id"]

        r = await backend.c.patch(
            f"/api/v1/venues/requests/{request_id}/reject",
            headers=backend.headers(coordinator["token"]),
        )
        assert r.status_code == 200
        assert "rejected" in r.json()["detail"].lower()

        # Rejected venue must NOT be in the venues list
        venues = await backend.c.get(
            "/api/v1/venues", headers=backend.headers(coordinator["token"])
        )
        assert all(v["name"] != name for v in venues.json())

    async def test_approve_unknown_request_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.patch(
            f"/api/v1/venues/requests/{uuid.uuid4()}/approve",
            headers=backend.headers(coordinator["token"]),
        )
        assert r.status_code == 404

    async def test_non_director_cannot_approve(
        self, backend: Backend, coordinator: dict
    ):
        # An unrelated coordinator (different lab) cannot approve another
        # lab's request.
        author = await _author_in_lab(backend, coordinator)
        submit = await backend.c.post(
            "/api/v1/venues/requests",
            json={"name": unique_venue()},
            headers=backend.headers(author["token"]),
        )
        request_id = submit.json()["request_id"]

        outsider = await backend.register_coordinator(slug="outsider")
        r = await backend.c.patch(
            f"/api/v1/venues/requests/{request_id}/approve",
            headers=backend.headers(outsider["token"]),
        )
        assert r.status_code == 403
