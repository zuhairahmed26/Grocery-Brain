"""Central application settings loaded from Backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Validated runtime configuration for GroceryBrain."""

    app_env: str = Field(min_length=1)
    cohere_api_key: SecretStr = Field(min_length=1)
    cohere_model: str = Field(min_length=1)
    supabase_url: str = Field(min_length=1)
    supabase_key: SecretStr = Field(min_length=1)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the shared, validated settings instance."""
    return Settings()


settings = get_settings()
