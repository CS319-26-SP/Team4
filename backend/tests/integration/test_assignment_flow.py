"""Phase 2 / Suite 5 — Reviewer Assignment.

Covers assignment creation by the lab director, accept/decline by the
reviewer, force-reassign, duplicate prevention, and authorization rules.

Extension request/approve/reject (suite 6) is intentionally out of scope.
"""
from __future__ import annotations

import uuid

import pytest

from .conftest import Backend, unique_paper

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# Shared fixture: an author + reviewer in the coordinator's lab, plus a
# draft paper owned by the author. Returns a ready-to-assign scenario.
# ---------------------------------------------------------------------------
async def _make_paper_with_reviewer(
    backend: Backend, coordinator: dict
) -> tuple[dict, dict, str]:
    """Returns (author, reviewer, paper_id) — both users are members of
    the coordinator's lab."""
    author = await backend.add_member_to_lab(coordinator=coordinator, slug="a")
    reviewer = await backend.add_member_to_lab(coordinator=coordinator, slug="r")

    create = await backend.c.post(
        "/api/v1/auth/papers",
        json={"title": unique_paper("asgn")},
        headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
    )
    assert create.status_code == 201, create.text
    return author, reviewer, create.json()["paper_id"]


# ---------------------------------------------------------------------------
# POST /api/v1/auth/assignments — create
# ---------------------------------------------------------------------------
class TestCreateAssignment:
    async def test_director_creates_assignment(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )

        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["paper_id"] == paper_id
        assert body["reviewer_id"] == reviewer["user_id"]
        assert body["status"] == "pending"
        assert body["accepted"] is None
        assert body["assigned_by"] == coordinator["user"]["user_id"]
        assert body["deadline"] is not None  # default deadline applied

    async def test_non_director_cannot_create_assignment(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )

        # author is a lab member but NOT a director → 403
        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_cannot_assign_author_to_review_own_paper(
        self, backend: Backend, coordinator: dict
    ):
        author, _reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )

        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": author["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "author" in r.json()["detail"].lower()

    async def test_reviewer_must_be_lab_member(
        self, backend: Backend, coordinator: dict
    ):
        author, _r, paper_id = await _make_paper_with_reviewer(backend, coordinator)
        # Outsider is not a member of any lab
        outsider = await backend.register_author(slug="outsider")

        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": outsider["user"]["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "member" in r.json()["detail"].lower()

    async def test_assignment_for_unknown_paper_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        reviewer = await backend.add_member_to_lab(coordinator=coordinator, slug="r")

        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={
                "paper_id": str(uuid.uuid4()),
                "reviewer_id": reviewer["user_id"],
            },
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404

    async def test_assignment_with_unknown_reviewer_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        _author, _reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )

        r = await backend.c.post(
            "/api/v1/auth/assignments",
            json={
                "paper_id": paper_id,
                "reviewer_id": str(uuid.uuid4()),
            },
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404

    async def test_duplicate_assignment_returns_409(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        first = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert first.status_code == 201

        second = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert second.status_code == 409


# ---------------------------------------------------------------------------
# GET /api/v1/auth/assignments  and  GET /assignments/lab
# ---------------------------------------------------------------------------
class TestListAssignments:
    async def test_reviewer_lists_own_assignments(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        r = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        ids = [a["assignment_id"] for a in r.json()]
        assert assignment_id in ids

    async def test_director_lists_lab_assignments(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            "/api/v1/auth/assignments/lab",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        paper_ids = [a["paper_id"] for a in r.json()]
        assert paper_id in paper_ids

    async def test_non_director_cannot_list_lab_assignments(
        self, backend: Backend, author: dict
    ):
        # `author` fixture has no lab → 400 (X-Lab-Id missing) or 403
        r = await backend.c.get(
            "/api/v1/auth/assignments/lab",
            headers=backend.headers(author["token"]),
        )
        assert r.status_code in (400, 403)


# ---------------------------------------------------------------------------
# PATCH /assignments/{id}/accept and /decline
# ---------------------------------------------------------------------------
class TestAcceptDecline:
    async def test_reviewer_accepts_assignment(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/accept",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200

        # Status now derives to "in_progress"
        listing = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in listing.json() if x["assignment_id"] == assignment_id)
        assert a["accepted"] is True
        assert a["status"] == "in_progress"

    async def test_reviewer_declines_assignment(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/decline",
            json={"reason": "conflict_of_interest", "comments": "Co-authored prior work"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200

        # Director sees declined status
        lab = await backend.c.get(
            "/api/v1/auth/assignments/lab",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in lab.json() if x["assignment_id"] == assignment_id)
        assert a["accepted"] is False
        assert a["status"] == "declined"

    async def test_non_assigned_reviewer_cannot_accept(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        # A different lab member (not the assigned reviewer) tries to accept
        impostor = await backend.add_member_to_lab(coordinator=coordinator, slug="imp")
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/accept",
            headers=backend.headers(impostor["token"], lab_id=coordinator["lab_id"]),
        )
        # The query filters by reviewer_id so wrong reviewer → 404
        assert r.status_code == 404

    async def test_accept_unknown_assignment_returns_404(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/accept",
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# PATCH /assignments/{id}/force — director re-opens a declined assignment
# ---------------------------------------------------------------------------
class TestForceReassign:
    async def test_director_force_reassigns_declined(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        # Reviewer declines first
        decline = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/decline",
            json={"reason": "too busy"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert decline.status_code == 200

        # Director force-reassigns
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/force",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text

        # Status is back to pending
        listing = await backend.c.get(
            "/api/v1/auth/assignments",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        a = next(x for x in listing.json() if x["assignment_id"] == assignment_id)
        assert a["accepted"] is None
        assert a["status"] == "pending"

    async def test_force_on_non_declined_returns_400(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]

        # Pending — never declined
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/force",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "declined" in r.json()["detail"].lower()

    async def test_non_director_cannot_force(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id = await _make_paper_with_reviewer(
            backend, coordinator
        )
        create = await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assignment_id = create.json()["assignment_id"]
        await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/decline",
            json={"reason": "no"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        # Reviewer is not a director — must not be able to force-reassign
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{assignment_id}/force",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_force_unknown_assignment_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.patch(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/force",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404
