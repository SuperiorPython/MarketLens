"""Load companies from SEC EDGAR into PostgreSQL.

Usage:  python -m marketlens.load AAPL MSFT NVDA

SEC's company-facts file holds every filing's figures, so a load replaces that
company's filings and values with what the file says now. Rerunning never
duplicates rows, and each company is one transaction: it loads fully or not at all.
Annual (10-K) figures only.
"""
from __future__ import annotations

import sys
from typing import NamedTuple

import psycopg

from marketlens.config import get_settings
from marketlens.data.edgar import (
    Company,
    EdgarClient,
    EdgarConfigError,
    EdgarError,
    clean_ticker,
)
from marketlens.data.fundamentals import extract_annual
from marketlens.deps import get_edgar_client


class NothingToLoad(Exception):
    """The company has no annual figures we can extract."""


class Loaded(NamedTuple):
    filings: int
    values: int


def store_company(
    conn: psycopg.Connection,
    company: Company,
    facts: dict,
    sic: int | None,
    sic_description: str | None,
) -> Loaded:
    filings: dict[str, tuple] = {}
    values: list[tuple] = []
    for metric, series in extract_annual(facts, sic).items():
        for fact in series:
            for v in fact.versions:
                filings[v.accession] = (company.cik, v.accession, v.form, v.filed)
                values.append((
                    company.cik, v.accession, metric,
                    fact.period_start, fact.period_end, v.value, v.tag,
                ))
    if not values:
        # Checked before touching the database, so existing rows are kept.
        raise NothingToLoad("no annual figures found in SEC company facts")

    with conn.transaction(), conn.cursor() as cur:
        if sic is not None:
            cur.execute(
                "INSERT INTO industries (sic, description) VALUES (%s, %s)"
                " ON CONFLICT (sic) DO UPDATE SET description = EXCLUDED.description",
                (sic, sic_description or f"SIC {sic}"),
            )
        # A ticker can move to a different company.
        cur.execute(
            "UPDATE companies SET ticker = NULL WHERE ticker = %s AND cik <> %s",
            (company.ticker, company.cik),
        )
        # COALESCE: a failed industry lookup must not erase one we already have.
        cur.execute(
            "INSERT INTO companies (cik, name, ticker, sic) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (cik) DO UPDATE SET name = EXCLUDED.name,"
            " ticker = EXCLUDED.ticker, sic = COALESCE(EXCLUDED.sic, companies.sic)",
            (company.cik, facts.get("entityName") or company.title, company.ticker, sic),
        )
        cur.execute("DELETE FROM filings WHERE cik = %s", (company.cik,))  # cascades
        cur.executemany(
            "INSERT INTO filings (cik, accession, form, filed) VALUES (%s, %s, %s, %s)",
            list(filings.values()),
        )
        cur.executemany(
            "INSERT INTO fact_values"
            " (cik, accession, metric, period_start, period_end, value, tag)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            values,
        )
    return Loaded(len(filings), len(values))


def refresh_metrics(conn: psycopg.Connection) -> None:
    """Bring the stored metrics that screen() reads up to date with the loaded data."""
    conn.execute("SELECT refresh_annual_metrics()")


def load_ticker(conn: psycopg.Connection, client: EdgarClient, ticker: str) -> Loaded:
    company = client.lookup_company(clean_ticker(ticker))
    facts = client.get_company_facts(company)
    try:
        sic, description = client.get_sic(company)
    except EdgarError:
        sic, description = None, None
    return store_company(conn, company, facts, sic, description)


def load_many(conn: psycopg.Connection, client: EdgarClient, tickers: list[str]) -> int:
    """Load each ticker, carrying on past failures. Returns the number that failed."""
    failed = 0
    for ticker in tickers:
        try:
            result = load_ticker(conn, client, ticker)
        except EdgarConfigError:
            raise  # every company would fail the same way
        except (EdgarError, NothingToLoad, ValueError) as exc:
            print(f"{ticker.upper()}: failed: {exc}", file=sys.stderr)
            failed += 1
            continue
        print(f"{ticker.upper()}: {result.values} values from {result.filings} filings")
    return failed


def main(argv: list[str] | None = None) -> int:
    tickers = sys.argv[1:] if argv is None else argv
    if not tickers:
        print("usage: python -m marketlens.load TICKER [TICKER ...]", file=sys.stderr)
        return 2
    try:
        with psycopg.connect(
            get_settings().database_url, autocommit=True, connect_timeout=5
        ) as conn:
            failed = load_many(conn, get_edgar_client(), tickers)
            refresh_metrics(conn)
            return 1 if failed else 0
    except psycopg.OperationalError as exc:
        print(f"Cannot connect to PostgreSQL: {exc}", file=sys.stderr)
        print("Is the database running?  docker compose up -d", file=sys.stderr)
    except psycopg.errors.UndefinedTable:
        print("Schema is missing. Run:  python -m marketlens.db.migrate", file=sys.stderr)
    except EdgarConfigError as exc:
        print(str(exc), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
