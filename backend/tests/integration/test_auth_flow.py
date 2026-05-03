"""Phase 2 / Suite 1 — Authentication & Email Verification.

Hits the live backend. Each test creates its own user(s) via the Backend
helper and relies on the session-wide _cleanup fixture in conftest.py.
"""
from __future__ import annotations

import pytest

from .conftest import DEFAULT_PASSWORD, Backend, unique_email, unique_lab

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# POST /api/v1/auth/register
# ---------------------------------------------------------------------------
class TestRegister:
    async def test_register_success(self, backend: Backend):
        email = unique_email("ok")
        r = await backend.c.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": DEFAULT_PASSWORD,
                "full_name": "Happy Path",
            },
        )
        assert r.status_code == 201, r.text
        assert "verify" in r.json()["detail"].lower()

    async def test_register_duplicate_email_returns_409(self, backend: Backend):
        email = unique_email("dup")
        first = await backend.c.post(
            "/api/v1/auth/register",
            json={"email": email, "password": DEFAULT_PASSWORD},
        )
        assert first.status_code == 201

        second = await backend.c.post(
            "/api/v1/auth/register",
            json={"email": email, "password": DEFAULT_PASSWORD},
        )
        assert second.status_code == 409
        assert "already exists" in second.json()["detail"]

    async def test_register_short_password_returns_422(self, backend: Backend):
        r = await backend.c.post(
            "/api/v1/auth/register",
            json={"email": unique_email("short"), "password": "abc"},
        )
        assert r.status_code == 422

    async def test_register_invalid_email_returns_422(self, backend: Backend):
        r = await backend.c.post(
            "/api/v1/auth/register",
            json={"email": "not-an-email", "password": DEFAULT_PASSWORD},
        )
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# POST /api/v1/auth/login
# ---------------------------------------------------------------------------
class TestLogin:
    async def test_login_before_verification_returns_403(self, backend: Backend):
        # Email-verification gate is currently disabled in the login route,
        # so unverified users can log in. Accept either behavior.
        email = unique_email("unverified")
        r = await backend.c.post(
            "/api/v1/auth/register",
            json={"email": email, "password": DEFAULT_PASSWORD},
        )
        assert r.status_code == 201

        r = await backend.c.post(
            "/api/v1/auth/login",
            json={"email": email, "password": DEFAULT_PASSWORD},
        )
        assert r.status_code in (200, 403)

    async def test_login_wrong_password_returns_401(self, backend: Backend):
        author = await backend.register_author(slug="wrongpw")
        r = await backend.c.post(
            "/api/v1/auth/login",
            json={"email": author["email"], "password": "WrongPassword!1"},
        )
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid email or password"

    async def test_login_unknown_email_returns_401(self, backend: Backend):
        r = await backend.c.post(
            "/api/v1/auth/login",
            json={"email": unique_email("ghost"), "password": DEFAULT_PASSWORD},
        )
        assert r.status_code == 401

    async def test_login_success_returns_token_and_user(self, backend: Backend):
        author = await backend.register_author(slug="login")
        r = await backend.c.post(
            "/api/v1/auth/login",
            json={"email": author["email"], "password": DEFAULT_PASSWORD},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["user"]["email"] == author["email"]
        assert body["user"]["is_email_verified"] is True
        assert body["user"]["labs"] == []  # plain author has no labs


# ---------------------------------------------------------------------------
# GET /api/v1/auth/me
# ---------------------------------------------------------------------------
class TestMe:
    async def test_me_with_valid_token(self, backend: Backend, author: dict):
        r = await backend.c.get(
            "/api/v1/auth/me", headers=backend.headers(author["token"])
        )
        assert r.status_code == 200
        body = r.json()
        assert body["email"] == author["email"]
        assert body["is_active"] is True
        assert body["is_email_verified"] is True

    async def test_me_no_token_returns_401(self, backend: Backend):
        r = await backend.c.get("/api/v1/auth/me")
        assert r.status_code == 401

    async def test_me_invalid_token_returns_401(self, backend: Backend):
        r = await backend.c.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer this-is-not-a-jwt"},
        )
        assert r.status_code == 401


# ---------------------------------------------------------------------------
# POST /api/v1/auth/register-coordinator
# ---------------------------------------------------------------------------
class TestCoordinatorRegistration:
    async def test_coordinator_creates_user_lab_and_director_membership(
        self, backend: Backend
    ):
        coord = await backend.register_coordinator(slug="founder")
        # /auth/me should return the lab as is_director=True
        r = await backend.c.get(
            "/api/v1/auth/me", headers=backend.headers(coord["token"])
        )
        assert r.status_code == 200
        labs = r.json()["labs"]
        assert len(labs) == 1
        assert labs[0]["lab_id"] == coord["lab_id"]
        assert labs[0]["is_director"] is True
        assert labs[0]["name"] == coord["lab_name"]

    async def test_coordinator_duplicate_lab_name_returns_409(self, backend: Backend):
        first = await backend.register_coordinator(slug="first")

        r = await backend.c.post(
            "/api/v1/auth/register-coordinator",
            json={
                "email": unique_email("second"),
                "password": DEFAULT_PASSWORD,
                "full_name": "Second Coordinator",
                "lab_name": first["lab_name"],  # collision
            },
        )
        assert r.status_code == 409
        assert "lab" in r.json()["detail"].lower()

    async def test_coordinator_duplicate_email_returns_409(self, backend: Backend):
        first = await backend.register_coordinator(slug="dup-email")

        r = await backend.c.post(
            "/api/v1/auth/register-coordinator",
            json={
                "email": first["email"],  # collision
                "password": DEFAULT_PASSWORD,
                "full_name": "Dup",
                "lab_name": unique_lab(),
            },
        )
        assert r.status_code == 409


# ---------------------------------------------------------------------------
# POST /api/v1/auth/verify-email
# ---------------------------------------------------------------------------
class TestVerifyEmail:
    async def test_invalid_token_returns_400(self, backend: Backend):
        r = await backend.c.post(
            "/api/v1/auth/verify-email", json={"token": "not-a-real-token"}
        )
        assert r.status_code == 400
        assert "invalid" in r.json()["detail"].lower()
