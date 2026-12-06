from datetime import date
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from marketlens import __version__
from marketlens.config import get_settings, parse_origins
from marketlens.deps import get_edgar_client
from marketlens.industries import router as industries_router
from marketlens.ratelimit import RateLimitMiddleware, client_key
from marketlens.screener import router as screener_router
from marketlens.stats import router as stats_router
from marketlens.data.edgar import (
    EdgarClient,
    EdgarConfigError,
    EdgarError,
    NoFactsError,
    TickerNotFound,
    clean_ticker,
)
from marketlens.analysis.metrics import compute_metrics, is_financial_sic, ttm_summary
from marketlens.analysis.report import report_from_facts
from marketlens.data.ttm import extract_ttm
from marketlens.data.fundamentals import (
    extract_annual,
    extract_cover_shares,
    recent_periods,
)

app = FastAPI(title="MarketLens", version=__version__)
# Added first = innermost. CORS wraps the limiter so a 429 still carries CORS headers
# (otherwise the browser reports it as a network error).
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_origins(get_settings().cors_origins),
    allow_methods=["GET"],
)

app.include_router(screener_router)
app.include_router(industries_router)
app.include_router(stats_router)


def edgar_http_error(exc: EdgarError) -> HTTPException:
    if isinstance(exc, EdgarConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, (TickerNotFound, NoFactsError)):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


def load_company(ticker: str, client: EdgarClient):
    """Validate the ticker, then fetch the SEC company record and facts."""
    try:
        ticker = clean_ticker(ticker)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    try:
        comp = client.lookup_company(ticker)
        facts = client.get_company_facts(comp)
    except EdgarError as exc:
        raise edgar_http_error(exc)
    return ticker, comp, facts


@app.get("/health")
def health(request: Request) -> dict:
    settings = get_settings()
    # "client" is the caller's own address as the rate limiter sees it. After deploying,
    # compare it with your real public IP to check MARKETLENS_TRUSTED_PROXY_HOPS.
    return {
        "status": "ok",
        "version": __version__,
        "env": settings.env,
        "client": client_key(request.scope, settings.trusted_proxy_hops),
    }


@app.get("/companies/{ticker}")
def company(ticker: str, client: EdgarClient = Depends(get_edgar_client)) -> dict:
    ticker, comp, facts = load_company(ticker, client)

    return {
        "cik": comp.cik,
        "ticker": comp.ticker,
        "title": comp.title,
        "entity_name": facts.get("entityName"),
        "concepts_by_taxonomy": {
            tax: len(concepts) for tax, concepts in facts.get("facts", {}).items()
        },
    }


@app.get("/fundamentals/{ticker}")
def fundamentals(
    ticker: str,
    years: int = Query(10, ge=1, le=50),
    client: EdgarClient = Depends(get_edgar_client),
) -> dict:
    ticker, comp, facts = load_company(ticker, client)

    try:
        sic, _ = client.get_sic(comp)
    except EdgarError:
        sic = None  # degrade: revenue falls back to the company's own tags
    annual = extract_annual(facts, sic)
    # Window by the most recent distinct fiscal periods across ALL metrics, so a metric
    # a company stopped reporting years ago (e.g. GE operating income, last filed for
    # 2012) shows as missing instead of returning stale periods.
    window = recent_periods(annual, years)
    metrics = {
        name: [
            {
                "period_end": f.period_end.isoformat(),
                "value": f.value,
                "filed": f.filed.isoformat(),
                "latest_value": f.latest_value,
                "latest_filed": f.latest_filed.isoformat(),
                "tag": f.tag,
                "form": f.form,
                "accession": f.accession,
            }
            for f in series
            if f.period_end in window
        ]
        for name, series in annual.items()
    }
    return {
        "ticker": comp.ticker,
        "cik": comp.cik,
        "entity_name": facts.get("entityName"),
        "metrics": metrics,
        "missing": [name for name, rows in metrics.items() if not rows],
        "cover_shares": [
            {
                "as_of": c.as_of.isoformat(),
                "filed": c.filed.isoformat(),
                "value": c.value,
                "accession": c.accession,
            }
            for c in extract_cover_shares(facts)[-years:]
        ],
    }


ANALYSIS_NOTES = [
    "Growth is like-for-like: both years come from the same filing, so restatements "
    "and spin-offs do not distort it.",
    "Free cash flow = operating cash flow - cash capex; it excludes assets acquired "
    "through finance leases, so it is overstated for lease-heavy companies.",
    "ROE uses average equity when the prior year is available. liabilities_to_equity "
    "is total liabilities over equity (not interest-bearing debt).",
    "Values are as first reported; available_from is the filing date of the 10-K "
    "that published the period's results.",
    "The ttm block sums the last fiscal year and the current year-to-date, minus the "
    "prior-year year-to-date (from the same 10-Q); basis shows 'annual' when no newer "
    "10-Q exists. Metrics missing any component are omitted.",
]


@app.get("/analysis/{ticker}")
def analysis(
    ticker: str,
    years: int = Query(10, ge=1, le=50),
    client: EdgarClient = Depends(get_edgar_client),
) -> dict:
    ticker, comp, facts = load_company(ticker, client)

    try:
        sic, sic_description = client.get_sic(comp)
    except EdgarError:
        sic, sic_description = None, None  # degrade: sector unknown, metrics still shown

    financial = is_financial_sic(sic)
    notes = list(ANALYSIS_NOTES)
    if financial:
        notes.append(
            f"Financial company (SIC {sic}): free cash flow metrics are not shown, "
            "and liabilities_to_equity is not comparable to non-financial companies."
        )
    if sic is None:
        notes.append(
            "Sector unknown (SIC lookup failed): if this is a bank or insurer, "
            "cash-flow metrics will be misleading."
        )

    annual = extract_annual(facts, sic)
    window = recent_periods(annual, years)
    periods = [
        pm.to_dict()
        for pm in compute_metrics(annual, is_financial=financial)
        if pm.period_end in window
    ]
    return {
        "ticker": comp.ticker,
        "cik": comp.cik,
        "entity_name": facts.get("entityName"),
        "sic": sic,
        "sic_description": sic_description,
        "is_financial": financial,
        "notes": notes,
        "ttm": ttm_summary(extract_ttm(facts, annual, sic), financial),
        "periods": periods,
    }


@app.get("/report/{ticker}")
def report(
    ticker: str,
    years: int = Query(10, ge=1, le=50),
    client: EdgarClient = Depends(get_edgar_client),
) -> dict:
    ticker, comp, facts = load_company(ticker, client)

    try:
        sic, sic_description = client.get_sic(comp)
    except EdgarError:
        sic, sic_description = None, None

    return report_from_facts(
        facts,
        ticker=comp.ticker,
        cik=comp.cik,
        sic=sic,
        sic_description=sic_description,
        years=years,
        as_of=date.today(),
    )
