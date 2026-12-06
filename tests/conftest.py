import uuid
from functools import lru_cache

import psycopg
import pytest

from marketlens.config import get_settings
from marketlens.db.migrate import migrate
from marketlens.ratelimit import RateLimitMiddleware


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Keep a developer's real .env from changing test behaviour.
    An empty environment value overrides the .env file."""
    monkeypatch.setenv("MARKETLENS_ENV", "dev")
    get_settings.cache_clear()
    reset_rate_limits()
    yield
    get_settings.cache_clear()
    reset_rate_limits()


def reset_rate_limits():
    """The app is shared between tests, so request counts must not carry over."""
    from marketlens.main import app

    node = app.middleware_stack
    while node is not None:
        if isinstance(node, RateLimitMiddleware):
            node.reset()
            return
        node = getattr(node, "app", None)


@lru_cache
def database_reachable(url: str) -> bool:
    """Checked once per run, so a stopped database costs one timeout, not one per test."""
    try:
        psycopg.connect(url, connect_timeout=3).close()
    except psycopg.OperationalError:
        return False
    return True


@pytest.fixture
def conn():
    """A connection whose tables live in a throwaway schema; loaded data is untouched."""
    url = get_settings().database_url
    if not database_reachable(url):
        pytest.skip("PostgreSQL is not running (docker compose up -d)")
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {schema}")
        c.execute(f"SET search_path TO {schema}")
        try:
            migrate(c)
            yield c
        finally:
            c.execute(f"DROP SCHEMA {schema} CASCADE")
