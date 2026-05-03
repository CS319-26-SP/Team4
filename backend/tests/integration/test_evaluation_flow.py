"""Phase 2 / Suite 8 — Reviewer Evaluation.

Author evaluates the reviewer after the review is submitted.

The migration seeds 10 standard evaluation questions (see migration 0006).
Tests fetch the live count from the API rather than hard-coding 10 so they
keep working if the seed list changes.
"""
from __future__ import annotations

import uuid

import pytest

from .conftest import Backend, unique_paper

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _paper_with_completed_review(
    backend: Backend, coordinator: dict
) -> tuple[dict, dict, str, str]:
    """Build the full path: author + reviewer in lab → paper → assignment
    → accept → submit review. Returns (author, reviewer, paper_id, assignment_id).
    """
    author = await backend.add_member_to_lab(coordinator=coordinator, slug="ev-a")
    reviewer = await backend.add_member_to_lab(coordinator=coordinator, slug="ev-r")

    paper = await backend.c.post(
        "/api/v1/auth/papers",
        json={"title": unique_paper("eval")},
        headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
    )
    paper_id = paper.json()["paper_id"]

    asgn = await backend.c.post(
        "/api/v1/auth/assignments",
        json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
        headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
    )
    assignment_id = asgn.json()["assignment_id"]

    accept = await backend.c.patch(
        f"/api/v1/auth/assignments/{assignment_id}/accept",
        headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
    )
    assert accept.status_code == 200

    review = await backend.c.post(
        f"/api/v1/auth/assignments/{assignment_id}/review",
        json={"score": 4, "recommendation": "accept", "comments": "good"},
        headers=backend.headers(reviewer["token"], lab_id=coordinator["lab_id"]),
    )
    assert review.status_code == 201
    return author, reviewer, paper_id, assignment_id


async def _question_count(backend: Backend, token: str) -> int:
    r = await backend.c.get(
        "/api/v1/auth/evaluation-questions", headers=backend.headers(token)
    )
    assert r.status_code == 200
    return len(r.json())


# ---------------------------------------------------------------------------
# GET /api/v1/auth/evaluation-questions
# ---------------------------------------------------------------------------
class TestEvaluationQuestions:
    async def test_list_questions(self, backend: Backend, author: dict):
        r = await backend.c.get(
            "/api/v1/auth/evaluation-questions",
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 200
        questions = r.json()
        assert len(questions) > 0
        # Migration seeds 10 questions in display_order 1..N
        orders = [q["display_order"] for q in questions]
        assert orders == sorted(orders)
        # Each question has the expected shape
        for q in questions:
            assert "question_id" in q
            assert "question_text" in q
            assert q["max_score"] >= 1

    async def test_list_questions_requires_auth(self, backend: Backend):
        r = await backend.c.get("/api/v1/auth/evaluation-questions")
        assert r.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/v1/auth/papers/{id}/reviewers-to-evaluate
# ---------------------------------------------------------------------------
class TestReviewersToEvaluate:
    async def test_lists_reviewers_with_completed_reviews(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _aid = await _paper_with_completed_review(
            backend, coordinator
        )

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/reviewers-to-evaluate",
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) == 1
        assert rows[0]["reviewer_id"] == reviewer["user_id"]
        assert rows[0]["already_evaluated"] is False
        assert rows[0]["masked_name"] == "Reviewer 1"

    async def test_excludes_reviewers_without_review(
        self, backend: Backend, coordinator: dict
    ):
        # Build paper + assigned (but not-yet-reviewed) reviewer
        author = await backend.add_member_to_lab(coordinator=coordinator, slug="nr-a")
        reviewer = await backend.add_member_to_lab(
            coordinator=coordinator, slug="nr-r"
        )
        paper = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("nr")},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = paper.json()["paper_id"]
        await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        # Reviewer never accepts/reviews

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/reviewers-to-evaluate",
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        assert r.json() == []

    async def test_non_author_cannot_view(
        self, backend: Backend, coordinator: dict
    ):
        _author, _r, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        outsider = await backend.add_member_to_lab(
            coordinator=coordinator, slug="ev-out"
        )

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/reviewers-to-evaluate",
            headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# POST /api/v1/auth/papers/{id}/evaluations
