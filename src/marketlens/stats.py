"""GET /stats: how much data is loaded, for the home page.

It reads only the metrics snapshot, so it works on a hosted copy without fact_values."""
from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from marketlens.deps import get_db

router = APIRouter()

QUERY = """
SELECT
    (SELECT count(DISTINCT cik) FROM annual_metrics_latest),
    (SELECT count(*) FROM annual_metrics_latest),
    (SELECT count(DISTINCT c.sic) FROM annual_metrics_latest m JOIN companies c USING (cik)),
    (SELECT coalesce(max(facts), 0) FROM dataset_stats),
    (SELECT max(filed) FROM filings)
"""


@router.get("/stats")
def stats(conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        row = conn.execute(QUERY).fetchone()
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedFunction):
        raise HTTPException(503, "The database has no schema yet. Run: python -m marketlens.db.migrate")
    except psycopg.OperationalError:
        raise HTTPException(503, "The database stopped responding. Is it running?")
    companies, company_years, industries, facts, latest = row
    return {
        "companies": companies,
        "company_years": company_years,
        "industries": industries,
        "facts": facts,
        "latest_filing": latest.isoformat() if latest else None,
    }
