# TO Run automated tests

docker compose run --rm   -e TEST_BACKEND_URL=http://fastapi-app:8000   -e POSTGRES_HOST=postgres   fastapi-app  uv run pytest tests/integration -q  