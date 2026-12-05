import pytest

from marketlens.config import get_settings


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Keep a developer's real .env from changing test behaviour.
    An empty environment value overrides the .env file."""
    monkeypatch.setenv("MARKETLENS_ENV", "dev")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
