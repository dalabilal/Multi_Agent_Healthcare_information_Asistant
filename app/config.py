from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Multi-Agent Healthcare Assistant"
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_path: str = "data/app.db"
    openai_api_key: str = ""
    chroma_path: str = "data/chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


settings = Settings()
