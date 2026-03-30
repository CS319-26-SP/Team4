# AI Assistance Rules

These rules are mandatory for all AI-generated code and guidance in this repository.

## Backend Engineering Rules

1. Backend implementations must use `async/await` end-to-end.
2. Database access must use SQLAlchemy 2.0 with the async engine and async sessions.
3. Pydantic v2 must be used for every data validation and schema model.
4. New backend endpoints must include tests under `backend/tests/`.

## Git Commit Rules

All commits must follow Conventional Commits format:

`<type>(<scope>): <description>`

Allowed `type` values:

- `feat`
- `fix`
- `docs`
- `style`
- `refactor`
- `test`
- `chore`

Commit message requirements:

- Use imperative mood.
- Correct example: `feat(auth): add login`
- Incorrect example: `feat(auth): added login`

## DevOps Rules

1. Keep services container-first and reproducible via `docker-compose`.
2. Do not commit secrets; use `.env` files and environment variables.
3. Keep linting and formatting standards enforced with Ruff (Python) and Prettier (JavaScript).
