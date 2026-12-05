"""Bulk-loader tests with tiny archives. Database tests are skipped without PostgreSQL.

Archive: CIK 1 loads (with industry and ticker), CIK 2 has no figures, CIK 3 is
corrupt JSON, CIK 4 loads but has no submissions record.
"""
import io
import json
import zipfile

import httpx
import pytest

from marketlens import bulk


def facts(name):
    return {"entityName": name, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2023-01-01", "end": "2023-12-31", "val": 100,
         "accn": "a1", "filed": "2024-02-15", "form": "10-K"}]}}}}}


def write_zip(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, body in members.items():
            z.writestr(name, body if isinstance(body, str) else json.dumps(body))
    return path


@pytest.fixture
def archives(tmp_path):
    return (
        write_zip(tmp_path / "companyfacts.zip", {
            "CIK0000000001.json": facts("One"),
            "CIK0000000002.json": {"entityName": "Empty", "facts": {}},
            "CIK0000000003.json": "{not json",
            "CIK0000000004.json": facts("Four"),
            "readme.txt": "ignored",
        }),
        write_zip(tmp_path / "submissions.zip", {
            "CIK0000000001.json": {"sic": "7372", "sicDescription": "Software",
                                   "tickers": ["one", "ONE-B"]},
        }),
        tmp_path / "failures.log",
    )


def companies(conn):
    return conn.execute("SELECT cik, name, ticker, sic FROM companies ORDER BY cik").fetchall()


def test_loads_good_companies_and_logs_bad_ones(conn, archives):
    counts = bulk.load_archives(conn, *archives)
    assert counts == {"loaded": 2, "no_figures": 1, "failed": 1, "already_loaded": 0}
    assert companies(conn) == [(1, "One", "ONE", 7372), (4, "Four", None, None)]
    assert archives[2].read_text().startswith("CIK0000000003.json: JSONDecodeError")


def test_limit_counts_loaded_companies(conn, archives):
    assert bulk.load_archives(conn, *archives, limit=1)["loaded"] == 1
    assert [c[0] for c in companies(conn)] == [1]


def test_resume_skips_what_is_already_there(conn, archives):
    bulk.load_archives(conn, *archives, limit=1)
    counts = bulk.load_archives(conn, *archives, resume=True)
    assert (counts["loaded"], counts["already_loaded"]) == (1, 1)
    assert [c[0] for c in companies(conn)] == [1, 4]


def test_database_error_for_one_company_is_logged_and_skipped(conn, archives, monkeypatch):
    real = bulk.store_company

    def failing_for_one(c, company, *args):
        if company.cik == 1:
            c.execute("SELECT 1 / 0")
        return real(c, company, *args)

    monkeypatch.setattr(bulk, "store_company", failing_for_one)
    counts = bulk.load_archives(conn, *archives)
    assert (counts["loaded"], counts["failed"]) == (1, 2)


# -- download (no database needed) ----------------------------------------------


def client(body, status=200):
    return httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, content=body)))


def test_download_keeps_only_a_complete_zip(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("a.json", "{}")
    dest = tmp_path / "bulk" / "x.zip"
    bulk.download(client(buffer.getvalue()), "https://sec.test/x.zip", dest, "ua")
    assert zipfile.is_zipfile(dest)


@pytest.mark.parametrize("body,status,error", [
    (b"half a file", 200, RuntimeError),
    (b"blocked", 403, httpx.HTTPStatusError),
])
def test_bad_download_leaves_no_archive(tmp_path, body, status, error):
    dest = tmp_path / "x.zip"
    with pytest.raises(error):
        bulk.download(client(body, status), "https://sec.test/x.zip", dest, "ua")
    assert not dest.exists() and not dest.with_name("x.zip.part").exists()
