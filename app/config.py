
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
    artifact_dir: str = "data/artifacts"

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
    use_llm_medical_qa: bool = True

    medical_sources_online: bool = True
    medical_sources_timeout: float = 6.0

    # Answer cache: set REDIS_URL (e.g. redis://localhost:6379/0) to use Redis; otherwise memory is used.
    redis_url: str = ""
    cache_ttl_seconds: int = 86400
    sources_cache_ttl_seconds: int = 21600

    # RAG configuration
    chroma_path: str = "data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    use_vector_store: bool = True  # ChromaDB semantic retrieval (falls back to keywords)
    vector_max_distance: float = 1.1 


settings = Settings()
