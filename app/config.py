
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )

    app_name: str = "Multi-Agent Healthcare Assistant"
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_path: str = "data/app.db"

    # Existing OpenAI configuration
    openai_api_key: str = ""

    # OpenRouter configuration
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"
    use_llm_polishing: bool = False
    openrouter_timeout: float = 20.0

    # RAG configuration
    chroma_path: str = "data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


settings = Settings()
