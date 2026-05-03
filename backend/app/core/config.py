from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_KEY = "CHANGE-ME-IN-PRODUCTION"


class Settings(BaseSettings):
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
        if self.app_env != "development" and self.secret_key == _INSECURE_KEY:
            raise ValueError(
                "SECRET_KEY must be set to a secure value when APP_ENV is not 'development'."
            )
        return self

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
