# MarketLens

An SQL-driven research platform for US public companies, built on SEC EDGAR filings.
It turns reported financials into figures you can compare: look up one company, screen
thousands of them, or see where a company sits among its industry peers.

- **Look up** a company for a plain-language report: growth, profitability and financial
  health, with the numbers and the rule behind every rating.
- **Screen** every loaded company by growth, margins, returns, debt and cash flow, at the
  latest report or as things stood on an earlier date.
- **Compare** industries: medians, ranks within an industry, and charts of how each
  industry's companies are spread.

The ranking, screening and statistics are done in PostgreSQL. There is no AI in it, and no
price or valuation data: it summarizes what companies reported. It is not a forecast and
not investment advice.

## What it is built with

| Layer | Choice |
| --- | --- |
| Data | SEC EDGAR XBRL bulk archives (`companyfacts` and `submissions`), read without unzipping |
| Database | PostgreSQL 17, with the analysis written as SQL functions |
| API | Python 3.11+, FastAPI, psycopg 3 |
| Web app | React, TypeScript and Vite, with hand-drawn SVG charts (no chart library) |
| Tooling | Docker Compose for the database, pytest and vitest for tests |

```
SEC bulk archives --> loader (Python) --> PostgreSQL --> FastAPI --> React
                                           |  fact_values: every filing's version of each figure
                                           |  facts_as_of(date), screen(), industry_*()
                                           '- annual_metrics_latest: the stored snapshot
```

## What works today

- Annual and trailing-twelve-month figures from SEC XBRL company facts
- First-reported and restated values, each with its filing date, and `facts_as_of(date)`
  for point-in-time queries
- Like-for-like growth, using both years from the same filing
- A company report in the browser, backed by FastAPI (it still reads SEC directly)
- SQL functions for screening, risk flags, industry summaries and industry ranks
- A resumable bulk loader for SEC's archives, or one-by-one loading by ticker
- A Screener page, an Industries page (a heatmap), and an industry page with a
  growth-against-margin scatter, spread strips and a rank panel
- A dark slate theme with small motion effects that switch off for people who prefer
  reduced motion

## Design decisions

**Point in time.** Every filing's version of every figure is kept, with the date it was
filed. `facts_as_of('2022-06-30')` returns what the world could have known on that date,
so a screen run for a past date does not leak later restatements.

**Like-for-like growth.** Growth compares a year with the prior year as reported in the
*same* filing, so a restatement or a change in accounting does not create fake growth.
Fiscal years of 52 or 53 weeks are matched by the closest prior period end.

**Ranks that mean something.** A rank only counts companies that have the figure, so the
number of peers can differ between growth, margin and ROE. Missing values never take up a
rank. Return on equity beyond +-1000% only reflects near-zero equity and is left blank.

**Charts that do not squash.** Axes cover the 2nd to 98th percentile and always include
zero. A few extreme companies are drawn at the edge, dimmer, instead of flattening
everyone else into a corner.

## How revenue is defined

Companies tag revenue in different ways, and the loader merges the common tags.

- Where one filing reports both total `Revenues` and revenue from customer contracts, the
  larger is used, because the contract figure often leaves out leases, premiums or interest.
- A total more than 20 times the contract figure is ignored if the company reports
  `Revenues` for only that one year, which usually means a tagging error.
- Banks, lenders and brokers (SIC 6000-6299) get their own rule: where a filing reports net
  interest income and noninterest income, revenue is their sum, unless the company reports
  its own total net of interest expense. A company whose reported `Revenues` is more than
  20 times that sum keeps its own figure, since the two parts are then only a side business.

Revenue is left blank where none of the supported tags appear, which includes many
investment funds, business lenders and mortgage REITs.

## Performance

The full screen reads every figure ever filed. On the full SEC load (about 14,000
companies, 2.07 million stored values, a 449 MB database) on a local Docker PostgreSQL 17:

| Query | Time |
| --- | --- |
| `screen()` computing everything live | about 7.5 s |
| `screen()` reading the stored snapshot | about 75 ms |
| `screen(as_of => '2024-06-30')`, computed live | about 6 s |

