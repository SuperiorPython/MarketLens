"""The /screen endpoint against a real PostgreSQL (skipped when it is not running)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from marketlens.config import get_settings
from marketlens.deps import get_db
from marketlens.load import refresh_metrics
from marketlens.main import app

OFF = {"min_revenue": 0, "max_age_months": 0}  # the sample years are old and tiny


def add_company(conn, cik, ticker, revenue, net_income, sic=None):
    conn.execute("INSERT INTO companies VALUES (%s, %s, %s, %s)", (cik, f"Company {cik}", ticker, sic))
    conn.execute("INSERT INTO filings VALUES (%s, 'a1', '10-K', %s)", (cik, date(2024, 2, 15)))
    for metric, values in (("revenue", revenue), ("net_income", net_income)):
        for year, value in zip((2022, 2023), values):
            conn.execute(
                "INSERT INTO fact_values VALUES (%s, 'a1', %s, NULL, %s, %s, 'x')",
                (cik, metric, date(year, 12, 31), value),
            )


@pytest.fixture
def api(conn):
    add_company(conn, 1, "FAST", (100, 150), (10, 30))  # growth 50%, margin 20%
    add_company(conn, 2, "SLOW", (100, 105), (10, 5))  # growth 5%, margin ~4.8%
    add_company(conn, 3, None, (100, 120), (10, 12))  # no ticker, growth 20%
    refresh_metrics(conn)
    app.dependency_overrides[get_db] = lambda: conn
    yield TestClient(app)
    app.dependency_overrides.clear()


def tickers(response):
    assert response.status_code == 200, response.text
    return [r["ticker"] for r in response.json()["results"]]


def test_results_are_ordered_by_growth_with_a_total(api):
    body = api.get("/screen", params=OFF).json()
    assert [r["ticker"] for r in body["results"]] == ["FAST", None, "SLOW"]
    assert body["total"] == 3
    first = body["results"][0]
    assert first["revenue_growth"] == pytest.approx(0.5)
    assert first["net_margin"] == pytest.approx(0.2)
    assert first["period_end"] == "2023-12-31"
    assert first["roe"] is None  # no equity figures in the sample


def test_filters_are_passed_through(api):
    assert tickers(api.get("/screen", params={**OFF, "min_revenue_growth": 0.1})) == ["FAST", None]
    assert tickers(api.get("/screen", params={**OFF, "min_net_margin": 0.1})) == ["FAST", None]
    assert tickers(api.get("/screen", params={**OFF, "min_revenue_growth": 5})) == []


def test_limit_keeps_the_full_total(api):
    body = api.get("/screen", params={**OFF, "limit": 1}).json()
    assert [r["ticker"] for r in body["results"]] == ["FAST"]
    assert body["total"] == 3


def test_default_filters_hide_old_and_small_companies(api):
    assert api.get("/screen").json() == {"total": 0, "limit": 50, "results": []}


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"limit": 201}, {"min_net_margin": 2}, {"min_revenue_growth": "abc"},
    {"max_age_months": -1}, {"min_growth_years": 0}, {"min_revenue": -5},
])
def test_bad_values_are_rejected(api, params):
    assert api.get("/screen", params=params).status_code == 422


def test_sql_text_in_a_value_is_just_a_bad_value(api):
    r = api.get("/screen", params={"min_roe": "0; DROP TABLE companies"})
    assert r.status_code == 422


def test_unreachable_database_gives_a_clear_503(monkeypatch):
    monkeypatch.setenv("MARKETLENS_DATABASE_URL", "postgresql://x:x@127.0.0.1:1/x")
    get_settings.cache_clear()
    r = TestClient(app).get("/screen")
    assert r.status_code == 503
    assert "database" in r.json()["detail"].lower()
