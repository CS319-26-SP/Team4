"""Tests for /api/v1/auth/assignments (coordinator → reviewer assignment)."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.main import app
from app.models.paper import Paper
from app.models.user import User


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _user(**kwargs):
    defaults = dict(
        user_id=uuid.uuid4(),
        email="director@bilkent.edu.tr",
        full_name="Dir Ector",
        is_system_admin=False,
        is_active=True,
        is_email_verified=True,
    )
    defaults.update(kwargs)
    u = MagicMock(spec=User)
    for k, v in defaults.items():
        setattr(u, k, v)
    return u


def _paper(**kwargs):
    defaults = dict(
        paper_id=uuid.uuid4(),
        lab_id=uuid.uuid4(),
        title="Test Paper",
        status="awaiting_assignment",
        version="v1.0",
        is_assigned=False,
        submitted_at=None,
        created_at=None,
    )
    defaults.update(kwargs)
    p = MagicMock(spec=Paper)
    for k, v in defaults.items():
        setattr(p, k, v)
    return p


def _scalar(value):
    """Build a mock result whose scalar_one_or_none returns value."""
    r = MagicMock()
    r.scalar_one_or_none.return_value = value
    return r


def _install_overrides(current_user, execute_sequence):
    """
    Install dependency overrides that:
      - serve `current_user` for get_current_user
      - return pre-seeded execute() results in order for each db call
    Returns a tearDown() to remove overrides.
    """
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(side_effect=execute_sequence)
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()

    async def _fake_refresh(obj):
        """Simulate DB-generated fields after INSERT."""
        if hasattr(obj, "assignment_id") and obj.assignment_id is None:
            obj.assignment_id = uuid.uuid4()
        if hasattr(obj, "created_at") and obj.created_at is None:
            obj.created_at = datetime.now(timezone.utc)

    mock_db.refresh = AsyncMock(side_effect=_fake_refresh)

    async def _db_override():
        yield mock_db

    async def _user_override():
        return current_user

    app.dependency_overrides[get_db_session] = _db_override
    app.dependency_overrides[get_current_user] = _user_override

    def teardown():
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(get_current_user, None)

    return mock_db, teardown


# ---------------------------------------------------------------------------
# POST /api/v1/auth/assignments
# ---------------------------------------------------------------------------


class TestCreateAssignment:
    def test_happy_path_marks_paper_assigned(self):
        director = _user()
        paper = _paper()
        reviewer = _user(user_id=uuid.uuid4(), email="rev@bilkent.edu.tr", full_name="Rev Iewer")

        # Order of db.execute() inside create_assignment:
        #   1) SELECT paper  2) SELECT LabDirector  3) SELECT reviewer User
        #   4) SELECT LabMember  5) SELECT existing Assignment (dup check)
        sequence = [
            _scalar(paper),
            _scalar(MagicMock()),          # director row exists
            _scalar(reviewer),
            _scalar(MagicMock()),          # reviewer is lab member
            _scalar(None),                 # no duplicate
        ]
        mock_db, teardown = _install_overrides(director, sequence)

        try:
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/assignments",
                json={
                    "paper_id": str(paper.paper_id),
                    "reviewer_id": str(reviewer.user_id),
                },
                headers={"Authorization": "Bearer t"},
            )
        finally:
            teardown()

        assert response.status_code == 201, response.text
        assert paper.is_assigned is True
        mock_db.add.assert_called_once()
        mock_db.commit.assert_awaited_once()

    def test_non_director_returns_403(self):
        user = _user()
        paper = _paper()

        sequence = [
            _scalar(paper),
            _scalar(None),  # no LabDirector row → 403
        ]
        _, teardown = _install_overrides(user, sequence)

        try:
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/assignments",
                json={
                    "paper_id": str(paper.paper_id),
                    "reviewer_id": str(uuid.uuid4()),
                },
                headers={"Authorization": "Bearer t"},
            )
        finally:
            teardown()

        assert response.status_code == 403
        assert paper.is_assigned is False

    def test_duplicate_assignment_returns_409(self):
        director = _user()
        paper = _paper()
        reviewer = _user(user_id=uuid.uuid4())

        sequence = [
            _scalar(paper),
            _scalar(MagicMock()),       # director
            _scalar(reviewer),
            _scalar(MagicMock()),       # lab member
            _scalar(MagicMock()),       # duplicate assignment exists
        ]
        _, teardown = _install_overrides(director, sequence)

        try:
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/assignments",
                json={
                    "paper_id": str(paper.paper_id),
                    "reviewer_id": str(reviewer.user_id),
                },
                headers={"Authorization": "Bearer t"},
            )
        finally:
            teardown()

        assert response.status_code == 409
        assert paper.is_assigned is False

    def test_missing_paper_returns_404(self):
        director = _user()

        sequence = [_scalar(None)]  # paper lookup fails
        _, teardown = _install_overrides(director, sequence)

        try:
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/assignments",
                json={
                    "paper_id": str(uuid.uuid4()),
                    "reviewer_id": str(uuid.uuid4()),
                },
                headers={"Authorization": "Bearer t"},
            )
        finally:
            teardown()

        assert response.status_code == 404

    def test_reviewer_not_in_lab_returns_400(self):
        director = _user()
        paper = _paper()
        reviewer = _user(user_id=uuid.uuid4())

        sequence = [
            _scalar(paper),
            _scalar(MagicMock()),       # director
            _scalar(reviewer),
            _scalar(None),              # not a lab member
        ]
        _, teardown = _install_overrides(director, sequence)

        try:
            client = TestClient(app)
            response = client.post(
                "/api/v1/auth/assignments",
                json={
                    "paper_id": str(paper.paper_id),
                    "reviewer_id": str(reviewer.user_id),
                },
                headers={"Authorization": "Bearer t"},
            )
        finally:
            teardown()

        assert response.status_code == 400
        assert paper.is_assigned is False
