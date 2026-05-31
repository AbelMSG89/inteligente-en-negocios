from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BI Agent"
    db_path: Path = PROJECT_ROOT / "example" / "data" / "bi.sqlite"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "dolphin3:latest"
    ollama_timeout: float = 120.0

    max_sql_attempts: int = 3
    max_rows_returned: int = 1000

    cors_origins: list[str] = ["*"]


settings = Settings()
