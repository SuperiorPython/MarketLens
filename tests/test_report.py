"""Report tests. Scenarios (six fiscal years 2019-2024, each 10-K carrying the prior
year's comparative so like-for-like growth works):

STRONG  revenue +20%/yr, net margin 20%, operating margin 25%, OCF = 1.2x net income,
        capex 5% of revenue, liabilities 0.5x equity.
        -> growth, profitability, financial health all Strong (every signal 1 point,
           except margin trend, flat at 0 change = 0.5 -> profitability 3.5/4 = 88).
WEAK    revenue -2% to -4%/yr, net income sliding to losses, liabilities 4x equity.
        -> growth, profitability, financial health all Weak (score 0).
        Net income growth is unscored (prior-year base negative).
Score arithmetic: points [1, .5, 0, 1] -> mean .625 -> 63 -> Moderate.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from marketlens.analysis.report import (
    Signal,
    rating_for,
    report_from_facts,
    score_signals,
)
from marketlens.data.edgar import Company, EdgarError, TickerNotFound
from marketlens.main import app, get_edgar_client

AS_OF = date(2026, 10, 19)


def dur(vals, fy0=2019):
    rows = []
    for t, v in enumerate(vals):
        y = fy0 + t
        meta = {"filed": f"{y + 1}-02-15", "form": "10-K", "accn": f"a{y}"}
        rows.append({"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v, **meta})
        if t:
            rows.append({"start": f"{y - 1}-01-01", "end": f"{y - 1}-12-31",
                         "val": vals[t - 1], **meta})
    return rows


def inst(vals, fy0=2019):
    rows = []
    for t, v in enumerate(vals):
        y = fy0 + t
        meta = {"filed": f"{y + 1}-02-15", "form": "10-K", "accn": f"a{y}"}
        rows.append({"end": f"{y}-12-31", "val": v, **meta})
        if t:
            rows.append({"end": f"{y - 1}-12-31", "val": vals[t - 1], **meta})
    return rows


def company(revenue, ni, op=None, ocf=None, capex=None, equity=None,
            liabilities=None, cover=1000, diluted=None, fy0=2019):
    gaap = {}
    for tag, vals, fn in (
        ("Revenues", revenue, dur), ("NetIncomeLoss", ni, dur),
        ("OperatingIncomeLoss", op, dur),
        ("NetCashProvidedByUsedInOperatingActivities", ocf, dur),
        ("PaymentsToAcquirePropertyPlantAndEquipment", capex, dur),
        ("StockholdersEquity", equity, inst), ("Liabilities", liabilities, inst),
    ):
        if vals is not None:
            gaap[tag] = {"units": {"USD": fn(vals, fy0)}}
    if diluted is not None:
        gaap["WeightedAverageNumberOfDilutedSharesOutstanding"] = {
            "units": {"shares": dur(diluted, fy0)}}
    facts = {"entityName": "Acme Corp", "facts": {"us-gaap": gaap}}
    if cover is not None:
        facts["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            {"end": f"{fy0 + t + 1}-02-01", "val": cover, "filed": f"{fy0 + t + 1}-02-15",
             "form": "10-K", "accn": f"a{fy0 + t}"} for t in range(len(revenue))]}}}
    return facts


def strong(**kw):
    rev = [100, 120, 144, 173, 207, 249]
    ni = [20, 24, 28.8, 34.6, 41.4, 49.8]
    args = dict(
        revenue=rev, ni=ni, op=[r * 0.25 for r in rev], ocf=[n * 1.2 for n in ni],
        capex=[r * 0.05 for r in rev], equity=[100, 120, 145, 175, 210, 250],
        liabilities=[50, 60, 72.5, 87.5, 105, 125],
    )
    args.update(kw)
    return company(**args)


def weak():
    return company(
        revenue=[100, 98, 95, 93, 90, 86], ni=[5, 3, -2, 1, -4, -6],
        op=[8, 6, 2, 3, -1, -3], ocf=[6, 4, 1, 2, -1, -3], capex=[5] * 6,
        equity=[50, 48, 40, 38, 30, 20], liabilities=[200, 192, 160, 152, 120, 80],
    )


def run(facts, sic=7372):
    return report_from_facts(
        facts, ticker="ACME", cik=1, sic=sic, sic_description="x", as_of=AS_OF,
    )


def sig(report, cat, sid):
    return next(s for s in report["categories"][cat]["signals"] if s["id"] == sid)


# -- scoring arithmetic --------------------------------------------------------


def s(points):
    return Signal("x", "x", 0.0, points, "", "")


def test_score_arithmetic():
    assert score_signals([s(1), s(0.5), s(0), s(1)]) == 63
    assert score_signals([s(1), s(1), s(0)]) == 67
    assert score_signals([s(0.5)] * 3) == 50
    assert score_signals([s(1), s(None), s(None)]) is None  # one scored signal
    assert score_signals([]) is None


def test_rating_cutoffs_and_labels():
    assert rating_for("growth", 67) == "Strong"
    assert rating_for("growth", 66) == "Moderate"
    assert rating_for("growth", 34) == "Moderate"
    assert rating_for("growth", 33) == "Weak"
    assert rating_for("growth", None) == "Unavailable"


# -- scenarios -----------------------------------------------------------------


def test_strong_company():
    r = run(strong())
    cats = r["categories"]
    assert [cats[k]["rating"] for k in ("growth", "profitability", "financial_health")] == ["Strong"] * 3
    assert cats["growth"]["score"] == 100
    assert cats["financial_health"]["score"] == 100
    assert cats["profitability"]["score"] == 88  # 3.5 / 4
    assert sig(r, "growth", "revenue_growth")["value"] == pytest.approx(249 / 207 - 1)
    assert sig(r, "growth", "growth_consistency")["finding"] == "Revenue grew in 5 of the last 5 years."
    assert sig(r, "profitability", "margin_trend")["points"] == 0.5
    assert sig(r, "financial_health", "leverage")["value"] == pytest.approx(0.5)
    assert sig(r, "financial_health", "cash_conversion")["value"] == pytest.approx(1.2)


def test_weak_company():
    r = run(weak())
    cats = r["categories"]
    for k in ("growth", "profitability", "financial_health"):
        assert cats[k]["rating"] == "Weak" and cats[k]["score"] == 0, k
    ng = sig(r, "growth", "net_income_growth")
    assert ng["points"] is None and "not meaningful" in ng["finding"]
    assert sig(r, "financial_health", "leverage")["value"] == pytest.approx(4.0)
    assert sig(r, "financial_health", "earnings_stability")["finding"] == \
        "Net income was positive in 3 of the last 6 years."
    assert not any(x["id"] == "cash_conversion" for x in cats["financial_health"]["signals"])


def test_financial_company_skips_cash_flow_signals():
    r = run(strong(), sic=6021)
    assert r["is_financial"] is True
    ids = [x["id"] for x in r["categories"]["financial_health"]["signals"]]
    assert "leverage" not in ids and "fcf_margin" not in ids and "financial_company" in ids
    assert r["categories"]["financial_health"]["rating"] == "Unavailable"
    assert any("Financial company" in n["text"] for n in r["data_quality"])


def test_summary_text():
    r = run(strong())
    assert "Acme Corp (ACME)" in r["summary"]
    assert "growth strong" in r["summary"]
    # growth and financial health tie at 100, so no "strongest"; profitability (88) is
    # the unique lowest
    assert "Strongest" not in r["summary"]
    assert "Weakest: profitability." in r["summary"]
    assert "not investment advice" in r["summary"]
    assert "not investment advice" in r["method"]["disclaimer"]


# -- key figures -----------------------------------------------------------------


def test_key_figures_come_from_filings():
    k = run(strong())["key_figures"]
    assert k["revenue"] == pytest.approx(249)
    assert k["net_income"] == pytest.approx(49.8)
    assert k["free_cash_flow"] == pytest.approx(49.8 * 1.2 - 249 * 0.05)
    assert k["ttm_through"] is None  # no 10-Q, so these are fiscal-year figures


def test_financial_company_has_no_free_cash_flow_figure():
    assert run(strong(), sic=6021)["key_figures"]["free_cash_flow"] is None


def test_report_has_no_price_based_content():
    r = run(strong())
    assert set(r["categories"]) == {"growth", "profitability", "financial_health"}
    assert not {"close", "market_cap", "pe", "fcf_yield", "price_date"} & set(r["key_figures"])
    assert not any("price" in n["text"].lower() for n in r["data_quality"])


# -- data quality ----------------------------------------------------------------


def dq(report, needle):
    return [n for n in report["data_quality"] if needle in n["text"]]


def test_limited_history_warning():
    r = run(company(revenue=[100, 110, 121], ni=[10, 11, 12.1]))
    (n,) = dq(r, "Limited history")
    assert n["level"] == "warn"


def test_missing_metric_note_and_skipped_signal():
    r = run(strong(capex=None))
    (n,) = dq(r, "Not available in this company's SEC filings")
    assert "capital expenditures" in n["text"]
    assert not any(x["id"] == "fcf_margin" for x in r["categories"]["financial_health"]["signals"])


def test_restatement_note():
    facts = strong()
    facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
        {"start": "2019-01-01", "end": "2019-12-31", "val": 130, "filed": "2026-01-01",
         "form": "10-K", "accn": "late"})
    (n,) = dq(run(facts), "restated")
    assert n["text"].startswith("1 revenue")


def test_sector_unknown_warning():
    (n,) = dq(run(strong(), sic=None), "Sector unknown")
    assert n["level"] == "warn"


def test_warnings_listed_before_info():
    levels = [n["level"] for n in run(strong())["data_quality"]]
    assert levels == sorted(levels, key=lambda lv: 0 if lv == "warn" else 1)


# -- endpoint --------------------------------------------------------------------


class StubEdgar:
    def __init__(self, facts, sic_ok=True):
        self.facts, self.sic_ok = facts, sic_ok

    def lookup_company(self, t):
        if t == "NOPE":
            raise TickerNotFound("nope")
        return Company(cik=1, ticker=t, title="Acme")

    def get_company_facts(self, c):
        return self.facts

    def get_sic(self, c):
        if not self.sic_ok:
            raise EdgarError("down")
        return 7372, "Software"


@pytest.fixture
def use():
    def _use(edgar=None):
        app.dependency_overrides[get_edgar_client] = lambda: edgar or StubEdgar(strong())
        return TestClient(app)

    yield _use
    app.dependency_overrides.clear()


def test_report_endpoint(use):
    body = use().get("/report/acme").json()
    assert body["ticker"] == "ACME" and body["is_financial"] is False
    assert set(body["categories"]) == {"growth", "profitability", "financial_health"}
    assert body["categories"]["growth"]["rating"] == "Strong"
    assert body["key_figures"]["revenue"] == pytest.approx(249)
    assert body["method"]["disclaimer"]


def test_report_endpoint_survives_sic_failure(use):
    r = use(edgar=StubEdgar(strong(), sic_ok=False)).get("/report/acme")
    assert r.status_code == 200
    assert any("Sector unknown" in n["text"] for n in r.json()["data_quality"])


def test_report_endpoint_errors(use):
    client = use()
    assert client.get("/report/NOPE").status_code == 404
    assert client.get("/report/bad$ticker").status_code == 422
    assert client.get("/report/acme?years=0").status_code == 422


def test_summary_calls_no_strongest_or_weakest_on_all_ties():
    r = run(weak())  # growth, profitability, financial health all score 0
    assert "Strongest" not in r["summary"] and "Weakest" not in r["summary"]
    assert "growth weak, profitability weak, financial health weak" in r["summary"]


def test_missing_twelve_month_figure_is_explained():
    facts = strong()
    gaap = facts["facts"]["us-gaap"]
    for tag, rows in (("NetIncomeLoss", (30, 20)),):  # a 10-Q with income but no revenue
        for val, year in zip(rows, (2025, 2024)):
            gaap[tag]["units"]["USD"].append({
                "start": f"{year}-01-01", "end": f"{year}-06-30", "val": val,
                "filed": "2025-08-01", "form": "10-Q", "accn": "q2"})
    r = run(facts)
    assert r["key_figures"]["revenue"] is None
    (n,) = dq(r, "No trailing-twelve-month figure")
    assert "revenue" in n["text"] and "net income" not in n["text"]
