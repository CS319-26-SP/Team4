import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_simple() -> None:
    """Test health endpoint without database connection."""
    with patch("app.api.v1.health.engine") as mock_engine:
        # Mock the database connection
        mock_connection = AsyncMock()
        mock_engine.connect.return_value.__aenter__.return_value = mock_connection
        mock_connection.execute = AsyncMock()

        client = TestClient(app)
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


@pytest.mark.skipif(
    True,  # Skip by default - requires running database
    reason="Requires PostgreSQL database running"
)
def test_health_endpoint_with_real_db() -> None:
    """Integration test with real database - only run when database is available."""
    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