# ---------------------------------------------------------------------------
class TestSubmitEvaluation:
    async def test_author_submits_evaluation(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={
                "reviewer_id": reviewer["user_id"],
                "scores": [4] * n,
                "comments": "thanks",
                "do_not_work_again": False,
            },
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["reviewer_id"] == reviewer["user_id"]
        assert body["scores"] == [4] * n
        assert body["average_score"] == 4.0
        assert body["do_not_work_again"] is False

        # The reviewer is now marked as already_evaluated
        listing = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/reviewers-to-evaluate",
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert listing.json()[0]["already_evaluated"] is True

    async def test_cannot_evaluate_reviewer_without_review(
        self, backend: Backend, coordinator: dict
    ):
        author = await backend.add_member_to_lab(coordinator=coordinator, slug="nrev-a")
        reviewer = await backend.add_member_to_lab(
            coordinator=coordinator, slug="nrev-r"
        )
        paper = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("nrev")},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = paper.json()["paper_id"]
        # Assign but never review
        await backend.c.post(
            "/api/v1/auth/assignments",
            json={"paper_id": paper_id, "reviewer_id": reviewer["user_id"]},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        n = await _question_count(backend, author["token"])

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [3] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "not submitted" in r.json()["detail"].lower()

    async def test_duplicate_evaluation_returns_409(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])
        first = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [5] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert first.status_code == 201

        second = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [3] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert second.status_code == 409

    async def test_wrong_score_count_returns_400(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            # one score short
            json={"reviewer_id": reviewer["user_id"], "scores": [4] * (n - 1)},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "scores" in r.json()["detail"].lower()

    async def test_score_below_min_returns_422(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [0] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        # Pydantic field validator rejects scores < 1 with 422
        assert r.status_code == 422

    async def test_score_above_max_returns_400(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])

        # max_score defaults to 5; 99 is over the limit
        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [99] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "between" in r.json()["detail"].lower()

    async def test_non_author_cannot_evaluate(
        self, backend: Backend, coordinator: dict
    ):
        _author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        outsider = await backend.add_member_to_lab(
            coordinator=coordinator, slug="ev-x"
        )
        n = await _question_count(backend, outsider["token"])

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [4] * n},
            headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# GET /api/v1/auth/papers/{id}/evaluations
# ---------------------------------------------------------------------------
class TestListEvaluations:
    async def test_author_sees_own_evaluations(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])
        await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [4] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        evals = r.json()
        assert len(evals) == 1
        assert evals[0]["reviewer_id"] == reviewer["user_id"]

    async def test_coordinator_sees_lab_evaluations(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])
        await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={"reviewer_id": reviewer["user_id"], "scores": [5] * n},
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        assert len(r.json()) == 1

    async def test_outsider_cannot_view_evaluations(
        self, backend: Backend, coordinator: dict
    ):
        _author, _r, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        outsider = await backend.add_member_to_lab(
            coordinator=coordinator, slug="lst-x"
        )
        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# GET /reviewers/{id}/evaluation-summary
# ---------------------------------------------------------------------------
class TestReviewerSummary:
    async def test_summary_aggregates_evaluations(
        self, backend: Backend, coordinator: dict
    ):
        author, reviewer, paper_id, _ = await _paper_with_completed_review(
            backend, coordinator
        )
        n = await _question_count(backend, author["token"])
        await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/evaluations",
            json={
                "reviewer_id": reviewer["user_id"],
                "scores": [4] * n,
                "do_not_work_again": True,
            },
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            f"/api/v1/auth/reviewers/{reviewer['user_id']}/evaluation-summary",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["reviewer_id"] == reviewer["user_id"]
        assert body["evaluation_count"] == 1
        assert body["overall_average"] == 4.0
        assert body["do_not_work_again_count"] == 1

    async def test_summary_unknown_reviewer_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            f"/api/v1/auth/reviewers/{uuid.uuid4()}/evaluation-summary",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404

    async def test_non_director_cannot_view_summary(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.get(
            f"/api/v1/auth/reviewers/{uuid.uuid4()}/evaluation-summary",
            headers=backend.headers(author["token"]),
        )
        assert r.status_code in (400, 403)
