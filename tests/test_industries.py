"""Industry comparison against a real PostgreSQL (skipped when it is not running)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from marketlens.deps import get_db
from marketlens.load import refresh_metrics
from marketlens.main import app

OFF = {"min_revenue": 0, "max_age_months": 0}  # the sample years are old and tiny


def add_company(conn, cik, ticker, sic, revenue, net_income):
    conn.execute("INSERT INTO industries VALUES (%s, %s) ON CONFLICT DO NOTHING", (sic, f"Industry {sic}"))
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
    # Industry 3571: growth 50% / 20% / 5%; margin 20% / 20.8% / 4.8%.
    add_company(conn, 1, "FAST", 3571, (100, 150), (10, 30))
    add_company(conn, 2, "MID", 3571, (100, 120), (10, 25))
    add_company(conn, 3, "SLOW", 3571, (100, 105), (10, 5))
    add_company(conn, 4, "LONE", 7372, (100, 300), (10, 60))  # alone in its industry
    refresh_metrics(conn)
    app.dependency_overrides[get_db] = lambda: conn
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_summary_lists_industries_with_medians(api):
    body = api.get("/industries", params={**OFF, "min_companies": 2}).json()
    assert [r["sic"] for r in body["results"]] == [3571]
    row = body["results"][0]
    assert row["companies"] == 3
    assert row["description"] == "Industry 3571"
    assert row["median_revenue_growth"] == pytest.approx(0.20)
    assert row["median_net_margin"] == pytest.approx(0.20)  # of 20%, 20.8% and 4.8%
    assert row["median_roe"] is None  # no equity figures in the sample


def test_small_industries_are_left_out_until_asked_for(api):
    assert api.get("/industries", params=OFF).json()["results"] == []  # default needs 5
    sics = [r["sic"] for r in api.get("/industries", params={**OFF, "min_companies": 1}).json()["results"]]
    assert sics == [3571, 7372]  # most companies first


def test_ranks_are_within_the_industry(api):
    body = api.get("/industries/3571", params=OFF).json()
    assert body["description"] == "Industry 3571" and body["total"] == 3
    by_ticker = {r["ticker"]: r for r in body["results"]}
    assert [by_ticker[t]["growth_rank"] for t in ("FAST", "MID", "SLOW")] == [1, 2, 3]
    assert [by_ticker[t]["margin_rank"] for t in ("FAST", "MID", "SLOW")] == [2, 1, 3]
    assert by_ticker["FAST"]["growth_peers"] == 3
    assert "LONE" not in by_ticker
    assert by_ticker["FAST"]["roe_rank"] is None and by_ticker["FAST"]["roe_peers"] == 0


def test_companies_can_be_sorted_by_another_figure(api):
    order = lambda sort: [r["ticker"] for r in api.get(
        "/industries/3571", params={**OFF, "sort": sort}).json()["results"]]
    assert order("growth") == ["FAST", "MID", "SLOW"]
    assert order("margin") == ["MID", "FAST", "SLOW"]
    assert order("revenue") == ["FAST", "MID", "SLOW"]


def test_limit_keeps_the_total(api):
    body = api.get("/industries/3571", params={**OFF, "limit": 2}).json()
    assert len(body["results"]) == 2 and body["total"] == 3


def test_default_filters_hide_old_and_small_companies(api):
    body = api.get("/industries/3571").json()
    assert body["results"] == [] and body["total"] == 0


def test_unknown_industry_is_404(api):
    assert api.get("/industries/9999", params=OFF).status_code == 404


@pytest.mark.parametrize("path,params", [
    ("/industries", {"sort": "price"}), ("/industries", {"min_companies": 0}),
    ("/industries/3571", {"sort": "name"}), ("/industries/3571", {"limit": 501}),
    ("/industries/0", {}), ("/industries/abc", {}), ("/industries/3571; DROP", {}),
])
def test_bad_requests_are_rejected(api, path, params):
    assert api.get(path, params=params).status_code in (404, 422)
    assert api.get(path, params=params).status_code != 200


def test_points_list_every_company_with_its_figures(api):
    body = api.get("/industries/3571/points", params=OFF).json()
    assert body["description"] == "Industry 3571" and body["total"] == 3
    by_ticker = {p["ticker"]: p for p in body["points"]}
    assert set(by_ticker) == {"FAST", "MID", "SLOW"}
    assert by_ticker["FAST"]["revenue_growth"] == pytest.approx(0.5)
    assert by_ticker["FAST"]["net_margin"] == pytest.approx(0.2)
    assert by_ticker["FAST"]["roe"] is None
    assert set(by_ticker["FAST"]) == {"cik", "ticker", "name", "revenue_growth", "net_margin", "roe"}


def test_points_follow_the_same_filters_and_404(api):
    assert api.get("/industries/3571/points").json()["points"] == []  # sample years are old and tiny
    assert api.get("/industries/9999/points", params=OFF).status_code == 404
