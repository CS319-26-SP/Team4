# This file handles the application configuration.
# It uses Pydantic Settings to load environment variables from a .env file
# and provides a centralized 'settings' object for the rest of the application.

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Determines which AI model provider to use. 
    # Options: "gemini" for Google Gemini or "ollama" for a local Ollama instance.
    ai_provider: str = "gemini"

    # Gemini API configurations
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-pro"
    # A comma-separated list of models used by the AI agent for different tasks.
    gemini_agent_models: str = "gemini-2.5-pro,gemini-2.5-flash"
    # Limits the input size to avoid token limit errors.
    gemini_agent_max_input_chars: int = 12000

    # Ollama API configurations for local LLM execution.
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "mistral:latest"

    # Overleaf credentials used by the Playwright scraper to authenticate and access private projects.
    overleaf_email: str | None = None
    overleaf_password: str | None = None

    # Configures Pydantic to load variables from the '.env' file in the root directory.
    model_config = SettingsConfigDict(env_file=".env")


# Single instance of Settings to be imported across the app.
settings = Settings()
