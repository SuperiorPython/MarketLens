from fastapi.testclient import TestClient

from marketlens.config import get_settings
from marketlens.main import app
from marketlens.ratelimit import client_key, is_expensive

client = TestClient(app)


def configure(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(f"MARKETLENS_{k}", str(v))
    get_settings.cache_clear()


def test_blocks_after_the_limit_with_retry_after(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=3)
    codes = [client.get("/stats").status_code for _ in range(5)]
    assert 429 in codes[3:]
    assert codes[:3].count(429) == 0
    r = client.get("/stats")
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1
    assert "Too many" in r.json()["detail"]


def test_health_is_never_limited(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=1)
    assert all(client.get("/health").status_code == 200 for _ in range(5))


def test_zero_turns_the_limit_off(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=0)
    assert all(client.get("/health").status_code == 200 for _ in range(5))
    assert all(client.get("/industries/nope").status_code != 429 for _ in range(5))


def test_expensive_paths_have_their_own_smaller_limit(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=100, RATE_LIMIT_EXPENSIVE_PER_MINUTE=2)
    codes = [client.get("/report/AAPL").status_code for _ in range(4)]
    assert codes[2:] == [429, 429]
    assert client.get("/stats").status_code != 429  # normal bucket unaffected


def test_429_still_carries_cors_headers(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=1)
    origin = {"Origin": "http://localhost:5173"}
    client.get("/stats", headers=origin)
    r = client.get("/stats", headers=origin)
    assert r.status_code == 429
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_clients_are_counted_separately_behind_a_proxy(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=1, TRUSTED_PROXY_HOPS=1)
    a = {"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}
    b = {"X-Forwarded-For": "9.9.9.9, 2.2.2.2"}
    assert client.get("/stats", headers=a).status_code != 429
    assert client.get("/stats", headers=a).status_code == 429
    assert client.get("/stats", headers=b).status_code != 429


def test_client_key_ignores_forged_left_hand_entries():
    scope = {"headers": [(b"x-forwarded-for", b"6.6.6.6, 1.1.1.1")], "client": ("10.0.0.1", 1)}
    assert client_key(scope, 1) == "1.1.1.1"
    assert client_key(scope, 0) == "10.0.0.1"
    assert client_key({"headers": [], "client": None}, 1) == "unknown"


def test_which_requests_count_as_expensive():
    assert is_expensive("/report/AAPL", b"")
    assert is_expensive("/screen", b"as_of=2020-01-01")
    assert not is_expensive("/screen", b"min_roe=0.1")
    assert not is_expensive("/industries", b"")


def test_slow_changing_endpoints_are_cacheable(monkeypatch):
    configure(monkeypatch, RATE_LIMIT_PER_MINUTE=0)
    r = client.get("/stats")
    if r.status_code == 200:
        assert r.headers["cache-control"] == "public, max-age=300"
    assert "cache-control" not in client.get("/health").headers
