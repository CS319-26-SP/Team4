from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_KEY = "CHANGE-ME-IN-PRODUCTION"


class Settings(BaseSettings):
    """Application-wide configuration loaded from environment variables and a ``.env`` file.

    All fields map directly to environment variable names (case-insensitive).
    Sensitive fields such as ``secret_key`` and ``admin_password_hash`` must be
    overridden in production via environment variables or a ``.env`` file.

    Attributes:
        app_name: Human-readable name of the application.
        app_env: Runtime environment identifier (e.g. ``"development"``,
            ``"production"``). Controls security-validation strictness.
        postgres_user: PostgreSQL login role used for the async engine.
        postgres_password: Password for the PostgreSQL login role.
        postgres_db: Name of the target PostgreSQL database.
        postgres_host: Hostname or Docker service name of the PostgreSQL
            server (use ``"localhost"`` for local dev outside Docker).
        postgres_port: TCP port on which PostgreSQL is listening.
        secret_key: HMAC-SHA256 signing secret for JWT tokens.  Must be
            changed to a cryptographically strong value in non-development
            environments.
        access_token_expire_minutes: Lifetime of issued JWTs in minutes
            (default 24 hours).
        frontend_base_url: Base URL of the frontend application, used to
            construct verification and invitation links sent in emails.
        overleaf_agent_url: Internal URL of the Overleaf agent service.
        resend_api_key: API key for the Resend transactional email service.
            Email verification is skipped when this is empty.
        email_from: RFC 5322 formatted ``From`` address used for outgoing mail.
        email_verification_expire_minutes: Lifetime of email-verification
            tokens in minutes (default 24 hours).
        admin_password_hash: Bcrypt hash of the single shared system-admin
            password.  Generate with:
            ``python -c "import bcrypt; print(bcrypt.hashpw(b'PW', bcrypt.gensalt()).decode())"``
        admin_session_expire_minutes: Lifetime of admin session tokens in
            minutes (default 60 minutes).
    """

    app_name: str = "bilsen-review-automation"
    app_env: str = "development"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "lab_papers"
    postgres_host: str = "db"
    postgres_port: int = 5432

    # Auth / JWT
    secret_key: str = _INSECURE_KEY
    access_token_expire_minutes: int = 60 * 24  # 24 hours

    # Frontend base URL (used to build invitation links)
    frontend_base_url: str = "http://localhost:5173"

    # Overleaf agent service URL
    overleaf_agent_url: str = "http://overleaf-agent:8001"

    # Resend email service
    resend_api_key: str = ""
    email_from: str = "R2R <noreply@ready2review.com>"
    email_verification_expire_minutes: int = 60 * 24  # 24 hours

    # System admin (single shared password, bcrypt hashed in env).
    # Generate with: python -c "import bcrypt; print(bcrypt.hashpw(b'YOURPW', bcrypt.gensalt()).decode())"
    admin_password_hash: str = ""
    admin_session_expire_minutes: int = 60

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def _validate_secret_key(self) -> "Settings":
        """Reject the default insecure key in non-development environments.

        Raises:
            ValueError: When ``app_env`` is not ``"development"`` and
                ``secret_key`` still holds the placeholder value.

        Returns:
            The validated :class:`Settings` instance (unchanged).
        """
        if self.app_env != "development" and self.secret_key == _INSECURE_KEY:
            raise ValueError(
                "SECRET_KEY must be set to a secure value when APP_ENV is not 'development'."
            )
        return self

    @property
    def database_url(self) -> str:
        """Construct the async SQLAlchemy connection URL for PostgreSQL.

        Combines the individual ``postgres_*`` settings into an
        ``asyncpg``-compatible DSN used by :func:`app.core.db.engine`.

        Returns:
            A connection string of the form
            ``postgresql+asyncpg://<user>:<password>@<host>:<port>/<db>``.
        """
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
