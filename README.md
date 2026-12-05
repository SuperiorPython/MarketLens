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
- A loader that fills that database from SEC data (the web app does not read from
  it yet)

## Planned

- SQL screening, industry ranking and risk flags
- Bulk loading, indexing and query benchmarks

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

In a second terminal, start the web app and open http://localhost:5173:

```powershell
cd frontend
npm install
npm run dev
```

## Tests

```powershell
python -m pytest   # database tests are skipped if PostgreSQL is not running
cd frontend
npm test
```
