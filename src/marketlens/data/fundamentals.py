"""Extract annual fundamentals from SEC XBRL company-facts JSON.

Design notes
- Periods are identified by their END date. The SEC `fy`/`fp` fields describe the
  filing, not the period a value covers, so they are not used.
- `value`/`filed` are the figure as FIRST reported and the date it became public.
  Backtests must only use a value on or after its `filed` date (no lookahead).
- `latest_value`/`latest_filed` reflect the most recent filing of the same tag, which
  may include restatements. Use these for display, not for backtests.
- `versions` keeps the value from EVERY filing that reported the period. Each 10-K
  restates prior-year comparatives, so a like-for-like comparison of two years must
  take both values from the same filing (see `AnnualFact.value_in`).
- Several XBRL tags can express one metric (and companies switch tags over time), so
  all candidate tags are merged per period.
- A customer-contract revenue figure often leaves out leases, insurance premiums or
  interest. See `prefer_larger_total`.
- Banks often report no revenue total, only its two parts, and their contract-revenue
  tag covers fee income alone. See `with_bank_revenue`, which only applies to banks,
  lenders and brokers: other companies can report the same two parts for a side business.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import NamedTuple


class MetricSpec(NamedTuple):
    kind: str  # "duration" (income/cash-flow) or "instant" (balance sheet)
    unit: str
    tags: tuple[str, ...]  # candidate us-gaap tags in priority order


CONTRACT_REVENUE_TAGS = (  # revenue from contracts with customers only
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)

# A total this far above contract revenue is trusted only if the company reports
# `Revenues` for another year too; some filings tag a stray number once.
LONE_TOTAL_RATIO = 20

# Not an XBRL tag: marks revenue computed by `with_bank_revenue`.
BANK_REVENUE_TAG = "NetInterestIncomePlusNoninterestIncome"
BANK_REVENUE_PARTS = ("InterestIncomeExpenseNet", "NoninterestIncome")
BANK_TOTAL_TAG = "RevenuesNetOfInterestExpense"  # a bank's own reported total
BANK_SIC_CODES = range(6000, 6300)  # banks, lenders and brokers
# A reported total this many times the two parts means they are a side business.
BANK_SIDE_BUSINESS_RATIO = 20

METRICS: dict[str, MetricSpec] = {
    "revenue": MetricSpec(
        "duration",
        "USD",
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "RegulatedAndUnregulatedOperatingRevenue",  # utilities
            BANK_REVENUE_TAG,
            BANK_TOTAL_TAG,  # banks and brokers
        ),
    ),
    "net_income": MetricSpec("duration", "USD", ("NetIncomeLoss", "ProfitLoss")),
    "operating_income": MetricSpec("duration", "USD", ("OperatingIncomeLoss",)),
    "operating_cash_flow": MetricSpec(
        "duration", "USD", ("NetCashProvidedByUsedInOperatingActivities",)
    ),
    "capex": MetricSpec(
        "duration",
        "USD",
        ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    ),
    "total_assets": MetricSpec("instant", "USD", ("Assets",)),
    "total_liabilities": MetricSpec("instant", "USD", ("Liabilities",)),
    "stockholders_equity": MetricSpec(
        "instant",
        "USD",
        (
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ),
    ),
    # Debt is stored as reported; total debt is derived in SQL (total_debt_as_of).
    "long_term_debt": MetricSpec("instant", "USD", ("LongTermDebt",)),  # incl. current
    "long_term_debt_noncurrent": MetricSpec(
        "instant", "USD", ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
    ),
    "long_term_debt_current": MetricSpec(
        "instant",
        "USD",
        ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"),
    ),
    "debt_current": MetricSpec("instant", "USD", ("DebtCurrent",)),  # all current debt
    "short_term_borrowings": MetricSpec("instant", "USD", ("ShortTermBorrowings",)),
    "commercial_paper": MetricSpec("instant", "USD", ("CommercialPaper",)),
    "diluted_shares": MetricSpec(
        "duration", "shares", ("WeightedAverageNumberOfDilutedSharesOutstanding",)
    ),
}

MIN_ANNUAL_DAYS = 350  # 52/53-week fiscal years are 364 or 371 days
MAX_ANNUAL_DAYS = 380


@dataclass(frozen=True)
class Version:
    """One filing's report of a period's value."""

    accession: str
    filed: date
    value: float
    form: str
    tag: str  # the XBRL tag this filing used


@dataclass(frozen=True)
class AnnualFact:
    metric: str
    period_end: date
    period_start: date | None
    value: float
    filed: date
    form: str
    accession: str
    tag: str
    latest_value: float
    latest_filed: date
    versions: tuple[Version, ...] = ()

    def value_in(self, accession: str) -> float | None:
        """This period's value as reported in a specific filing, if it appears there."""
        for v in self.versions:
            if v.accession == accession:
                return v.value
        return None


