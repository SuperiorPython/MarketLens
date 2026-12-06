"""Load every filer from SEC's bulk archives into PostgreSQL.

Usage:
    python -m marketlens.bulk --limit 100   # try it on 100 companies first
    python -m marketlens.bulk --resume      # load the rest, skipping loaded ones
    python -m marketlens.bulk               # (re)load everything

The two archives are downloaded to data/bulk/ once (use --refresh to fetch newer
ones) and read in place: they are never unzipped to disk. Each company is one
transaction. A company that fails is logged and skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path

import httpx
import psycopg

from marketlens.config import get_settings
from marketlens.data.edgar import Company
from marketlens.load import NothingToLoad, refresh_metrics, store_company

BASE_URL = "https://www.sec.gov/Archives/edgar/daily-index"
ARCHIVES = {
    "companyfacts.zip": f"{BASE_URL}/xbrl/companyfacts.zip",
    "submissions.zip": f"{BASE_URL}/bulkdata/submissions.zip",
}
MEMBER_RE = re.compile(r"^CIK(\d{10})\.json$")
PROGRESS_EVERY = 500


def download(http: httpx.Client, url: str, dest: Path, user_agent: str) -> None:
    """Stream to a .part file and rename only once the whole archive has arrived."""
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {dest.name} ...")
    with http.stream("GET", url, headers={"User-Agent": user_agent}) as resp:
        resp.raise_for_status()
        with part.open("wb") as out:
            for chunk in resp.iter_bytes(1 << 20):
                out.write(chunk)
    if not zipfile.is_zipfile(part):
        part.unlink()
        raise RuntimeError(f"{url} did not return a complete zip file")
    os.replace(part, dest)


def industry_and_ticker(
    submissions: zipfile.ZipFile, member: str
) -> tuple[int | None, str | None, str]:
    """(SIC code, SIC description, first ticker or '') for one company."""
    try:
        record = json.loads(submissions.read(member))
    except KeyError:
        return None, None, ""
    try:
        sic = int(record.get("sic") or 0)
    except (TypeError, ValueError):
        sic = 0
    tickers = [t for t in record.get("tickers") or [] if t]
    ticker = tickers[0].upper() if tickers else ""
    return (sic if sic > 0 else None), record.get("sicDescription"), ticker


def load_archives(
    conn: psycopg.Connection,
    facts_zip: Path,
    submissions_zip: Path,
    failure_log: Path,
    limit: int | None = None,
    resume: bool = False,
) -> dict[str, int]:
    counts = {"loaded": 0, "no_figures": 0, "failed": 0, "already_loaded": 0}
    done = (
        {row[0] for row in conn.execute("SELECT cik FROM companies")} if resume else set()
    )
    failure_log.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with (
        zipfile.ZipFile(facts_zip) as facts_archive,
        zipfile.ZipFile(submissions_zip) as submissions,
        failure_log.open("w", encoding="utf-8") as log,
    ):
        for member in sorted(facts_archive.namelist()):
            match = MEMBER_RE.match(member)
            if not match:
                continue
            if limit is not None and counts["loaded"] >= limit:
                break
            cik = int(match.group(1))
            if cik in done:
                counts["already_loaded"] += 1
                continue
            try:
                facts = json.loads(facts_archive.read(member))
                sic, description, ticker = industry_and_ticker(submissions, member)
                company = Company(cik, ticker or None, facts.get("entityName") or f"CIK {cik}")
                store_company(conn, company, facts, sic, description)
            except NothingToLoad:
                counts["no_figures"] += 1
                continue
            except psycopg.OperationalError:
                raise  # the database is gone: every later company would fail too
            except Exception as exc:  # one malformed filer must not end a long load
                counts["failed"] += 1
                log.write(f"{member}: {type(exc).__name__}: {exc}\n")
                log.flush()
                continue
            counts["loaded"] += 1
            if counts["loaded"] % PROGRESS_EVERY == 0:
                minutes = (time.monotonic() - started) / 60
                print(f"  {counts['loaded']} loaded ({minutes:.1f} min)", flush=True)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m marketlens.bulk")
    parser.add_argument("--limit", type=int, help="stop after loading this many companies")
    parser.add_argument("--resume", action="store_true", help="skip companies already loaded")
    parser.add_argument("--refresh", action="store_true", help="download the archives again")
    args = parser.parse_args(argv)

    settings = get_settings()
    folder = settings.cache_dir.parent / "bulk"
    paths = {name: folder / name for name in ARCHIVES}
    missing = [n for n, p in paths.items() if args.refresh or not p.exists()]
    if missing and ("example.com" in settings.sec_user_agent or "unset@" in settings.sec_user_agent):
        print("Set MARKETLENS_SEC_USER_AGENT in .env to your name and email.", file=sys.stderr)
        return 1

    try:
        # Connect first, so a stopped database is reported before a long download.
        with psycopg.connect(settings.database_url, autocommit=True, connect_timeout=5) as conn:
            conn.execute("SELECT 1 FROM companies LIMIT 1")
            with httpx.Client(timeout=60, follow_redirects=True) as http:
                for name in missing:
                    download(http, ARCHIVES[name], paths[name], settings.sec_user_agent)
            failure_log = folder / "load_failures.log"
            counts = load_archives(
                conn, paths["companyfacts.zip"], paths["submissions.zip"],
                failure_log, args.limit, args.resume,
            )
            print("Refreshing stored metrics...", flush=True)
            refresh_metrics(conn)
            conn.execute("ANALYZE")  # fresh planner statistics after a large load
    except KeyboardInterrupt:
        print("\nStopped. Loaded companies are kept; continue with --resume.", file=sys.stderr)
        return 130
    except psycopg.OperationalError as exc:
        print(f"Database error: {exc}", file=sys.stderr)
        print("Is the database running?  docker compose up -d", file=sys.stderr)
        return 1
    except psycopg.errors.UndefinedTable:
        print("Schema is missing. Run:  python -m marketlens.db.migrate", file=sys.stderr)
        return 1
    except (httpx.HTTPError, RuntimeError) as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"Loaded {counts['loaded']}, no annual figures {counts['no_figures']}, "
        f"already loaded {counts['already_loaded']}, failed {counts['failed']}"
    )
    if counts["failed"]:
        print(f"Failures are listed in {failure_log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
