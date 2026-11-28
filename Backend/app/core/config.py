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
    supabase_publishable_key: SecretStr = Field(min_length=1)
    dataset_path: Path = BACKEND_DIR.parent / "Grocery_Inventory_and_Sales_Dataset.csv"
    safety_stock_units: int = Field(default=0, ge=0)
    minimum_order_quantity: int = Field(default=1, ge=1)
    approval_cost_threshold: float = Field(default=1000.0, gt=0)
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8443"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origins.split(",") if origin.strip()]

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
