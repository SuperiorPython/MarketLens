from fastapi.testclient import TestClient

from marketlens.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_health_reports_the_callers_address_for_checking_proxy_hops(monkeypatch):
    from marketlens.config import get_settings

    monkeypatch.setenv("MARKETLENS_TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    r = client.get("/health", headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9"})
    assert r.json()["client"] == "203.0.113.9"
