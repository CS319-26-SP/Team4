"""Integration-test fixtures.

These tests hit the real backend at TEST_BACKEND_URL (default
http://localhost:8000) and use a direct asyncpg connection to bypass email
verification, promote system admins, and clean up created rows.

Every test row is namespaced with a per-session prefix (RUN_ID) so cleanup
can DELETE only the data this run created — production rows are never
touched.

Run only the integration suite with:
    uv run pytest tests/integration -q
"""
from __future__ import annotations

import os
import uuid as _uuid
from collections.abc import AsyncIterator

import asyncpg
import httpx
import pytest_asyncio

# ---------------------------------------------------------------------------
# Config (env-overridable so CI can point at a different stack)
# ---------------------------------------------------------------------------
BACKEND_URL = os.getenv("TEST_BACKEND_URL", "http://localhost:8000")

PG_USER = os.getenv("POSTGRES_USER", "postgres")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "postgres")
PG_HOST = os.getenv("POSTGRES_HOST", "localhost")
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_DB = os.getenv("POSTGRES_DB", "lab_papers")

RUN_ID = _uuid.uuid4().hex[:8]
EMAIL_PREFIX = f"itest_{RUN_ID}_"
LAB_PREFIX = f"ITestLab_{RUN_ID}_"
VENUE_PREFIX = f"ITestVenue_{RUN_ID}_"
PAPER_PREFIX = f"ITestPaper_{RUN_ID}_"

DEFAULT_PASSWORD = "TestPass123!"


def unique_email(slug: str = "u") -> str:
    return f"{EMAIL_PREFIX}{slug}_{_uuid.uuid4().hex[:6]}@example.com"


def unique_lab() -> str:
    return f"{LAB_PREFIX}{_uuid.uuid4().hex[:6]}"


def unique_venue() -> str:
    return f"{VENUE_PREFIX}{_uuid.uuid4().hex[:6]}"


def unique_paper(slug: str = "p") -> str:
    return f"{PAPER_PREFIX}{slug}_{_uuid.uuid4().hex[:6]}"


# ---------------------------------------------------------------------------
# Postgres pool — session-scoped
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def pg_pool() -> AsyncIterator[asyncpg.Pool]:
    pool = await asyncpg.create_pool(
        user=PG_USER,
        password=PG_PASS,
        database=PG_DB,
        host=PG_HOST,
        port=PG_PORT,
        min_size=1,
        max_size=4,
    )
    yield pool
    await pool.close()


async def _purge(conn: asyncpg.Connection) -> None:
    """Remove every row created by this test session.

    Order matters: FKs flow users → lab_members/lab_directors → labs and
    venue_requests → venues. We DELETE leaves before parents.
    """
    await conn.execute(
        "DELETE FROM venue_requests WHERE name LIKE $1 || '%'", VENUE_PREFIX
    )
    await conn.execute("DELETE FROM venues WHERE name LIKE $1 || '%'", VENUE_PREFIX)
    # papers cascade to assignments, co_authors, paper_reviewer_history.
    # Delete papers BEFORE labs because papers.lab_id has no ON DELETE CASCADE.
    await conn.execute("DELETE FROM papers WHERE title LIKE $1 || '%'", PAPER_PREFIX)
    # users / labs cascade to memberships, invitations, directors
    await conn.execute(
        "DELETE FROM lab_requests WHERE email LIKE $1 || '%' OR lab_name LIKE $2 || '%'",
        EMAIL_PREFIX,
        LAB_PREFIX,
    )
    await conn.execute("DELETE FROM labs WHERE name LIKE $1 || '%'", LAB_PREFIX)
    await conn.execute("DELETE FROM users WHERE email LIKE $1 || '%'", EMAIL_PREFIX)


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def _cleanup(pg_pool: asyncpg.Pool):
    async with pg_pool.acquire() as conn:
        await _purge(conn)
    yield
    async with pg_pool.acquire() as conn:
        await _purge(conn)


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture(loop_scope="session")
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=BACKEND_URL, timeout=15.0) as c:
        yield c


