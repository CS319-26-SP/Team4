from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ai_provider: str = "gemini"  # gemini | ollama | nvidia_nim

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-pro"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"

    nvidia_nim_api_key: str = ""
    nvidia_nim_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_nim_model: str = "meta/llama-3.3-70b-instruct"

    overleaf_email: str | None = None
    overleaf_password: str | None = None

    crossref_user_agent_email: str | None = None

    section_split_token_threshold: int = 8000
    paper_memory_token_cap: int = 1500
    llm_max_retries: int = 3
    fuzzy_match_threshold: int = 80

    agent_data_dir: str = "/app/data"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
