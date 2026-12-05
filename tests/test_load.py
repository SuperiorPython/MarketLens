"""Loader tests against a real PostgreSQL (skipped when none is reachable).

Scenario: fiscal 2023 revenue is first filed as 100 under `Revenues`, then restated
to 90 in the next 10-K/A under the newer contract-revenue tag.
"""
import psycopg
import pytest

from marketlens import load
from marketlens.data.edgar import Company, EdgarConfigError, EdgarError, TickerNotFound
from marketlens.data.fundamentals import Version

NEW_TAG = "RevenueFromContractWithCustomerExcludingAssessedTax"
ACME = Company(cik=1, ticker="ACME", title="Acme")


def entry(val, accn, filed, form="10-K"):
    return {"start": "2023-01-01", "end": "2023-12-31", "val": val,
            "accn": accn, "filed": filed, "form": form}


FACTS = {"entityName": "Acme Corp", "facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [entry(100, "a1", "2024-02-15")]}},
    NEW_TAG: {"units": {"USD": [entry(90, "a2", "2025-02-15", "10-K/A")]}},
}}}


class StubEdgar:
    def __init__(self, sic_error=False, config_error=False):
        self.sic_error, self.config_error = sic_error, config_error

    def lookup_company(self, ticker):
        if self.config_error:
            raise EdgarConfigError("set the user agent")
        if ticker != "ACME":
            raise TickerNotFound(f"not found: {ticker}")
        return ACME

    def get_company_facts(self, company):
        return FACTS

    def get_sic(self, company):
        if self.sic_error:
            raise EdgarError("down")
        return 7372, "Software"


def rows(conn, query):
    return conn.execute(query).fetchall()


def counts(conn):
    return tuple(
        rows(conn, f"SELECT count(*) FROM {t}")[0][0]
        for t in ("companies", "filings", "fact_values")
    )


def test_each_version_keeps_its_own_tag_and_form(conn):
    assert load.load_ticker(conn, StubEdgar(), "acme") == (2, 2)
    assert rows(
        conn,
        "SELECT v.value, v.tag, f.form FROM fact_values v"
        " JOIN filings f USING (cik, accession) ORDER BY f.filed",
    ) == [(100, "Revenues", "10-K"), (90, NEW_TAG, "10-K/A")]
    assert rows(conn, "SELECT name, ticker, sic FROM companies") == [
        ("Acme Corp", "ACME", 7372)
    ]


def test_reloading_does_not_duplicate(conn):
    load.load_ticker(conn, StubEdgar(), "ACME")
    load.load_ticker(conn, StubEdgar(), "ACME")
    assert counts(conn) == (1, 2, 2)


def test_failed_reload_keeps_the_previous_data(conn, monkeypatch):
    load.load_ticker(conn, StubEdgar(), "ACME")
    real = load.extract_annual

    def with_unknown_metric(facts, sic):
        annual = real(facts, sic)
        return {**annual, "not_a_metric": annual["revenue"]}

    monkeypatch.setattr(load, "extract_annual", with_unknown_metric)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        load.load_ticker(conn, StubEdgar(), "ACME")
    assert counts(conn) == (1, 2, 2)


def test_no_figures_leaves_existing_rows(conn):
    load.load_ticker(conn, StubEdgar(), "ACME")
    with pytest.raises(load.NothingToLoad):
        load.store_company(conn, ACME, {"facts": {}}, None, None)
    assert counts(conn) == (1, 2, 2)


def test_failed_industry_lookup_keeps_known_industry(conn):
    load.load_ticker(conn, StubEdgar(), "ACME")
    load.load_ticker(conn, StubEdgar(sic_error=True), "ACME")
    assert rows(conn, "SELECT sic FROM companies") == [(7372,)]


def test_ticker_moves_to_its_new_company(conn):
    load.load_ticker(conn, StubEdgar(), "ACME")
    load.store_company(conn, Company(2, "ACME", "New Acme"), FACTS, None, None)
    assert rows(conn, "SELECT cik, ticker FROM companies ORDER BY cik") == [
        (1, None), (2, "ACME")
    ]


def test_one_bad_ticker_does_not_stop_the_rest(conn, capsys):
    assert load.load_many(conn, StubEdgar(), ["NOPE", "ACME"]) == 1
    assert "NOPE: failed" in capsys.readouterr().err
    assert counts(conn) == (1, 2, 2)


def test_configuration_error_stops_the_run(conn):
    with pytest.raises(EdgarConfigError):
        load.load_many(conn, StubEdgar(config_error=True), ["ACME", "ACME"])


def test_version_records_form_and_tag():
    versions = load.extract_annual(FACTS)["revenue"][0].versions
    assert [(v.form, v.tag) for v in versions] == [("10-K", "Revenues"), ("10-K/A", NEW_TAG)]
    assert isinstance(versions[0], Version)


def test_no_tickers_prints_usage():
    assert load.main([]) == 2
