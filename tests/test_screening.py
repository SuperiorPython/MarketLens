"""Screening and risk-flag tests against a real PostgreSQL.

Fiscal years 2021-2023, each 10-K carrying the prior year's comparative.

GOOD  revenue 100 -> 120 -> 150, net income 10 -> 15 -> 24, equity 100 -> 100 -> 140,
      OCF 30, capex 5, debt 50 -> 50 -> 50.
      2023: growth 25%, margin 16%, ROE 24/120 = 20%, debt/equity 50/140, FCF 25.
BAD   revenue 100 -> 90 -> 99, net income 20 -> 18 -> 5, equity 100, OCF 2, capex 8,
      debt 50 -> 50 -> 80.
      2023: growth 10%, margin 18/90 = 20% -> 5/99, FCF -6, debt +60%.
"""
from datetime import date

import pytest

from marketlens.load import refresh_metrics

GOOD = dict(
    revenue=[100, 120, 150], net_income=[10, 15, 24], stockholders_equity=[100, 100, 140],
    operating_cash_flow=[30, 30, 30], capex=[5, 5, 5], long_term_debt=[50, 50, 50],
)
BAD = dict(
    revenue=[100, 90, 99], net_income=[20, 18, 5], stockholders_equity=[100, 100, 100],
    operating_cash_flow=[2, 2, 2], capex=[8, 8, 8], long_term_debt=[50, 50, 80],
)


def add(conn, cik, ticker, series, sic=None):
    if sic:
        conn.execute("INSERT INTO industries VALUES (%s, 'x') ON CONFLICT DO NOTHING", (sic,))
    conn.execute(
        "INSERT INTO companies VALUES (%s, %s, %s, %s)", (cik, ticker, ticker, sic)
    )
    for i, year in enumerate((2021, 2022, 2023)):
        accn = f"a{year}"
        conn.execute(
            "INSERT INTO filings VALUES (%s, %s, '10-K', %s)",
            (cik, accn, date(year + 1, 2, 15)),
        )
        for metric, values in series.items():
            for j in (i - 1, i):  # prior-year comparative, then this year
                if j < 0:
                    continue
                conn.execute(
                    "INSERT INTO fact_values VALUES (%s, %s, %s, NULL, %s, %s, 'x')",
                    (cik, accn, metric, date(2021 + j, 12, 31), values[j]),
                )


@pytest.fixture
def db(conn):
    add(conn, 1, "GOOD", GOOD)
    add(conn, 2, "BAD", BAD)
    return conn


# The sample companies are tiny and their dates fixed, so most tests switch off the
# size and staleness filters; those have their own tests below.
UNFILTERED = "min_revenue => NULL, max_age_months => NULL"


def tickers(conn, args="", params=()):
    refresh_metrics(conn)
    args = f"{args}, {UNFILTERED}" if args else UNFILTERED
    return [r[0] for r in conn.execute(f"SELECT ticker FROM screen({args})", params)]


def test_metrics_for_the_latest_year(db):
    row = db.execute(
        "SELECT revenue_growth, net_margin, roe, debt_to_equity, free_cash_flow"
        " FROM annual_metrics_as_of('infinity') WHERE cik = 1 AND period_end = '2023-12-31'"
    ).fetchone()
    assert [float(v) for v in row] == pytest.approx([0.25, 0.16, 0.20, 50 / 140, 25])


def test_growth_uses_the_restated_comparative_from_the_same_filing(db):
    # The 2023 10-K restates 2022 revenue from 120 to 100: growth is 50%, not 25%.
    db.execute(
        "UPDATE fact_values SET value = 100 WHERE cik = 1 AND accession = 'a2023'"
        " AND metric = 'revenue' AND period_end = '2022-12-31'"
    )
    query = ("SELECT revenue_growth FROM annual_metrics_as_of(%s)"
             " WHERE cik = 1 AND period_end = %s")
    latest = db.execute(query, ("infinity", "2023-12-31")).fetchone()[0]
    assert float(latest) == pytest.approx(0.5)
    before = db.execute(query, ("2023-12-31", "2022-12-31")).fetchone()[0]
    assert float(before) == pytest.approx(0.2)  # what was known then


@pytest.mark.parametrize("args,expected", [
    ("", ["GOOD", "BAD"]),
    ("min_revenue_growth => 0.2", ["GOOD"]),
    ("min_net_margin => 0.1", ["GOOD"]),
    ("min_roe => 0.15", ["GOOD"]),
    ("max_debt_to_equity => 0.5", ["GOOD"]),
    ("positive_fcf => TRUE", ["GOOD"]),
    ("min_growth_years => 2", ["GOOD"]),  # BAD fell in 2022, so its streak is 1
    ("min_growth_years => 1", ["GOOD", "BAD"]),
])
def test_screen_filters(db, args, expected):
    assert tickers(db, args) == expected


def test_screen_as_of_an_earlier_date_sees_the_earlier_year(db):
    rows = db.execute(
        f"SELECT ticker, period_end FROM screen(as_of => '2023-12-31', {UNFILTERED})"
        " ORDER BY ticker"
    ).fetchall()
    assert rows == [("BAD", date(2022, 12, 31)), ("GOOD", date(2022, 12, 31))]


def test_risk_flags(db):
    flags = db.execute(
        "SELECT cik, flag FROM risk_flags_as_of('infinity') ORDER BY cik, flag"
    ).fetchall()
    assert flags == [
        (2, "negative_free_cash_flow"),
        (2, "revenue_up_profit_down"),
        (2, "rising_debt"),
        (2, "shrinking_margin"),
    ]


