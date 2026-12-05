from fastapi.testclient import TestClient

from marketlens.config import Settings, parse_origins
from marketlens.main import app

client = TestClient(app)


def test_parse_origins():
    assert parse_origins(" http://a.com/ , ,http://b.com") == ["http://a.com", "http://b.com"]
    assert parse_origins("") == []


def test_leftover_env_keys_are_ignored(tmp_path):
    env = tmp_path / ".env"
    env.write_text("MARKETLENS_API_TOKEN=old\nMARKETLENS_DB_PATH=old.db\n", encoding="utf-8")
    Settings(_env_file=env)  # must not raise


def test_cors_allows_frontend_origin_and_blocks_others():
    ok = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_api_is_read_only():
    for route in app.routes:
        assert getattr(route, "methods", set()) <= {"GET", "HEAD"}, route.path
