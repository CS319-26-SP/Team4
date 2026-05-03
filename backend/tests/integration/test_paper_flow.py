"""Phase 2 / Suite 4 — Paper Submission.

Covers POST/GET/PUT/PATCH /api/v1/auth/papers and the file-upload endpoint.
Authors must be a lab member to create a paper, so most tests start with
the `add_member_to_lab` helper that joins a fresh user to a coordinator's lab.
"""
from __future__ import annotations

import io
import uuid

import pytest

from .conftest import Backend, unique_paper

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# POST /api/v1/auth/papers
# ---------------------------------------------------------------------------
class TestCreatePaper:
    async def test_lab_member_creates_paper(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="auth")
        title = unique_paper("create")

        r = await backend.c.post(
            "/api/v1/auth/papers",
            json={
                "title": title,
                "short_description": "Integration test paper",
                "subject_area": "CS",
                "keywords": ["testing", "fastapi"],
            },
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["title"] == title
        assert body["status"] == "draft"
        assert member["user_id"] in body["author_ids"]
        assert body["keywords"] == ["testing", "fastapi"]

    async def test_non_lab_member_cannot_create_paper(
        self, backend: Backend, author: dict
    ):
        # `author` fixture is a fresh user with no lab membership → 400
        r = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("nolab")},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 400
        assert "lab" in r.json()["detail"].lower()

    async def test_unauthenticated_cannot_create_paper(self, backend: Backend):
        r = await backend.c.post(
            "/api/v1/auth/papers", json={"title": unique_paper("noauth")}
        )
        assert r.status_code == 401

    async def test_create_paper_with_co_authors(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="co")
        title = unique_paper("co")

        r = await backend.c.post(
            "/api/v1/auth/papers",
            json={
                "title": title,
                "co_authors": [
                    {"name": "Alice", "email": "alice@example.com"},
                    {"name": "Bob", "email": "bob@example.com"},
                ],
            },
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 201, r.text
        # Submitter is the only entry in author_ids; co-authors live in
        # the co_authors table (not exposed via PaperOut).
        assert r.json()["author_ids"] == [member["user_id"]]


# ---------------------------------------------------------------------------
# GET /api/v1/auth/papers and /papers/{paper_id}
# ---------------------------------------------------------------------------
class TestListAndGetPaper:
    async def test_list_papers_returns_authors_papers(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="lst")
        title = unique_paper("list")
        await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": title},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )

        r = await backend.c.get(
            "/api/v1/auth/papers", headers=backend.headers(member["token"], lab_id=coordinator["lab_id"])
        )
        assert r.status_code == 200
        titles = [p["title"] for p in r.json()]
        assert title in titles

    async def test_list_papers_does_not_show_other_users_papers(
        self, backend: Backend, coordinator: dict
    ):
        owner = await backend.add_member_to_lab(coordinator=coordinator, slug="own")
        owner_title = unique_paper("private")
        await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": owner_title},
            headers=backend.headers(owner["token"], lab_id=coordinator["lab_id"]),
        )

        outsider = await backend.add_member_to_lab(coordinator=coordinator, slug="out")
        r = await backend.c.get(
            "/api/v1/auth/papers", headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"])
        )
        assert r.status_code == 200
        titles = [p["title"] for p in r.json()]
        assert owner_title not in titles  # outsider isn't an author

    async def test_get_paper_by_id(self, backend: Backend, coordinator: dict):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="byid")
        title = unique_paper("byid")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": title},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}",
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        assert r.json()["paper_id"] == paper_id
        assert r.json()["title"] == title

    async def test_get_unknown_paper_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            f"/api/v1/auth/papers/{uuid.uuid4()}",
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# PUT /api/v1/auth/papers/{id}
# ---------------------------------------------------------------------------
class TestUpdatePaper:
    async def test_author_can_update_own_paper(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="upd")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("v1")},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        new_title = unique_paper("v2")
        r = await backend.c.put(
            f"/api/v1/auth/papers/{paper_id}",
            json={"title": new_title, "subject_area": "ML"},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["title"] == new_title
        assert body["subject_area"] == "ML"

    async def test_non_author_cannot_update_paper(
        self, backend: Backend, coordinator: dict
    ):
        owner = await backend.add_member_to_lab(coordinator=coordinator, slug="o")
        outsider = await backend.add_member_to_lab(coordinator=coordinator, slug="x")

        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("locked")},
            headers=backend.headers(owner["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        r = await backend.c.put(
            f"/api/v1/auth/papers/{paper_id}",
            json={"title": unique_paper("hijack")},
            headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_update_unknown_paper_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.put(
            f"/api/v1/auth/papers/{uuid.uuid4()}",
            json={"title": unique_paper("ghost")},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# PATCH /api/v1/auth/papers/{id}/status
# ---------------------------------------------------------------------------
class TestPaperStatus:
    async def test_author_transitions_draft_to_submitted(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="st")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("st")},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]
        assert create.json()["submitted_at"] is None

        r = await backend.c.patch(
            f"/api/v1/auth/papers/{paper_id}/status",
            json={"status": "awaiting_assignment"},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "awaiting_assignment"

        # submitted_at is now stamped
        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}",
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.json()["submitted_at"] is not None
        assert r.json()["status"] == "awaiting_assignment"

    async def test_invalid_status_returns_400(
        self, backend: Backend, coordinator: dict
    ):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="bad")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("bad")},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        r = await backend.c.patch(
            f"/api/v1/auth/papers/{paper_id}/status",
            json={"status": "totally_made_up"},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 400
        assert "Invalid status" in r.json()["detail"]

    async def test_status_unknown_paper_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.patch(
            f"/api/v1/auth/papers/{uuid.uuid4()}/status",
            json={"status": "draft"},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/auth/papers/{id}/upload
# ---------------------------------------------------------------------------
class TestPaperUpload:
    async def test_author_uploads_file(self, backend: Backend, coordinator: dict):
        member = await backend.add_member_to_lab(coordinator=coordinator, slug="up")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("up")},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        # Minimal valid PDF (header is enough — the endpoint doesn't validate
        # contents, only writes the bytes to disk).
        pdf_bytes = b"%PDF-1.4\n%fake test pdf\n%%EOF\n"
        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/upload",
            files={"file": ("manuscript.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 200, r.text
        assert r.json()["filename"] == "manuscript.pdf"

        # GET should now show the file_name
        r = await backend.c.get(
            f"/api/v1/auth/papers/{paper_id}",
            headers=backend.headers(member["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.json()["file_name"] == "manuscript.pdf"

    async def test_non_author_cannot_upload(
        self, backend: Backend, coordinator: dict
    ):
        owner = await backend.add_member_to_lab(coordinator=coordinator, slug="oo")
        outsider = await backend.add_member_to_lab(coordinator=coordinator, slug="xx")
        create = await backend.c.post(
            "/api/v1/auth/papers",
            json={"title": unique_paper("locked-up")},
            headers=backend.headers(owner["token"], lab_id=coordinator["lab_id"]),
        )
        paper_id = create.json()["paper_id"]

        r = await backend.c.post(
            f"/api/v1/auth/papers/{paper_id}/upload",
            files={"file": ("steal.pdf", io.BytesIO(b"%PDF-1.4\n"), "application/pdf")},
            headers=backend.headers(outsider["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_upload_to_unknown_paper_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.post(
            f"/api/v1/auth/papers/{uuid.uuid4()}/upload",
            files={"file": ("x.pdf", io.BytesIO(b"%PDF-1.4\n"), "application/pdf")},
            headers=backend.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 404