def test_financial_company_has_no_cash_flow_or_debt_flags(db):
    add(db, 3, "BANK", BAD, sic=6021)
    flags = {r[0] for r in db.execute(
        "SELECT flag FROM risk_flags_as_of('infinity') WHERE cik = 3")}
    assert flags == {"revenue_up_profit_down", "shrinking_margin"}
    assert "BANK" not in tickers(db, "max_debt_to_equity => 100")


def test_negative_equity_blanks_ratios(conn):
    add(conn, 4, "NEG", {**GOOD, "stockholders_equity": [-10, -10, -10]})
    refresh_metrics(conn)
    row = conn.execute(f"SELECT roe, debt_to_equity FROM screen({UNFILTERED})").fetchone()
    assert row == (None, None)


def test_older_years_keep_their_growth(db):
    # The newest filing reporting 2022 (the 2023 10-K) has no 2021 column, so growth
    # for 2022 must come from the 2022 10-K.
    value = db.execute(
        "SELECT revenue_growth FROM annual_metrics_as_of('infinity')"
        " WHERE cik = 1 AND period_end = '2022-12-31'"
    ).fetchone()[0]
    assert float(value) == pytest.approx(0.2)


def millions(*values):
    return {**GOOD, "revenue": [v * 1_000_000 for v in values]}


def screened(conn, args):
    refresh_metrics(conn)
    return [r[0] for r in conn.execute(f"SELECT ticker FROM screen({args}) ORDER BY ticker")]


def test_default_minimum_revenue_applies_to_both_years(conn):
    add(conn, 1, "BIG", millions(20, 40, 50))
    add(conn, 2, "SMALLBASE", millions(1, 2, 50))  # huge growth from a tiny year
    add(conn, 3, "SHRUNK", millions(40, 40, 2))
    add(conn, 4, "EXACT", millions(10, 10, 10))
    as_of = "as_of => '2024-06-30'"
    assert screened(conn, as_of) == ["BIG", "EXACT"]
    assert screened(conn, f"{as_of}, min_revenue => NULL") == [
        "BIG", "EXACT", "SHRUNK", "SMALLBASE"]
    assert screened(conn, f"{as_of}, min_revenue => 45000000") == []


def test_stale_companies_are_measured_from_the_as_of_date(conn):
    add(conn, 1, "BIG", millions(20, 40, 50))  # newest year ended 2023-12-31
    assert screened(conn, "as_of => '2025-06-30'") == ["BIG"]
    assert screened(conn, "as_of => '2025-07-31'") == []
    assert screened(conn, "as_of => '2025-07-31', max_age_months => 24") == ["BIG"]
    assert screened(conn, "as_of => '2030-01-01', max_age_months => NULL") == ["BIG"]


def test_without_as_of_staleness_is_measured_from_today(conn):
    add(conn, 1, "BIG", millions(20, 40, 50))
    months = conn.execute(
        "SELECT (extract(year FROM age(CURRENT_DATE, DATE '2023-12-31')) * 12"
        " + extract(month FROM age(CURRENT_DATE, DATE '2023-12-31')))::int"
    ).fetchone()[0]
    assert screened(conn, f"max_age_months => {months + 2}") == ["BIG"]
    assert screened(conn, f"max_age_months => {months - 2}") == []


def test_current_screen_reads_the_stored_metrics_until_refreshed(db):
    assert tickers(db) == ["GOOD", "BAD"]
    add(db, 9, "NEW", GOOD)
    plain = lambda: [r[0] for r in db.execute(f"SELECT ticker FROM screen({UNFILTERED})")]
    assert "NEW" not in plain()  # the snapshot is older than the new company
    refresh_metrics(db)
    assert "NEW" in plain()


def test_screen_as_of_a_date_ignores_the_stored_metrics(db):
    add(db, 9, "NEW", GOOD)  # not in the snapshot
    rows = db.execute(
        f"SELECT ticker FROM screen(as_of => '2023-12-31', {UNFILTERED})").fetchall()
    assert ("NEW",) in rows


def test_a_year_with_two_nearby_prior_period_ends_gets_one_row(db):
    # A 52/53-week company can tag a stray period end a day from the real one.
    db.execute(
        "INSERT INTO fact_values VALUES (1, 'a2023', 'net_income', NULL, '2023-01-01', 1, 'x')"
    )
    rows = db.execute(
        "SELECT roe FROM annual_metrics_as_of('infinity')"
        " WHERE cik = 1 AND period_end = '2023-12-31'"
    ).fetchall()
    assert len(rows) == 1
    assert float(rows[0][0]) == pytest.approx(0.20)  # average with 2022's equity, not 2023-01-01


def test_roe_beyond_a_thousand_percent_is_blank(conn):
    # equity near zero makes the ratio meaningless: 20 / 0.5 = 4000%
    add(conn, 5, "TINY", {**GOOD, "stockholders_equity": [0.5, 0.5, 0.5]})
    add(conn, 6, "FINE", GOOD)
    refresh_metrics(conn)
    roes = dict(conn.execute(f"SELECT ticker, roe FROM screen({UNFILTERED})"))
    assert roes["TINY"] is None
    assert roes["FINE"] is not None
    assert "TINY" not in tickers(conn, "min_roe => 0")
