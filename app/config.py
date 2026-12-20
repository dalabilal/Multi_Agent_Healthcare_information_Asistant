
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
    upload_dir: str = "data/uploads"

    # Origins allowed to call the API from the browser (React dashboard)
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Existing OpenAI configuration
    openai_api_key: str = ""

    # OpenRouter configuration
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"
    openrouter_timeout: float = 20.0

    # Independent LLM features
    use_llm_polishing: bool = False
    use_llm_medical_qa: bool = False

    # Redis cache configuration
    redis_url: str = "redis://localhost:6379/0"
    medical_qa_cache_enabled: bool = True
    medical_qa_cache_ttl: int = 3600

    # RAG configuration
    chroma_path: str = "data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


settings = Settings()
