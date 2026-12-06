# MarketLens

A research tool for US public companies, built on SEC EDGAR filings. It turns a
company's reported financials into rule-based ratings for growth, profitability and
financial health, and shows the numbers and the rule behind each one.

It summarizes reported results. It is not a forecast and not investment advice.

## What works today

- Annual and trailing-twelve-month figures from SEC XBRL company facts
- First-reported and restated values, each with its filing date
- Like-for-like growth, using both years from the same filing
- A company report in the browser (React) backed by a FastAPI service
- A PostgreSQL schema that keeps every filing's version of each figure, with a
  `facts_as_of(date)` function for point-in-time queries
- Debt figures as reported, and total debt derived from them in SQL for
  non-financial companies
- SQL functions for screening and risk flags, each answerable as of a past date
- Loaders that fill that database from SEC data, one by one or in bulk
- `GET /screen`: the screener as an API, read from the database, and a Screener page
  in the web app (the company report still reads SEC directly)
- `GET /industries` and `GET /industries/{sic}`: industry medians and per-company ranks, with an
  Industries page and a link to it from each company report
- Industry charts: a growth-against-margin scatter, a spread strip for each figure, and the
  ranks of any company you pick, all drawn from `GET /industries/{sic}/points`
- An industries heatmap: each industry's median growth, margin and ROE, shaded within its column

## Planned

- A write-up of the query benchmarks

## How revenue is defined

Companies tag revenue in different ways, and the loader merges the common tags. Where
one filing reports both total `Revenues` and revenue from customer contracts, the larger
is used, because the contract figure often leaves out leases, premiums or interest. A total more than 20 times the contract figure is ignored if the
company reports `Revenues` for only that one year, which usually means a tagging error. Banks
need a rule of their own. For banks, lenders and brokers (SIC 6000-6299), where a
filing reports net interest income and noninterest income, revenue is their sum, unless the company reports its own total net of interest
expense. A company whose reported `Revenues` is more than 20 times that sum keeps its own
figure, since the two parts are then only a side business.

Revenue is left blank where none of the supported tags appear, which includes many
investment funds, business lenders and mortgage REITs.

Other known limits: free cash flow is blank for companies that report capital spending
under tags other than the standard `PaymentsToAcquirePropertyPlantAndEquipment` or
`PaymentsToAcquireProductiveAssets` (Veeva and Twilio split it into software and other
items), because using only some of the pieces would overstate it. Return on equity beyond
+-1000%, which only reflects near-zero equity, is shown as blank.

## Run it locally (Windows PowerShell)

Needs Python 3.11 or newer, Node.js and Docker Desktop.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
```

Edit `.env` and set `MARKETLENS_SEC_USER_AGENT` to your name and email. SEC requires
a real contact on every request. Then start the API:

```powershell
uvicorn marketlens.main:app --reload
```

To create the database schema:

```powershell
docker compose up -d --wait
python -m marketlens.db.migrate
```

To load companies into it (annual figures; rerunning replaces a company's rows):

```powershell
python -m marketlens.load AAPL MSFT NVDA GE JPM
```

To load every filer from SEC's bulk archives instead (about 3 GB of downloads into
`data/bulk/`, read without unzipping):

```powershell
python -m marketlens.bulk --limit 100   # trial run
python -m marketlens.bulk --resume      # the rest
```

In a second terminal, start the web app and open http://localhost:5173:

```powershell
cd frontend
npm install
npm run dev
```

## Screening

After loading companies, from `psql`
(`docker compose exec db psql -U marketlens -d marketlens`):

```sql
SELECT ticker, revenue_growth, net_margin, growth_years
FROM screen(min_revenue_growth => 0.05, positive_fcf => TRUE);

SELECT c.ticker, r.flag, r.previous_value, r.current_value
FROM risk_flags_as_of('infinity') r JOIN companies c USING (cik);
```

Pass `as_of => '2023-12-31'` to `screen` to use only what had been filed by then.

By default `screen` leaves out two kinds of company:

- those whose newest fiscal year ended more than 18 months before the `as_of` date (or
  today), which are mostly no longer filing; change it with `max_age_months`
- those with under $10 million of revenue in either year of the growth figure, since
  growth from a tiny base swamps the ranking; change it with `min_revenue`

Pass `NULL` to switch either filter off.
Risk-flag thresholds are rules of thumb and ignore industry norms.

## Screening API

With the API running, `GET /screen` takes the same filters as `screen()`, for example
http://127.0.0.1:8000/docs. Ratios are fractions (0.05 is 5%); `min_revenue=0` or
`max_age_months=0` switches that filter off. Results are the 50 fastest-growing
companies by default (at most 200), with the total number that matched.

`GET /industries` lists SIC industries with their median growth, margin and ROE, and
`GET /industries/{sic}` ranks the companies in one industry on each of those figures.
`GET /industries/{sic}/points` lists every company's growth, margin and ROE in the industry, for charts.
`GET /stats` counts what is loaded (companies, company-years, industries, facts), for the home page.
Industries are 4-digit SIC codes, so some hold only a few companies (the list hides those
under 5). Both read the stored metrics, like the screener.

The API is read-only and has no login or rate limiting, and it needs the database.
Do not expose it to the internet as it is.

## Tests

```powershell
python -m pytest   # database tests are skipped if PostgreSQL is not running
cd frontend
npm test
```
