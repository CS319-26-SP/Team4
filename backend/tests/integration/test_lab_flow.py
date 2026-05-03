"""Phase 2 / Suite 2 — Labs, Invitations, Membership.

Covers the join flow (code + token), invitation lifecycle (create, list,
revoke), member listing/removal, and X-Lab-Id permission checks.
"""
from __future__ import annotations

import uuid

import pytest

from .conftest import Backend

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# /labs/my-labs and /labs/current
# ---------------------------------------------------------------------------
class TestMyLabs:
    async def test_author_with_no_labs_returns_empty(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.get(
            "/api/v1/labs/my-labs", headers=backend.headers(author["token"])
        )
        assert r.status_code == 200
        assert r.json() == {"labs": []}

    async def test_coordinator_sees_their_lab(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            "/api/v1/labs/my-labs", headers=backend.headers(coordinator["token"])
        )
        assert r.status_code == 200
        labs = r.json()["labs"]
        assert len(labs) == 1
        assert labs[0]["lab_id"] == coordinator["lab_id"]
        assert labs[0]["is_director"] is True

    async def test_get_current_requires_lab_header(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            "/api/v1/labs/current",
            headers=backend.headers(coordinator["token"]),  # no X-Lab-Id
        )
        assert r.status_code == 400
        assert "X-Lab-Id" in r.json()["detail"]

    async def test_get_current_invalid_uuid_returns_400(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            "/api/v1/labs/current",
            headers=backend.headers(coordinator["token"], lab_id="not-a-uuid"),
        )
        assert r.status_code == 400

    async def test_non_member_cannot_access_lab(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        # author is not a member of the coordinator's lab → 403
        r = await backend.c.get(
            "/api/v1/labs/current",
            headers=backend.headers(author["token"], lab_id=coordinator["lab_id"]),
        )
        assert r.status_code == 403

    async def test_coordinator_can_access_their_lab(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.get(
            "/api/v1/labs/current",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 200
        body = r.json()
        assert body["lab_id"] == coordinator["lab_id"]
        assert body["name"] == coordinator["lab_name"]
        assert body["member_count"] >= 1


# ---------------------------------------------------------------------------
# Invitation creation, listing, revocation
# ---------------------------------------------------------------------------
class TestInvitations:
    async def test_director_creates_invitation(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 5, "expires_in_days": 7},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["max_uses"] == 5
        assert body["uses_count"] == 0
        assert body["revoked"] is False
        assert body["is_usable"] is True
        assert len(body["code"]) == 8
        assert len(body["token"]) == 32
        assert body["invite_url"].endswith(body["token"])

    async def test_non_director_cannot_create_invitation(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        r = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=backend.headers(
                author["token"], lab_id=coordinator["lab_id"]
            ),
        )
        # author is not a member → fails at get_active_lab with 403
        assert r.status_code == 403

    async def test_list_invitations(self, backend: Backend, coordinator: dict):
        # Create two invitations, then list
        for _ in range(2):
            r = await backend.c.post(
                "/api/v1/labs/current/invitations",
                json={"max_uses": 1, "expires_in_days": 1},
                headers=backend.headers(
                    coordinator["token"], lab_id=coordinator["lab_id"]
                ),
            )
            assert r.status_code == 201

        r = await backend.c.get(
            "/api/v1/labs/current/invitations",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 200
        invitations = r.json()["invitations"]
        assert len(invitations) >= 2

    async def test_revoke_invitation(self, backend: Backend, coordinator: dict):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        invitation_id = create.json()["id"]

        r = await backend.c.delete(
            f"/api/v1/labs/current/invitations/{invitation_id}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 204

    async def test_revoke_unknown_invitation_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.delete(
            f"/api/v1/labs/current/invitations/{uuid.uuid4()}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Public preview + join flow
# ---------------------------------------------------------------------------
class TestJoinFlow:
    async def test_preview_returns_lab_metadata(
        self, backend: Backend, coordinator: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        token = create.json()["token"]

        r = await backend.c.get(
            "/api/v1/labs/invitations/preview", params={"token": token}
        )
        assert r.status_code == 200
        body = r.json()
        assert body["lab_name"] == coordinator["lab_name"]
        assert body["is_usable"] is True

    async def test_preview_unknown_token_returns_404(self, backend: Backend):
        r = await backend.c.get(
            "/api/v1/labs/invitations/preview",
            params={"token": "definitely-not-a-real-token"},
        )
        assert r.status_code == 404

    async def test_author_joins_by_code(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 5, "expires_in_days": 7},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        code = create.json()["code"]

        r = await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": code},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["lab_id"] == coordinator["lab_id"]
        assert body["lab_name"] == coordinator["lab_name"]

        # author can now access the lab
        r = await backend.c.get(
            "/api/v1/labs/my-labs", headers=backend.headers(author["token"])
        )
        labs = r.json()["labs"]
        assert any(lab["lab_id"] == coordinator["lab_id"] for lab in labs)

    async def test_author_joins_by_token(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 5, "expires_in_days": 7},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        token = create.json()["token"]

        r = await backend.c.post(
            "/api/v1/labs/join-by-token",
            json={"token": token},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 200, r.text
        assert r.json()["lab_id"] == coordinator["lab_id"]

    async def test_join_twice_returns_409(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 5, "expires_in_days": 7},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        code = create.json()["code"]

        r = await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": code},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 200

        r = await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": code},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 409

    async def test_join_revoked_invitation_returns_410(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 5, "expires_in_days": 7},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        invitation = create.json()
        # revoke it
        revoke = await backend.c.delete(
            f"/api/v1/labs/current/invitations/{invitation['id']}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert revoke.status_code == 204

        r = await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": invitation["code"]},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code in (404, 410)

    async def test_join_unknown_code_returns_404(
        self, backend: Backend, author: dict
    ):
        r = await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": "NOPECODE"},
            headers=backend.headers(author["token"]),
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Member listing and removal
# ---------------------------------------------------------------------------
class TestMembers:
    async def test_director_lists_members(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        # author joins coord's lab first
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": create.json()["code"]},
            headers=backend.headers(author["token"]),
        )

        r = await backend.c.get(
            "/api/v1/labs/current/members",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 200
        members = r.json()["members"]
        emails = {m["email"] for m in members}
        assert coordinator["email"] in emails
        assert author["email"] in emails

        director_row = next(m for m in members if m["email"] == coordinator["email"])
        assert director_row["is_director"] is True

    async def test_director_removes_member(
        self, backend: Backend, coordinator: dict, author: dict
    ):
        create = await backend.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        await backend.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": create.json()["code"]},
            headers=backend.headers(author["token"]),
        )

        author_id = author["user"]["user_id"]
        r = await backend.c.delete(
            f"/api/v1/labs/current/members/{author_id}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 204

        # author lost access
        r = await backend.c.get(
            "/api/v1/labs/current",
            headers=backend.headers(
                author["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 403

    async def test_director_cannot_remove_themselves(
        self, backend: Backend, coordinator: dict
    ):
        director_id = coordinator["user"]["user_id"]
        r = await backend.c.delete(
            f"/api/v1/labs/current/members/{director_id}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 400
        assert "yourself" in r.json()["detail"]

    async def test_remove_unknown_user_returns_404(
        self, backend: Backend, coordinator: dict
    ):
        r = await backend.c.delete(
            f"/api/v1/labs/current/members/{uuid.uuid4()}",
            headers=backend.headers(
                coordinator["token"], lab_id=coordinator["lab_id"]
            ),
        )
        assert r.status_code == 404
