"""Phase 2 / Suite 6 — Extension Requests.

Reviewer requests a deadline extension; director accepts (deadline updated)
or rejects (original deadline kept). Authorization rules also covered.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from .conftest import Backend, unique_paper

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _assignment_in_progress(
    backend: Backend, coordinator: dict, *, accept: bool = False
) -> tuple[dict, dict, str, str]:
    """Set up: author + reviewer in coord's lab, paper, assignment.
    By default does NOT accept (extension must be requested before accepting).
    Returns (author, reviewer, paper_id, assignment_id)."""
    author = await backend.add_member_to_lab(coordinator=coordinator, slug="ea")
    reviewer = await backend.add_member_to_lab(coordinator=coordinator, slug="er")

    paper = await backend.c.post(
        "/api/v1/auth/papers",
        json={"title": unique_paper("ext")},
        headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
    )
    paper_id = paper.json()["paper_id"]

    create = await backend.c.post(
        "/api/v1/auth/assignments",
        json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
        headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
    )
    assignment_id = create.json()["assignment_id"]

    if accept:
        ok = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/accept",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert ok.status_code == 200

    return author, reviewer, paper_id, assignment_id


# ---------------------------------------------------------------------------
# POST /assignments/{id}/extension
# ---------------------------------------------------------------------------
class TestRequestExtension:
    async def test_reviewer_requests_extension(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )

        r = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "need more time", "days": 7},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text
        assert r.json()["days"] == 7

        # Director listing now shows status=extension_requested
        lab = await backend.c.get(
            "/api/v1/auth/assignments/lab",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in lab.json() if x["assignment_id"] == assignment_id)
        assert a["extension_requested"] is True
        assert a["extension_days"] == 7
        assert a["extension_reason"] == "need more time"
        assert a["status"] == "extension_requested"

    async def test_non_assigned_reviewer_cannot_request(
        self, backend: Backend, coordinator: dict
    ):
        _a, _r, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )
        impostor = await backend.add_member_to_lab(
            coordinator=coordinator, slug="ext-imp"
        )

        r = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "lol", "days": 3},
            headers=backend.headers(impostor["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404

    async def test_request_unknown_assignment_returns_404(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.post(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/extension",
            json={"reason": "x", "days": 1},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# PATCH /assignments/{id}/extension/accept
# ---------------------------------------------------------------------------
class TestAcceptExtension:
    async def test_director_accepts_extension(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )
        await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "more time", "days": 5},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        new_deadline = (datetime.now(timezone.utc) + timedelta(days=21)).date()
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/extension/accept",
            json={"new_deadline": new_deadline.isoformat(), "note": "ok"},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text
        assert new_deadline.isoformat() in r.json()["new_deadline"]

        # Listing reflects updated deadline + back to in_progress
        listing = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in listing.json() if x["assignment_id"] == assignment_id)
        assert a["extension_approved"] is True
        assert a["extension_requested"] is False
        assert a["status"] == "in_progress"
        assert a["deadline"].startswith(new_deadline.isoformat())

    async def test_non_director_cannot_accept_extension(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )
        await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "more time", "days": 5},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        new_deadline = date.today() + timedelta(days=14)
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/extension/accept",
            json={"new_deadline": new_deadline.isoformat()},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_accept_extension_unknown_assignment_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        new_deadline = date.today() + timedelta(days=14)
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/extension/accept",
            json={"new_deadline": new_deadline.isoformat()},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# PATCH /assignments/{id}/extension/reject
# ---------------------------------------------------------------------------
class TestRejectExtension:
    async def test_director_rejects_extension(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )
        # Capture original deadline from listing before requesting
        listing = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        original_deadline = next(
            x["deadline"] for x in listing.json() if x["assignment_id"] == assignment_id
        )

        await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "want time", "days": 5},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/extension/reject",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200

        listing = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in listing.json() if x["assignment_id"] == assignment_id)
        assert a["extension_approved"] is False
        assert a["extension_requested"] is False
        # Original deadline preserved
        assert a["deadline"] == original_deadline
        # Back to in_progress (accepted=true, no pending extension)
        assert a["status"] == "in_progress"

    async def test_non_director_cannot_reject_extension(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, _p, assignment_id = await _assignment_in_progress(
            backend, coordinator
        )
        await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/extension",
            json={"reason": "x", "days": 1},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/extension/reject",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_reject_extension_unknown_assignment_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/extension/reject",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404