@dataclass(frozen=True)
class CoverShares:
    """Shares outstanding from a 10-K cover page (as of a date shortly before filing)."""

    as_of: date
    filed: date
    accession: str
    value: float


def _by_filing_period(concept: dict) -> dict[tuple, dict]:
    """{(start, end, accession): entry} for a concept's complete USD duration entries."""
    return {
        (e["start"], e["end"], e["accn"]): e
        for e in concept.get("units", {}).get("USD", [])
        if all(k in e for k in ("start", "end", "val", "filed", "accn"))
    }


def _annual_ends(entries: dict[tuple, dict]) -> set[str]:
    """Period ends of the year-long entries in a `_by_filing_period` mapping."""
    return {
        end
        for start, end, _ in entries
        if MIN_ANNUAL_DAYS <= (date.fromisoformat(end) - date.fromisoformat(start)).days
        <= MAX_ANNUAL_DAYS
    }


def prefer_larger_total(us_gaap: dict) -> dict:
    """Return `us_gaap` without contract revenue that is only part of the total.

    Where one filing reports both `Revenues` and a contract-revenue figure for a
    period and `Revenues` is larger, the contract figure is dropped. Otherwise the
    usual priority applies: some filings tag a small side item as `Revenues`. A
    `Revenues` figure far larger than contract revenue (`LONE_TOTAL_RATIO`) is also
    ignored when the company has no `Revenues` for any other year.
    """
    total = _by_filing_period(us_gaap.get("Revenues", {}))
    if not total:
        return us_gaap
    established = len(_annual_ends(total)) > 1

    adjusted = dict(us_gaap)
    for tag in CONTRACT_REVENUE_TAGS:
        if tag not in us_gaap:
            continue
        units = us_gaap[tag].get("units", {})
        kept = []
        for e in units.get("USD", []):
            key = (e.get("start"), e.get("end"), e.get("accn"))
            larger = key in total and "val" in e and total[key]["val"] > e["val"]
            if not larger or not (
                established or total[key]["val"] <= LONE_TOTAL_RATIO * e["val"]
            ):
                kept.append(e)
        adjusted[tag] = {**us_gaap[tag], "units": {**units, "USD": kept}}
    return adjusted


def with_bank_revenue(us_gaap: dict) -> dict:
    """Return `us_gaap` with revenue made comparable for banks.

    Where a filing reports both net interest income and noninterest income for a
    period, revenue is their sum, both taken from that filing. The company's own
    `RevenuesNetOfInterestExpense` wins over the sum. For such a period every other
    revenue tag is dropped, because it covers only part of a bank's revenue (or
    counts interest before interest expense). Other companies are unchanged.
    """
    interest, noninterest = (
        _by_filing_period(us_gaap.get(tag, {})) for tag in BANK_REVENUE_PARTS
    )
    total = _by_filing_period(us_gaap.get("Revenues", {}))
    both = {
        k
        for k in interest.keys() & noninterest.keys()
        if k not in total
        or total[k]["val"]
        <= BANK_SIDE_BUSINESS_RATIO * abs(interest[k]["val"] + noninterest[k]["val"])
    }
    if not both:
        return us_gaap

    periods = {(start, end) for start, end, _ in both}
    own_total = _by_filing_period(us_gaap.get(BANK_TOTAL_TAG, {}))
    sums = [
        {**interest[k], "val": interest[k]["val"] + noninterest[k]["val"]}
        for k in sorted(both - own_total.keys())
    ]

    adjusted = dict(us_gaap)
    for tag in METRICS["revenue"].tags:
        if tag == BANK_TOTAL_TAG or tag not in us_gaap:
            continue
        units = us_gaap[tag].get("units", {})
        kept = [
            e for e in units.get("USD", []) if (e.get("start"), e.get("end")) not in periods
        ]
        adjusted[tag] = {**us_gaap[tag], "units": {**units, "USD": kept}}
    adjusted[BANK_REVENUE_TAG] = {"units": {"USD": sums}}
    return adjusted


def _candidates(concept: dict, kind: str, unit: str):
    """Yield raw fact entries from 10-K filings that match the metric kind."""
    for entry in concept.get("units", {}).get(unit, []):
        if not str(entry.get("form", "")).startswith("10-K"):
            continue
        if not all(k in entry for k in ("end", "val", "filed")):
            continue
        start = entry.get("start")
        if kind == "duration":
            if not start:
                continue
            days = (date.fromisoformat(entry["end"]) - date.fromisoformat(start)).days
            if not MIN_ANNUAL_DAYS <= days <= MAX_ANNUAL_DAYS:
                continue
        elif start:
            continue
        yield entry


