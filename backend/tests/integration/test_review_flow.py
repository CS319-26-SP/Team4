"""Phase 2 / Suite 7 — Review Submission.

POST/GET /api/v1/auth/assignments/{id}/review.

Rules covered:
- Reviewer must accept the assignment before submitting a review.
- Only the assigned reviewer can submit.
- One review per assignment (second submit → 409).
- Review is retrievable after submission.
"""
from __future__ import annotations

import uuid

import pytest

from .conftest import Backend, unique_paper

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _ready_for_review(
    backend: Backend, coordinator: dict, *, accept: bool = True
) -> tuple[dict, dict, str]:
    """Return (author, reviewer, assignment_id). When accept=True the
    reviewer has already accepted the assignment."""
    author = await backend.add_member_to_lab(coordinator=coordinator, slug="ra")
    reviewer = await backend.add_member_to_lab(coordinator=coordinator, slug="rr")

    paper = await backend.c.post(
        "/api/v1/auth/papers",
        json={"title": unique_paper("rev")},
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
    return author, reviewer, assignment_id


# ---------------------------------------------------------------------------
# POST /assignments/{id}/review
# ---------------------------------------------------------------------------
class TestSubmitReview:
    async def test_reviewer_submits_review(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, assignment_id = await _ready_for_review(backend, coordinator)

        r = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={
                "score": 4,
                "comments": "Solid contribution",
                "confidential_remarks": "minor concerns",
                "recommendation": "accept",
            },
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["assignment_id"] == assignment_id
        assert body["score"] == 4
        assert body["recommendation"] == "accept"
        assert body["submitted_at"] is not None

    async def test_review_requires_accepted_assignment(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, assignment_id = await _ready_for_review(
            backend, coordinator, accept=False
        )

        r = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={"score": 4, "recommendation": "revision"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "accepted" in r.json()["detail"].lower()

    async def test_non_assigned_user_cannot_submit_review(
        self, backend: Backend, coordinator: dict
    ):
        _a, _r, assignment_id = await _ready_for_review(backend, coordinator)
        impostor = await backend.add_member_to_lab(
            coordinator=coordinator, slug="rev-imp"
        )

        r = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={"score": 5, "recommendation": "reject"},
            headers=backend.headers(impostor["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404

    async def test_second_review_returns_409(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, assignment_id = await _ready_for_review(backend, coordinator)
        first = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={"score": 4, "recommendation": "accept"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert first.status_code == 201

        second = await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={"score": 4, "recommendation": "reject"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert second.status_code == 409
        assert "already" in second.json()["detail"].lower()

    async def test_submit_unknown_assignment_returns_404(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.post(
            f"/api/v1/auth/assignments/{uuid.uuid4()}/review",
            json={"score": 4, "recommendation": "accept"},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# GET /assignments/{id}/review
# ---------------------------------------------------------------------------
class TestGetReview:
    async def test_get_existing_review(self, backend: Backend, coordinator: dict):
        _a, reviewer, assignment_id = await _ready_for_review(backend, coordinator)
        await backend.c.post(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            json={"score": 5, "recommendation": "accept", "comments": "great"},
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        body = r.json()
        assert body["score"] == 5
        assert body["comments"] == "great"

    async def test_get_review_when_none_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        _a, reviewer, assignment_id = await _ready_for_review(backend, coordinator)
        r = await backend.c.get(
            f"/api/v1/auth/assignments/{assignment_id}/review",
            headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404
