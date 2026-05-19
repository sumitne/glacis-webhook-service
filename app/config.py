from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM provider: ollama (free/local), groq (free tier), anthropic (paid)
    llm_provider: str = "groq"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-haiku-20241022"
    database_url: str = "postgresql+asyncpg://glacis:glacis@localhost:5432/glacis"
    worker_poll_interval_ms: int = 500
    log_level: str = "info"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    worker_max_retries: int = 3


settings = Settings()
