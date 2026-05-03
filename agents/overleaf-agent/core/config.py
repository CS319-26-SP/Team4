from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application-wide configuration loaded from environment variables and .env file.

    All attributes map directly to environment variable names (case-insensitive).
    Pydantic Settings resolves values in the following priority order:
    environment variables, then the ``.env`` file at the project root, then the
    field-level defaults defined here.

    Attributes:
        ai_provider: Which AI backend to use for review generation.
            Accepted values are ``"gemini"`` (Google Gemini) and
            ``"ollama"`` (local Ollama instance).
        gemini_api_key: API key for the Google Gemini service.
        gemini_model: Gemini model identifier to use for inference.
        ollama_base_url: Base URL of the local Ollama HTTP API.
        ollama_model: Ollama model tag to target (e.g. ``"mistral:latest"``).
        overleaf_email: Email address used to authenticate with Overleaf.
        overleaf_password: Password used to authenticate with Overleaf.
        crossref_contact_email: Contact email forwarded to Crossref in the
            ``User-Agent`` header to comply with their polite-pool policy.
        crossref_rate_limit_per_second: Maximum Crossref API requests per second.
        crossref_concurrency_limit: Maximum concurrent in-flight Crossref requests.
        crossref_retry_count: Number of times to retry a failed Crossref request.
        crossref_retry_backoff_seconds: Per-attempt sleep durations (seconds) for
            Crossref retries. Parsed from a comma-separated string or list.
        postgres_user: PostgreSQL username.
        postgres_password: PostgreSQL password.
        postgres_db: PostgreSQL database name.
        postgres_host: Hostname or IP of the PostgreSQL server.
        postgres_port: TCP port of the PostgreSQL server.
    """
    # Determines which AI model provider to use.
    # Options: "gemini" for Google Gemini or "ollama" for a local Ollama instance.
    ai_provider: str = "gemini"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-pro"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "mistral:latest"

    # Overleaf credentials used by the Playwright scraper to authenticate and access private projects.
    overleaf_email: str | None = None
    overleaf_password: str | None = None
    crossref_contact_email: str | None = None
    crossref_rate_limit_per_second: float = 2.0
    crossref_concurrency_limit: int = 1
    crossref_retry_count: int = 3
    crossref_retry_backoff_seconds: list[float] = Field(default_factory=lambda: [2.0, 4.0, 8.0])

    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "lab_papers"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    @property
    def postgres_dsn(self) -> str:
        """Build the asyncpg-compatible PostgreSQL connection DSN.

        Assembles the DSN from the individual ``postgres_*`` settings so callers
        never need to construct it manually. The scheme used is
        ``postgresql://`` which is accepted by both asyncpg and SQLAlchemy's
        async engine.

        Returns:
            A connection string of the form
            ``postgresql://<user>:<password>@<host>:<port>/<db>``.
        """
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @field_validator("crossref_retry_backoff_seconds", mode="before")
    @classmethod
    def _parse_crossref_retry_backoff_seconds(cls, value: object) -> list[float]:
        """Parse the crossref retry backoff config value into a list of floats.

        Supports three input forms so the setting can be supplied naturally both
        from ``.env`` files (comma-separated string) and from Python code (list
        or tuple). Called automatically by Pydantic before the field is
        validated.

        Args:
            value: The raw value read from the environment or ``.env`` file.
                Accepted forms are:

                * ``None`` — returns the built-in default ``[2.0, 4.0, 8.0]``.
                * ``str`` — a comma-separated list of floats, e.g.
                  ``"1.0,2.0,4.0"``.
                * ``list`` or ``tuple`` — elements are cast to ``float``.

        Returns:
            A list of ``float`` values representing the per-retry sleep
            durations in seconds.

        Raises:
            ValueError: If ``value`` is not one of the accepted types.
        """
        if value is None:
            return [2.0, 4.0, 8.0]
        if isinstance(value, str):
            return [float(part.strip()) for part in value.split(",") if part.strip()]
        if isinstance(value, (list, tuple)):
            return [float(part) for part in value]
        raise ValueError("crossref_retry_backoff_seconds must be a comma-separated string or list")

    # Configures Pydantic to load variables from the '.env' file in the root directory.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


# Single instance of Settings to be imported across the app.
settings = Settings()