def us_gaap_facts(company_facts: dict, sic: int | None) -> dict:
    """The us-gaap concepts to extract from, with the revenue rules applied."""
    us_gaap = prefer_larger_total(company_facts.get("facts", {}).get("us-gaap", {}))
    return with_bank_revenue(us_gaap) if sic in BANK_SIC_CODES else us_gaap


def extract_annual(company_facts: dict, sic: int | None = None) -> dict[str, list[AnnualFact]]:
    """Return {metric: [AnnualFact, ...]} sorted by period end. Missing metrics -> []."""
    us_gaap = us_gaap_facts(company_facts, sic)

    # Pass 1: gather candidates per metric as (end, tag_index, tag, entry).
    gathered: dict[str, list[tuple[str, int, str, dict]]] = {}
    for metric, spec in METRICS.items():
        rows = []
        for idx, tag in enumerate(spec.tags):
            for entry in _candidates(us_gaap.get(tag, {}), spec.kind, spec.unit):
                rows.append((entry["end"], idx, tag, entry))
        gathered[metric] = rows

    # Fiscal-year ends come from annual duration facts; balance-sheet (instant)
    # values are only kept at those dates.
    fy_ends = {
        end
        for metric, spec in METRICS.items()
        if spec.kind == "duration"
        for end, _, _, _ in gathered[metric]
    }

    result: dict[str, list[AnnualFact]] = {}
    for metric, spec in METRICS.items():
        by_end: dict[str, list[tuple[int, str, dict]]] = {}
        for end, idx, tag, entry in gathered[metric]:
            if spec.kind == "instant" and fy_ends and end not in fy_ends:
                continue
            by_end.setdefault(end, []).append((idx, tag, entry))

        facts = []
        for end, cands in by_end.items():
            # First reported: earliest filing; ties broken by tag priority.
            idx, tag, first = min(
                cands, key=lambda c: (c[2]["filed"], c[0], c[2].get("accn", ""))
            )
            same_tag = [c[2] for c in cands if c[1] == tag]
            latest = max(same_tag, key=lambda e: e["filed"])

            # One version per filing (best-priority tag within a filing).
            best: dict[str, tuple[int, str, dict]] = {}
            for c_idx, c_tag, entry in cands:
                accn = entry.get("accn")
                if accn and (accn not in best or c_idx < best[accn][0]):
                    best[accn] = (c_idx, c_tag, entry)
            versions = tuple(
                sorted(
                    (
                        Version(
                            a,
                            date.fromisoformat(e["filed"]),
                            float(e["val"]),
                            str(e.get("form", "")),
                            t,
                        )
                        for a, (_, t, e) in best.items()
                    ),
                    key=lambda v: (v.filed, v.accession),
                )
            )

            start = first.get("start")
            facts.append(
                AnnualFact(
                    metric=metric,
                    period_end=date.fromisoformat(end),
                    period_start=date.fromisoformat(start) if start else None,
                    value=float(first["val"]),
                    filed=date.fromisoformat(first["filed"]),
                    form=str(first.get("form", "")),
                    accession=str(first.get("accn", "")),
                    tag=tag,
                    latest_value=float(latest["val"]),
                    latest_filed=date.fromisoformat(latest["filed"]),
                    versions=versions,
                )
            )
        result[metric] = sorted(facts, key=lambda f: f.period_end)
    return result


def recent_periods(annual: dict[str, list[AnnualFact]], years: int) -> set[date]:
    """The most recent `years` distinct fiscal period ends across ALL metrics.

    Windowing across metrics (not per metric) keeps a metric a company stopped
    reporting long ago from returning stale periods.
    """
    ends = sorted({f.period_end for series in annual.values() for f in series})
    return set(ends[-years:])


def extract_cover_shares(
    company_facts: dict, forms: tuple[str, ...] = ("10-K",)
) -> list[CoverShares]:
    """Shares outstanding from cover pages (dei), oldest first. 10-K only by default;
    pass forms=("10-K", "10-Q") to include the more recent quarterly counts.

    Filings with several differing values (e.g. multiple share classes) are skipped
    rather than guessed at.
    """
    concept = (
        company_facts.get("facts", {})
        .get("dei", {})
        .get("EntityCommonStockSharesOutstanding", {})
    )
    by_accession: dict[str, list[dict]] = {}
    for entry in concept.get("units", {}).get("shares", []):
        if not str(entry.get("form", "")).startswith(forms):
            continue
        if not all(k in entry for k in ("end", "val", "filed", "accn")):
            continue
        by_accession.setdefault(entry["accn"], []).append(entry)

    out = []
    for accession, entries in by_accession.items():
        if len({e["val"] for e in entries}) != 1:
            continue
        e = entries[0]
        out.append(
            CoverShares(
                as_of=date.fromisoformat(e["end"]),
                filed=date.fromisoformat(e["filed"]),
                accession=accession,
                value=float(e["val"]),
            )
        )
    return sorted(out, key=lambda c: (c.filed, c.accession))
