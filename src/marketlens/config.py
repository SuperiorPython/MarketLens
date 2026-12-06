from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MARKETLENS_", env_file=".env", extra="ignore")

    env: str = "dev"
    sec_user_agent: str = "MarketLens Research unset@example.com"
    cache_dir: Path = Path("data/cache")
    # Matches the local database in docker-compose.yml.
    database_url: str = "postgresql://marketlens:marketlens@127.0.0.1:5433/marketlens"
    # Comma-separated browser origins allowed to call the API (your frontend's address).
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Requests per client per minute. 0 turns a limit off. The second limit covers
    # endpoints that call SEC or compute a past-date screen.
    rate_limit_per_minute: int = 120
    rate_limit_expensive_per_minute: int = 10
    # How many reverse proxies sit in front of the API (0 = none, use the socket address).
    # Hosted behind a proxy, set this so each visitor is limited separately.
    trusted_proxy_hops: int = 0


def parse_origins(value: str) -> list[str]:
    return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
