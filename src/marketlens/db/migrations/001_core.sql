-- Core schema: companies, filings, and every filing's version of every annual figure.
--
-- Nothing is overwritten. A later 10-K that restates a year adds a row, so the
-- database can answer "what was known on this date?".
--
-- Only primary keys and uniqueness constraints are indexed for now. Further indexes
-- come with the benchmarks, so their effect can be measured.

CREATE TABLE industries (
    sic         INTEGER PRIMARY KEY CHECK (sic > 0),
    description TEXT NOT NULL
);

CREATE TABLE companies (
    cik    INTEGER PRIMARY KEY CHECK (cik > 0),
    name   TEXT NOT NULL,
    ticker TEXT UNIQUE,
    sic    INTEGER REFERENCES industries (sic)
);

CREATE TABLE filings (
    cik       INTEGER NOT NULL REFERENCES companies (cik) ON DELETE CASCADE,
    accession TEXT NOT NULL,
    form      TEXT NOT NULL,
    filed     DATE NOT NULL,
    PRIMARY KEY (cik, accession)
);

CREATE TABLE metrics (
    name TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('duration', 'instant')),
    unit TEXT NOT NULL
);

INSERT INTO metrics (name, kind, unit) VALUES
    ('revenue',             'duration', 'USD'),
    ('net_income',          'duration', 'USD'),
    ('operating_income',    'duration', 'USD'),
    ('operating_cash_flow', 'duration', 'USD'),
    ('capex',               'duration', 'USD'),
    ('total_assets',        'instant',  'USD'),
    ('total_liabilities',   'instant',  'USD'),
    ('stockholders_equity', 'instant',  'USD'),
    ('diluted_shares',      'duration', 'shares');

-- One row per (company, metric, period, filing that reported it).
CREATE TABLE fact_values (
    cik          INTEGER NOT NULL,
    accession    TEXT NOT NULL,
    metric       TEXT NOT NULL REFERENCES metrics (name),
    period_start DATE,                -- NULL for balance-sheet (instant) values
    period_end   DATE NOT NULL,
    value        NUMERIC NOT NULL,
    tag          TEXT NOT NULL,       -- the XBRL tag the value came from
    PRIMARY KEY (cik, metric, period_end, accession),
    FOREIGN KEY (cik, accession) REFERENCES filings (cik, accession) ON DELETE CASCADE,
    CHECK (period_start IS NULL OR period_start < period_end)
);

-- What was known on a given date: for each figure, the newest version filed by then.
CREATE FUNCTION facts_as_of(as_of DATE)
RETURNS TABLE (
    cik INTEGER, metric TEXT, period_start DATE, period_end DATE,
    value NUMERIC, tag TEXT, accession TEXT, form TEXT, filed DATE
)
LANGUAGE sql STABLE
AS $$
    SELECT DISTINCT ON (v.cik, v.metric, v.period_end)
           v.cik, v.metric, v.period_start, v.period_end,
           v.value, v.tag, v.accession, f.form, f.filed
    FROM fact_values v
    JOIN filings f ON f.cik = v.cik AND f.accession = v.accession
    WHERE f.filed <= as_of
    ORDER BY v.cik, v.metric, v.period_end, f.filed DESC, v.accession DESC
$$;

-- The newest version of every figure (includes restatements).
CREATE VIEW facts_latest AS
    SELECT * FROM facts_as_of('infinity'::DATE);

-- Each figure as it was first made public.
CREATE VIEW facts_first_reported AS
    SELECT DISTINCT ON (v.cik, v.metric, v.period_end)
           v.cik, v.metric, v.period_start, v.period_end,
           v.value, v.tag, v.accession, f.form, f.filed
    FROM fact_values v
    JOIN filings f ON f.cik = v.cik AND f.accession = v.accession
    ORDER BY v.cik, v.metric, v.period_end, f.filed, v.accession;
