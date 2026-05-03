from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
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

    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "lab_papers"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # Configures Pydantic to load variables from the '.env' file in the root directory.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


# Single instance of Settings to be imported across the app.
settings = Settings()
