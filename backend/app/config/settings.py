"""Application settings, read from environment variables or the root .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# settings.py -> config -> app -> backend -> plantops-ai
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Every variable is prefixed, e.g. ``log_level`` is read from ``PLANTOPS_LOG_LEVEL``."""

    model_config = SettingsConfigDict(
        env_prefix="PLANTOPS_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        # The same .env also holds Docker Compose variables that the backend does not use.
        extra="ignore",
    )

    app_name: str = "PlantOps AI"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_v1_prefix: str = "/api/v1"
    # Lists are written as JSON in the environment: ["http://localhost:4200"]
    cors_origins: list[str] = ["http://localhost:4200"]


@lru_cache
def get_settings() -> Settings:
    """Return one shared instance, so the environment is read and validated only once."""
    return Settings()