What I tried:

1. **Profile first.** `EXPLAIN (ANALYZE, BUFFERS)` showed the time was in reading and
   sorting all of `fact_values` to pick each company's figures as of a date (about 2.2 s),
   then joining prior years and debt on top (about 8.4 s for the metrics function alone
   under `EXPLAIN ANALYZE`).
2. **Tuning knobs.** Turning off JIT and raising `work_mem` moved it from about 7.7 s to
   about 6.5 s: worth knowing, not worth shipping.
3. **Indexes.** I did not add any. The plans showed they could not remove the sorts, so
   they would only have cost write time and disk.
4. **Store the answer.** The current ("as of infinity") metrics now live in a plain table,
   `annual_metrics_latest`, rebuilt by `refresh_annual_metrics()` after each load. That is
   a roughly 100x speedup for the screen, the industry pages and the home page.

Why a table and not a materialized view: PostgreSQL 17 runs `CREATE` and `REFRESH
MATERIALIZED VIEW` with a restricted `search_path`, which cannot find the functions the
query uses.

The trade-off is that the snapshot goes stale until it is refreshed. The loaders do that
for you, and screens for a past date still compute live, because there is one snapshot,
not one per date.

## Known limits

- Free cash flow is blank for companies that report capital spending under tags other than
  the standard `PaymentsToAcquirePropertyPlantAndEquipment` or
  `PaymentsToAcquireProductiveAssets` (Veeva and Twilio split it into software and other
  items), because using only some of the pieces would overstate it.
- A few revenue figures are still off: some small lenders' early years are understated,
  and at least one company reports a contract-revenue figure that is far too large.
- A stray period end in a filing can add a year with no revenue and break a growth streak.
- Some companies have no current ticker in SEC's list, so they appear without a link to a
  report.
- The public API has no login or rate limiting. Do not expose it to the internet as it is.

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

Create the database schema:

```powershell
docker compose up -d --wait
python -m marketlens.db.migrate
```

Load some companies (annual figures; rerunning replaces a company's rows):

```powershell
python -m marketlens.load AAPL MSFT NVDA GE JPM
```

Or load every filer from SEC's bulk archives (about 3 GB of downloads into `data/bulk/`):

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

## The API

With the API running, the interactive docs are at http://127.0.0.1:8000/docs. Ratios are
fractions (0.05 is 5%).

| Endpoint | What it returns |
| --- | --- |
| `GET /report/{ticker}` | A company report, read from SEC |
| `GET /screen` | Companies passing filters, fastest-growing first (default 50, at most 200) |
| `GET /industries` | Each industry's company count and median growth, margin and ROE |
| `GET /industries/{sic}` | The companies in one industry, with ranks on each figure |
| `GET /industries/{sic}/points` | Every company's growth, margin and ROE, for charts |
| `GET /stats` | What is loaded, for the home page |

`min_revenue=0` or `max_age_months=0` switches that filter off. Industries are 4-digit SIC
codes, so some hold only a few companies; the industry list hides those under five. All of
the database-backed endpoints read the stored metrics.

## Screening in SQL

From `psql` (`docker compose exec db psql -U marketlens -d marketlens`):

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

Pass `NULL` to switch either filter off. Risk-flag thresholds are rules of thumb and
ignore industry norms.

## Deploying

The public version runs on free tiers: Netlify (web app), Render (API) and Supabase
(a slim database without the raw facts table). Steps are in [docs/DEPLOY.md](docs/DEPLOY.md).

## Tests

```powershell
python -m pytest   # database tests are skipped if PostgreSQL is not running
cd frontend
npm test
```

The database tests run against a real PostgreSQL in a throwaway schema, so the SQL
functions are tested as they run in production.

## Data notes

Figures come from SEC EDGAR, which is public. Respect SEC's fair-access rules: keep a real
contact in `MARKETLENS_SEC_USER_AGENT` and do not hammer the site.

## License

[MIT](LICENSE). The SEC data it reads is public.
