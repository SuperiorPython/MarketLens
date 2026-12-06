"""GET /industries and GET /industries/{sic}: companies compared within their industry.

Ratios are fractions (0.05 means 5%). `min_revenue` and `max_age_months` work as in
/screen: 0 turns the filter off. Sort choices are looked up in a fixed table, so no
request text ever reaches the SQL.
"""
from __future__ import annotations

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from marketlens.deps import get_db

router = APIRouter()

INDUSTRY_SORTS = {
    "companies": "companies DESC, sic",
    "name": "description, sic",
    "growth": "median_revenue_growth DESC NULLS LAST, sic",
    "margin": "median_net_margin DESC NULLS LAST, sic",
    "roe": "median_roe DESC NULLS LAST, sic",
}
COMPANY_SORTS = {
    "growth": "growth_rank NULLS LAST, cik",
    "margin": "margin_rank NULLS LAST, cik",
    "roe": "roe_rank NULLS LAST, cik",
    "revenue": "revenue DESC NULLS LAST, cik",
}
INDUSTRY_FIELDS = (
    "sic", "description", "companies",
    "median_revenue_growth", "median_net_margin", "median_roe",
)
COMPANY_FIELDS = (
    "cik", "ticker", "name", "period_end", "revenue", "revenue_growth", "net_margin", "roe",
    "debt_to_equity", "free_cash_flow", "growth_rank", "growth_peers", "margin_rank",
    "margin_peers", "roe_rank", "roe_peers",
)
DECIMALS = {
    "median_revenue_growth", "median_net_margin", "median_roe", "revenue", "revenue_growth",
    "net_margin", "roe", "debt_to_equity", "free_cash_flow",
}
POINT_FIELDS = ("cik", "ticker", "name", "revenue_growth", "net_margin", "roe")
MISSING_SCHEMA = (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable)


def _rows(conn: psycopg.Connection, sql: str, params: dict, fields: tuple[str, ...]) -> list[dict]:
    try:
        raw = conn.execute(sql, params).fetchall()
    except MISSING_SCHEMA:
        raise HTTPException(503, "The database has no schema yet. Run: python -m marketlens.db.migrate")
    except psycopg.OperationalError:
        raise HTTPException(503, "The database stopped responding. Is it running?")
    out = []
    for row in raw:
        item = dict(zip(fields, row))
        for key in DECIMALS & item.keys():
            item[key] = None if item[key] is None else float(item[key])
        if "period_end" in item:
            item["period_end"] = item["period_end"].isoformat()
        out.append(item)
    return out


def _description(conn: psycopg.Connection, sic: int) -> str:
    rows = _rows(conn, "SELECT description FROM industries WHERE sic = %(sic)s", {"sic": sic}, ("description",))
    if not rows:
        raise HTTPException(404, f"No industry with SIC code {sic}.")
    return rows[0]["description"]


@router.get("/industries")
def industries(
    sort: Literal["companies", "name", "growth", "margin", "roe"] = "companies",
    min_companies: int = Query(5, ge=1, le=1000),
    min_revenue: float = Query(10_000_000, ge=0, le=1e13),
    max_age_months: int = Query(18, ge=0, le=600),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    sql = (
        "SELECT sic, description, companies, median_revenue_growth, median_net_margin, median_roe"
        " FROM industry_summary(%(min_companies)s::integer, %(min_revenue)s::numeric,"
        " %(max_age_months)s::integer) ORDER BY " + INDUSTRY_SORTS[sort]
    )
    params = {
        "min_companies": min_companies,
        "min_revenue": min_revenue or None,
        "max_age_months": max_age_months or None,
    }
    return {"results": _rows(conn, sql, params, INDUSTRY_FIELDS)}


@router.get("/industries/{sic}")
def industry(
    sic: int = Path(..., ge=1, le=9999),
    sort: Literal["growth", "margin", "roe", "revenue"] = "growth",
    limit: int = Query(100, ge=1, le=500),
    min_revenue: float = Query(10_000_000, ge=0, le=1e13),
    max_age_months: int = Query(18, ge=0, le=600),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    description = _description(conn, sic)
    sql = (
        "SELECT " + ", ".join(COMPANY_FIELDS) + ", count(*) OVER () AS total"
        " FROM industry_ranking(%(sic)s::integer, %(min_revenue)s::numeric,"
        " %(max_age_months)s::integer) ORDER BY " + COMPANY_SORTS[sort] + " LIMIT %(limit)s"
    )
    params = {
        "sic": sic,
        "min_revenue": min_revenue or None,
        "max_age_months": max_age_months or None,
        "limit": limit,
    }
    rows = _rows(conn, sql, params, COMPANY_FIELDS + ("total",))
    total = rows[0].pop("total") if rows else 0
    for row in rows[1:]:
        row.pop("total")
    return {
        "sic": sic,
        "description": description,
        "total": total,
        "limit": limit,
        "results": rows,
    }


@router.get("/industries/{sic}/points")
def industry_points(
    sic: int = Path(..., ge=1, le=9999),
    min_revenue: float = Query(10_000_000, ge=0, le=1e13),
    max_age_months: int = Query(18, ge=0, le=600),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Every company's growth, margin and ROE, for plotting how the industry is spread."""
    description = _description(conn, sic)
    sql = (
        "SELECT " + ", ".join(POINT_FIELDS) + " FROM industry_ranking(%(sic)s::integer,"
        " %(min_revenue)s::numeric, %(max_age_months)s::integer) ORDER BY cik"
    )
    params = {"sic": sic, "min_revenue": min_revenue or None, "max_age_months": max_age_months or None}
    points = _rows(conn, sql, params, POINT_FIELDS)
    return {"sic": sic, "description": description, "total": len(points), "points": points}
