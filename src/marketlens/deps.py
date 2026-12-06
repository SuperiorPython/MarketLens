"""Shared FastAPI dependencies (kept apart from main so routers can use them)."""

from functools import lru_cache

import httpx
import psycopg
from fastapi import HTTPException

from marketlens.config import get_settings
from marketlens.data.edgar import EdgarClient


@lru_cache
def get_edgar_client() -> EdgarClient:
    settings = get_settings()
    http = httpx.Client(timeout=30, follow_redirects=True)
    return EdgarClient(http, settings.sec_user_agent, settings.cache_dir / "edgar")


def get_db():
    """A database connection for one request, closed afterwards."""
    try:
        conn = psycopg.connect(get_settings().database_url, connect_timeout=3)
    except psycopg.OperationalError:
        raise HTTPException(
            status_code=503,
            detail="Can't reach the database. Is it running? (docker compose up -d)",
        )
    try:
        yield conn
    finally:
        conn.close()
