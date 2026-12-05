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

## Planned

- PostgreSQL schema and loader
- SQL screening, industry ranking and risk flags
- Bulk loading, indexing and query benchmarks

## Run it locally (Windows PowerShell)

Needs Python 3.11 or newer and Node.js.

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

In a second terminal, start the web app and open http://localhost:5173:

```powershell
cd frontend
npm install
npm run dev
```

## Tests

```powershell
python -m pytest
cd frontend
npm test
```
