"""GET /screen: the screening SQL function behind a small, validated HTTP API.

Ratios are fractions (0.05 means 5%). For `min_revenue` and `max_age_months`, 0 turns the
filter off. Every value is bound as a query parameter, never put into the SQL text.
"""
from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from marketlens.deps import get_db

router = APIRouter()

MAX_LIMIT = 200

QUERY = """
SELECT cik, ticker, name, period_end, revenue_growth, net_margin, roe,
       debt_to_equity, free_cash_flow, growth_years, count(*) OVER () AS total
FROM screen(
    min_revenue_growth => %(min_revenue_growth)s::numeric,
    min_net_margin     => %(min_net_margin)s::numeric,
    min_roe            => %(min_roe)s::numeric,
    max_debt_to_equity => %(max_debt_to_equity)s::numeric,
    positive_fcf       => %(positive_fcf)s::boolean,
    min_growth_years   => %(min_growth_years)s::integer,
    min_revenue        => %(min_revenue)s::numeric,
    max_age_months     => %(max_age_months)s::integer
)
LIMIT %(limit)s
"""

FIELDS = (
    "cik", "ticker", "name", "period_end", "revenue_growth", "net_margin", "roe",
    "debt_to_equity", "free_cash_flow", "growth_years",
)


def _number(value):
    return None if value is None else float(value)


@router.get("/screen")
def screen(
    min_revenue_growth: float | None = Query(None, ge=-1, le=1000),
    min_net_margin: float | None = Query(None, ge=-10, le=1),
    min_roe: float | None = Query(None, ge=-10, le=100),
    max_debt_to_equity: float | None = Query(None, ge=0, le=1000),
    positive_fcf: bool = False,
    min_growth_years: int | None = Query(None, ge=1, le=50),
    min_revenue: float = Query(10_000_000, ge=0, le=1e13),
    max_age_months: int = Query(18, ge=0, le=600),
    limit: int = Query(50, ge=1, le=MAX_LIMIT),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    params = {
        "min_revenue_growth": min_revenue_growth,
        "min_net_margin": min_net_margin,
        "min_roe": min_roe,
        "max_debt_to_equity": max_debt_to_equity,
        "positive_fcf": positive_fcf,
        "min_growth_years": min_growth_years,
        "min_revenue": min_revenue or None,
        "max_age_months": max_age_months or None,
        "limit": limit,
    }
    try:
        rows = conn.execute(QUERY, params).fetchall()
    except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
        raise HTTPException(503, "The database has no schema yet. Run: python -m marketlens.db.migrate")
    except psycopg.OperationalError:
        raise HTTPException(503, "The database stopped responding. Is it running?")

    results = []
    for row in rows:
        item = dict(zip(FIELDS, row[:-1]))
        item["period_end"] = item["period_end"].isoformat()
        for key in ("revenue_growth", "net_margin", "roe", "debt_to_equity", "free_cash_flow"):
            item[key] = _number(item[key])
        results.append(item)
    return {"total": rows[0][-1] if rows else 0, "limit": limit, "results": results}
