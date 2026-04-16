"""Tests for /api/v1/auth endpoints (register, login, me)."""
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.models.user import User

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SVC = "app.api.v1.auth.router.service"


def _make_user(**kwargs) -> User:
    """Return a minimal User instance for mocking."""
    defaults = dict(
        user_id=uuid.uuid4(),
        email="test@bilkent.edu.tr",
        password_hash="$2b$12$hashedvalue",
        is_system_admin=False,
        is_active=True,
        is_email_verified=True,
        full_name="Test User",
        bilkent_id=None,
    )
    defaults.update(kwargs)
    user = MagicMock(spec=User)
    for k, v in defaults.items():
        setattr(user, k, v)
    return user


# ---------------------------------------------------------------------------
# POST /api/v1/auth/register
# ---------------------------------------------------------------------------


class TestRegister:
    def test_register_success(self):
        """New user registers and receives an access token."""
        mock_user = _make_user()

        with (
            patch(f"{_SVC}.get_user_by_email", new_callable=AsyncMock, return_value=None),
            patch(f"{_SVC}.create_user", new_callable=AsyncMock, return_value=mock_user),
            patch(f"{_SVC}.create_token_for_user", return_value="fake-token"),
            patch(f"{_SVC}.load_user_labs", new_callable=AsyncMock, return_value=[]),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/register",
                json={"email": "test@bilkent.edu.tr", "password": "securepass123"},
            )

        assert response.status_code == 201
        body = response.json()
        assert body["access_token"] == "fake-token"
        assert body["token_type"] == "bearer"
        assert body["user"]["email"] == mock_user.email
        assert body["user"]["labs"] == []

    def test_register_duplicate_email_returns_409(self):
        """Registering with an already-taken email returns 409 Conflict."""
        existing_user = _make_user()

        with (
            patch(f"{_SVC}.get_user_by_email", new_callable=AsyncMock, return_value=existing_user),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/register",
                json={"email": "test@bilkent.edu.tr", "password": "securepass123"},
            )

        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]

    def test_register_short_password_returns_422(self):
        """Password shorter than 8 characters fails validation."""
        client = TestClient(app)
        response = client.post(
            "/api/v1/auth/register",
            json={"email": "test@bilkent.edu.tr", "password": "short"},
        )
        assert response.status_code == 422

    def test_register_invalid_email_returns_422(self):
        """Invalid email format fails validation."""
        client = TestClient(app)
        response = client.post(
            "/api/v1/auth/register",
            json={"email": "not-an-email", "password": "securepass123"},
        )
        assert response.status_code == 422

    def test_register_with_profile_fields(self):
        """Registration with optional full_name and bilkent_id succeeds."""
        mock_user = _make_user(full_name="Ege Doe", bilkent_id="22001234")

        with (
            patch(f"{_SVC}.get_user_by_email", new_callable=AsyncMock, return_value=None),
            patch(f"{_SVC}.create_user", new_callable=AsyncMock, return_value=mock_user),
            patch(f"{_SVC}.create_token_for_user", return_value="fake-token"),
            patch(f"{_SVC}.load_user_labs", new_callable=AsyncMock, return_value=[]),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "ege@bilkent.edu.tr",
                    "password": "securepass123",
                    "full_name": "Ege Doe",
                    "bilkent_id": "22001234",
                },
            )

        assert response.status_code == 201


# ---------------------------------------------------------------------------
# POST /api/v1/auth/login
# ---------------------------------------------------------------------------


class TestLogin:
    def test_login_success(self):
        """Valid credentials return an access token."""
        mock_user = _make_user()

        with (
            patch(f"{_SVC}.authenticate_user", new_callable=AsyncMock, return_value=mock_user),
            patch(f"{_SVC}.create_token_for_user", return_value="login-token"),
            patch(f"{_SVC}.load_user_labs", new_callable=AsyncMock, return_value=[]),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/login",
                json={"email": "test@bilkent.edu.tr", "password": "securepass123"},
            )

        assert response.status_code == 200
        body = response.json()
        assert body["access_token"] == "login-token"
        assert body["token_type"] == "bearer"

    def test_login_wrong_credentials_returns_401(self):
        """Wrong email or password returns 401 Unauthorized."""
        with (
            patch(f"{_SVC}.authenticate_user", new_callable=AsyncMock, return_value=None),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/login",
                json={"email": "test@bilkent.edu.tr", "password": "wrongpassword"},
            )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"

    def test_login_deactivated_account_returns_403(self):
        """Deactivated account returns 403 Forbidden."""
        inactive_user = _make_user(is_active=False)

        with (
            patch(f"{_SVC}.authenticate_user", new_callable=AsyncMock, return_value=inactive_user),
            patch("app.core.db.get_db_session", return_value=AsyncMock()),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/login",
                json={"email": "test@bilkent.edu.tr", "password": "securepass123"},
            )

        assert response.status_code == 403
        assert response.json()["detail"] == "Account is deactivated"


# ---------------------------------------------------------------------------
# GET /api/v1/auth/me
# ---------------------------------------------------------------------------


class TestGetMe:
    def test_get_me_success(self):
        """A valid token returns the current user's profile."""
        mock_user = _make_user()

        async def _override_db():
            mock_db = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalar_one_or_none.return_value = mock_user
            mock_db.execute = AsyncMock(return_value=mock_result)
            yield mock_db

        token_payload = {
            "sub": str(mock_user.user_id),
            "is_system_admin": mock_user.is_system_admin,
        }
        with (
            patch("app.core.dependencies.decode_access_token", return_value=token_payload),
            patch(f"{_SVC}.load_user_labs", new_callable=AsyncMock, return_value=[]),
        ):
            from app.core.db import get_db_session

            app.dependency_overrides[get_db_session] = _override_db
            try:
                client = TestClient(app)
                response = client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": "Bearer valid-token"},
                )
            finally:
                app.dependency_overrides.pop(get_db_session, None)

        assert response.status_code == 200
        body = response.json()
        assert body["email"] == mock_user.email
        assert body["is_system_admin"] == mock_user.is_system_admin

    def test_get_me_no_token_returns_401(self):
        """Missing Authorization header returns 401."""
        client = TestClient(app)
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401

    def test_get_me_invalid_token_returns_401(self):
        """An invalid/expired JWT returns 401."""
        with patch("app.core.dependencies.decode_access_token", return_value=None):
            client = TestClient(app)
            response = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer invalid-token"},
            )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid or expired token"
