"""GET /stats against a real PostgreSQL (skipped when it is not running)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from marketlens.deps import get_db
from marketlens.load import refresh_metrics
from marketlens.main import app


def add_company(conn, cik, ticker, sic, filed):
    conn.execute("INSERT INTO industries VALUES (%s, %s) ON CONFLICT DO NOTHING", (sic, f"Industry {sic}"))
    conn.execute("INSERT INTO companies VALUES (%s, %s, %s, %s)", (cik, f"Company {cik}", ticker, sic))
    conn.execute("INSERT INTO filings VALUES (%s, 'a1', '10-K', %s)", (cik, filed))
    for metric, value in (("revenue", 100), ("net_income", 10)):
        conn.execute(
            "INSERT INTO fact_values VALUES (%s, 'a1', %s, NULL, %s, %s, 'x')",
            (cik, metric, date(2023, 12, 31), value),
        )


@pytest.fixture
def api(conn):
    app.dependency_overrides[get_db] = lambda: conn
    yield TestClient(app), conn
    app.dependency_overrides.clear()


def test_stats_on_an_empty_database(api):
    client, conn = api
    refresh_metrics(conn)
    assert client.get("/stats").json() == {
        "companies": 0, "company_years": 0, "industries": 0, "facts": 0, "latest_filing": None,
    }


def test_stats_count_what_is_loaded(api):
    client, conn = api
    add_company(conn, 1, "AAA", 3571, date(2024, 2, 15))
    add_company(conn, 2, "BBB", 3571, date(2024, 3, 1))
    add_company(conn, 3, "CCC", 7372, date(2024, 1, 10))
    refresh_metrics(conn)
    assert client.get("/stats").json() == {
        "companies": 3, "company_years": 3, "industries": 2, "facts": 6, "latest_filing": "2024-03-01",
    }


def test_stats_work_when_fact_values_is_left_out(api):
    """The hosted copy omits fact_values; the fact count comes from the snapshot."""
    client, conn = api
    add_company(conn, 1, "AAA", 3571, date(2024, 2, 15))
    refresh_metrics(conn)
    conn.execute("TRUNCATE fact_values")
    body = client.get("/stats").json()
    assert body["facts"] == 2
    assert body["companies"] == 1
