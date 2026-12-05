"""Schema tests against a real PostgreSQL. Skipped when none is reachable.

Each test runs in its own throwaway schema, so loaded data is never touched.

Scenario: fiscal 2023 revenue was first reported as 100 (filed 2024-02-15) and
restated to 90 in the next 10-K (filed 2025-02-15).
"""
from datetime import date

import psycopg
import pytest

from marketlens.data.fundamentals import METRICS
from marketlens.db.migrate import migrate


@pytest.fixture
def restated(conn):
    conn.execute("INSERT INTO companies (cik, name, ticker) VALUES (1, 'Acme', 'ACME')")
    conn.execute(
        "INSERT INTO filings VALUES (1, 'a23', '10-K', '2024-02-15'),"
        " (1, 'a24', '10-K', '2025-02-15')"
    )
    for accession, value in (("a23", 100), ("a24", 90)):
        conn.execute(
            "INSERT INTO fact_values VALUES"
            " (1, %s, 'revenue', '2023-01-01', '2023-12-31', %s, 'Revenues')",
            (accession, value),
        )
    return conn


def as_of(conn, day):
    return [r[0] for r in conn.execute("SELECT value FROM facts_as_of(%s)", (day,))]


def test_migrating_twice_applies_nothing_new(conn):
    assert migrate(conn) == []


def test_metrics_table_matches_the_extractor(conn):
    rows = conn.execute("SELECT name, kind, unit FROM metrics").fetchall()
    assert {n: (k, u) for n, k, u in rows} == {
        n: (s.kind, s.unit) for n, s in METRICS.items()
    }


def test_facts_as_of_returns_what_was_known_then(restated):
    assert as_of(restated, date(2024, 2, 14)) == []  # not yet filed
    assert as_of(restated, date(2024, 2, 15)) == [100]  # filing day counts
    assert as_of(restated, date(2025, 2, 14)) == [100]
    assert as_of(restated, date(2025, 2, 15)) == [90]


def test_latest_and_first_reported_views(restated):
    assert restated.execute("SELECT value FROM facts_latest").fetchall() == [(90,)]
    assert restated.execute("SELECT value FROM facts_first_reported").fetchall() == [(100,)]


@pytest.mark.parametrize("statement,error", [
    # the same figure twice from one filing
    ("INSERT INTO fact_values VALUES (1,'a23','revenue','2023-01-01','2023-12-31',5,'x')",
     psycopg.errors.UniqueViolation),
    # unknown filing
    ("INSERT INTO fact_values VALUES (1,'nope','revenue','2023-01-01','2023-12-31',5,'x')",
     psycopg.errors.ForeignKeyViolation),
    # unknown metric
    ("INSERT INTO fact_values VALUES (1,'a23','ebitda','2023-01-01','2023-12-31',5,'x')",
     psycopg.errors.ForeignKeyViolation),
    # period that ends before it starts
    ("INSERT INTO fact_values VALUES (1,'a23','capex','2024-01-01','2023-12-31',5,'x')",
     psycopg.errors.CheckViolation),
])
def test_constraints_reject_bad_rows(restated, statement, error):
    with pytest.raises(error):
        restated.execute(statement)


# -- total debt ------------------------------------------------------------------


def add_debt(conn, sic=None, **values):
    if sic:
        conn.execute("INSERT INTO industries VALUES (%s, 'x')", (sic,))
    conn.execute("INSERT INTO companies (cik, name, sic) VALUES (2, 'Debtor', %s)", (sic,))
    conn.execute("INSERT INTO filings VALUES (2, 'd', '10-K', '2025-02-01')")
    for metric, value in values.items():
        conn.execute(
            "INSERT INTO fact_values VALUES (2, 'd', %s, NULL, '2024-12-31', %s, 'x')",
            (metric, value),
        )
    return [r[0] for r in conn.execute("SELECT total_debt FROM total_debt_latest")]


@pytest.mark.parametrize("values,total", [
    # split balance sheet: noncurrent + current portion + commercial paper
    (dict(long_term_debt=78, long_term_debt_noncurrent=68, long_term_debt_current=10,
          commercial_paper=2), [80]),
    # all-current-debt tag wins over its parts, so nothing is counted twice
    (dict(long_term_debt_noncurrent=18, debt_current=3, long_term_debt_current=1,
          short_term_borrowings=2), [21]),
    # short-term borrowings already include commercial paper
    (dict(long_term_debt_noncurrent=10, short_term_borrowings=5, commercial_paper=4), [15]),
    # only the combined long-term figure: current portion is already inside it
    (dict(long_term_debt=30, long_term_debt_current=5, debt_current=5), [30]),
    # no long-term figure at all: unknown rather than understated
    (dict(commercial_paper=2), []),
])
def test_total_debt_rules(conn, values, total):
    assert add_debt(conn, **values) == total


def test_total_debt_excludes_financial_companies(conn):
    assert add_debt(conn, sic=6021, long_term_debt=100) == []


def test_total_debt_as_of_respects_filing_date(conn):
    add_debt(conn, long_term_debt=30)
    before = conn.execute("SELECT * FROM total_debt_as_of('2025-01-31')").fetchall()
    assert before == []
