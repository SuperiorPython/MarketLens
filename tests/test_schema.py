"""Schema tests against a real PostgreSQL. Skipped when none is reachable.

Each test runs in its own throwaway schema, so loaded data is never touched.

Scenario: fiscal 2023 revenue was first reported as 100 (filed 2024-02-15) and
restated to 90 in the next 10-K (filed 2025-02-15).
"""
import uuid
from datetime import date

import psycopg
import pytest

from marketlens.config import get_settings
from marketlens.data.fundamentals import METRICS
from marketlens.db.migrate import migrate


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(get_settings().database_url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL is not running (docker compose up -d)")
    schema = f"test_{uuid.uuid4().hex}"
    c.execute(f"CREATE SCHEMA {schema}")
    c.execute(f"SET search_path TO {schema}")
    try:
        migrate(c)
        yield c
    finally:
        c.execute(f"DROP SCHEMA {schema} CASCADE")
        c.close()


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
