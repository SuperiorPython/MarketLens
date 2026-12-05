from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MARKETLENS_", env_file=".env", extra="ignore")

    env: str = "dev"
    sec_user_agent: str = "MarketLens Research unset@example.com"
    cache_dir: Path = Path("data/cache")
    # Comma-separated browser origins allowed to call the API (your frontend's address).
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


def parse_origins(value: str) -> list[str]:
    return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