# ---------------------------------------------------------------------------
# High-level Backend helper exposed to tests
# ---------------------------------------------------------------------------
class Backend:
    """Thin wrapper that handles the registration → verification → login
    dance and provides lab-aware request helpers."""

    def __init__(self, client: httpx.AsyncClient, pool: asyncpg.Pool) -> None:
        self.c = client
        self.pool = pool

    # ----- DB shortcuts ----------------------------------------------------
    async def verify_email_directly(self, email: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET is_email_verified=true WHERE email=$1", email
            )

    async def _approve_lab_request_directly(self, email: str) -> None:
        """Promote a pending lab_requests row into real User + Lab +
        LabDirector + LabMember rows. Mirrors what the /admin approval
        endpoint does, but skips admin auth so tests don't need it."""
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT request_id, password_hash, full_name, lab_name "
                "FROM lab_requests WHERE email=$1 AND status='pending'",
                email,
            )
            assert row is not None, f"no pending lab_request for {email}"
            user_id = _uuid.uuid4()
            lab_id = _uuid.uuid4()
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO users (user_id, email, password_hash, full_name, "
                    "is_active, is_email_verified, is_system_admin) "
                    "VALUES ($1, $2, $3, $4, true, false, false)",
                    user_id,
                    email,
                    row["password_hash"],
                    row["full_name"],
                )
                await conn.execute(
                    "INSERT INTO labs (lab_id, name) VALUES ($1, $2)",
                    lab_id,
                    row["lab_name"],
                )
                await conn.execute(
                    "INSERT INTO lab_members (user_id, lab_id) VALUES ($1, $2)",
                    user_id,
                    lab_id,
                )
                await conn.execute(
                    "INSERT INTO lab_directors (user_id, lab_id) VALUES ($1, $2)",
                    user_id,
                    lab_id,
                )
                await conn.execute(
                    "UPDATE lab_requests SET status='approved', decided_at=now() "
                    "WHERE request_id=$1",
                    row["request_id"],
                )

    async def make_admin(self, email: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET is_system_admin=true WHERE email=$1", email
            )

    async def fetch_invitation_row(self, lab_id: str) -> asyncpg.Record | None:
        async with self.pool.acquire() as conn:
            return await conn.fetchrow(
                "SELECT id, code, token, revoked, uses_count "
                "FROM lab_invitations WHERE lab_id=$1 ORDER BY created_at DESC LIMIT 1",
                _uuid.UUID(str(lab_id)),
            )

    # ----- HTTP wrappers ---------------------------------------------------
    async def login(
        self, email: str, password: str = DEFAULT_PASSWORD
    ) -> tuple[str, dict]:
        r = await self.c.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        assert r.status_code == 200, f"login failed: {r.status_code} {r.text}"
        body = r.json()
        return body["access_token"], body["user"]

    async def register_author(self, *, slug: str = "a") -> dict:
        """Register a plain author, verify their email, log them in."""
        email = unique_email(slug)
        r = await self.c.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": DEFAULT_PASSWORD,
                "full_name": f"Author {slug}",
            },
        )
        assert r.status_code == 201, r.text
        await self.verify_email_directly(email)
        token, user = await self.login(email)
        return {"email": email, "token": token, "user": user}

    async def register_coordinator(self, *, slug: str = "c") -> dict:
        """Submit a coordinator's lab request, approve it directly via the
        DB (bypassing admin auth), verify, log in.

        Lab onboarding now goes through an admin-approval flow — this helper
        materializes the User + Lab + LabDirector rows the same way the
        admin endpoint does so that the existing test surface keeps working.
        """
        email = unique_email(slug)
        lab_name = unique_lab()
        r = await self.c.post(
            "/api/v1/auth/register-coordinator",
            json={
                "email": email,
                "password": DEFAULT_PASSWORD,
                "full_name": f"Coordinator {slug}",
                "lab_name": lab_name,
            },
        )
        assert r.status_code == 201, r.text
        await self._approve_lab_request_directly(email)
        await self.verify_email_directly(email)
        token, user = await self.login(email)
        assert user["labs"], "coordinator should have one lab after registration"
        lab_id = user["labs"][0]["lab_id"]
        return {
            "email": email,
            "token": token,
            "user": user,
            "lab_id": lab_id,
            "lab_name": lab_name,
        }

    async def add_member_to_lab(
        self, *, coordinator: dict, slug: str = "m"
    ) -> dict:
        """Register a fresh user and join them to the coordinator's lab.

        Returns the standard {email, token, user} dict, with a `user_id`
        convenience key pulled out so callers don't have to dig.
        """
        member = await self.register_author(slug=slug)
        invite = await self.c.post(
            "/api/v1/labs/current/invitations",
            json={"max_uses": 1, "expires_in_days": 1},
            headers=self.headers(coordinator["token"], lab_id=coordinator["lab_id"]),
        )
        assert invite.status_code == 201, invite.text
        join = await self.c.post(
            "/api/v1/labs/join-by-code",
            json={"code": invite.json()["code"]},
            headers=self.headers(member["token"]),
        )
        assert join.status_code == 200, join.text
        join_data = join.json()
        member["user_id"] = member["user"]["user_id"]
        member["lab_id"] = join_data["lab_id"]
        return member

    @staticmethod
    def headers(token: str, lab_id: str | None = None) -> dict[str, str]:
        h = {"Authorization": f"Bearer {token}"}
        if lab_id is not None:
            h["X-Lab-Id"] = str(lab_id)
        return h


@pytest_asyncio.fixture(loop_scope="session")
async def backend(client: httpx.AsyncClient, pg_pool: asyncpg.Pool) -> Backend:
    return Backend(client, pg_pool)


@pytest_asyncio.fixture(loop_scope="session")
async def author(backend: Backend) -> dict:
    return await backend.register_author()


@pytest_asyncio.fixture(loop_scope="session")
async def coordinator(backend: Backend) -> dict:
    return await backend.register_coordinator()
