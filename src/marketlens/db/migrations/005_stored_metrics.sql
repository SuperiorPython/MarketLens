-- Stored metrics for the current screen.
--
-- Computing every company's metrics reads and sorts all of fact_values (about 7
-- seconds for the full SEC data), and extra indexes cannot avoid that. So the current
-- ("as of infinity") metrics are kept in a table that screen() reads.
--
-- It is a snapshot: after loading data, refresh it with
--     SELECT refresh_annual_metrics();
-- (the loaders do this). Screens as of a past date are still computed on demand.
--
-- A plain table and function rather than a materialized view: PostgreSQL 17 refreshes
-- those with a restricted search_path, which cannot find the functions this uses.

-- First, one row per company and year: the 003 version could return two rows for a
-- 52/53-week company whose prior year has two nearby period ends.
CREATE OR REPLACE FUNCTION annual_metrics_as_of(as_of DATE)
RETURNS TABLE (
    cik INTEGER, period_end DATE,
    revenue NUMERIC, net_income NUMERIC, free_cash_flow NUMERIC,
    total_debt NUMERIC, prior_total_debt NUMERIC,
    revenue_growth NUMERIC, net_income_growth NUMERIC,
    net_margin NUMERIC, prior_net_margin NUMERIC,
    roe NUMERIC, debt_to_equity NUMERIC,
    prior_revenue NUMERIC, prior_net_income NUMERIC
)
LANGUAGE sql STABLE
AS $$
    WITH known AS MATERIALIZED (
        SELECT f.cik, f.metric, f.period_end, f.value, f.accession
        FROM facts_as_of(as_of) f
    ),
    years AS (
        SELECT k.cik, k.period_end,
            max(k.value)     FILTER (WHERE k.metric = 'revenue')             AS revenue,
            max(k.value)     FILTER (WHERE k.metric = 'net_income')          AS net_income,
            max(k.value)     FILTER (WHERE k.metric = 'operating_cash_flow') AS ocf,
            max(k.value)     FILTER (WHERE k.metric = 'capex')               AS capex,
            max(k.value)     FILTER (WHERE k.metric = 'stockholders_equity') AS equity
        FROM known k
        GROUP BY k.cik, k.period_end
    ),
    -- this year and the year before, both as one filing reported them
    pairs AS MATERIALIZED (
        SELECT DISTINCT ON (v.cik, v.metric, v.period_end)
            v.cik, v.metric, v.period_end, v.value AS this_year, p.value AS year_before
        FROM fact_values v
        JOIN filings f ON f.cik = v.cik AND f.accession = v.accession
        JOIN fact_values p
            ON p.cik = v.cik AND p.accession = v.accession AND p.metric = v.metric
            AND p.period_end BETWEEN v.period_end - 380 AND v.period_end - 350
        WHERE f.filed <= as_of AND v.metric IN ('revenue', 'net_income')
        ORDER BY v.cik, v.metric, v.period_end, f.filed DESC, v.accession DESC
    ),
    debt AS MATERIALIZED (
        SELECT d.cik, d.period_end, d.total_debt FROM total_debt_as_of(as_of) d
    ),
    -- The single closest year before each year. A 52/53-week company can have two
    -- period ends a day apart inside the window; joining both would duplicate rows.
    prior_equity AS MATERIALIZED (
        SELECT DISTINCT ON (y.cik, y.period_end) y.cik, y.period_end, p.equity
        FROM years y
        JOIN years p ON p.cik = y.cik
            AND p.period_end BETWEEN y.period_end - 380 AND y.period_end - 350
        ORDER BY y.cik, y.period_end,
            abs(y.period_end - p.period_end - 365), p.period_end DESC
    ),
    prior_debt AS MATERIALIZED (
        SELECT DISTINCT ON (y.cik, y.period_end) y.cik, y.period_end, p.total_debt
        FROM years y
        JOIN debt p ON p.cik = y.cik
            AND p.period_end BETWEEN y.period_end - 380 AND y.period_end - 350
        ORDER BY y.cik, y.period_end,
            abs(y.period_end - p.period_end - 365), p.period_end DESC
    )
    SELECT
        y.cik, y.period_end,
        y.revenue, y.net_income,
        CASE WHEN c.sic BETWEEN 6000 AND 6411 THEN NULL ELSE y.ocf - y.capex END,
        d.total_debt, pd.total_debt,
        CASE WHEN pr.year_before > 0 THEN pr.this_year / pr.year_before - 1 END,
        CASE WHEN pn.year_before > 0 THEN pn.this_year / pn.year_before - 1 END,
        CASE WHEN y.revenue > 0 THEN y.net_income / y.revenue END,
        CASE WHEN pr.year_before > 0 THEN pn.year_before / pr.year_before END,
        -- average equity when the prior year is known, else ending equity
        y.net_income / NULLIF(greatest(
            CASE WHEN pe.equity IS NULL THEN y.equity ELSE (y.equity + pe.equity) / 2 END,
            0), 0),
        CASE WHEN y.equity > 0 THEN d.total_debt / y.equity END,
        pr.year_before, pn.year_before
    FROM years y
    JOIN companies c ON c.cik = y.cik
    LEFT JOIN pairs pr
        ON pr.cik = y.cik AND pr.period_end = y.period_end AND pr.metric = 'revenue'
    LEFT JOIN pairs pn
        ON pn.cik = y.cik AND pn.period_end = y.period_end AND pn.metric = 'net_income'
    LEFT JOIN debt d ON d.cik = y.cik AND d.period_end = y.period_end
    LEFT JOIN prior_debt pd ON pd.cik = y.cik AND pd.period_end = y.period_end
    LEFT JOIN prior_equity pe ON pe.cik = y.cik AND pe.period_end = y.period_end
    WHERE y.revenue IS NOT NULL OR y.net_income IS NOT NULL
$$;

CREATE TABLE annual_metrics_latest AS
    SELECT * FROM annual_metrics_as_of('infinity') WITH NO DATA;

CREATE UNIQUE INDEX annual_metrics_latest_key ON annual_metrics_latest (cik, period_end);

CREATE FUNCTION refresh_annual_metrics() RETURNS VOID
LANGUAGE sql
AS $$
    TRUNCATE annual_metrics_latest;
    INSERT INTO annual_metrics_latest SELECT * FROM annual_metrics_as_of('infinity');
$$;

SELECT refresh_annual_metrics();

DROP FUNCTION screen(NUMERIC, NUMERIC, NUMERIC, NUMERIC, BOOLEAN, INTEGER, DATE, NUMERIC, INTEGER);

CREATE FUNCTION screen(
    min_revenue_growth NUMERIC DEFAULT NULL,
    min_net_margin     NUMERIC DEFAULT NULL,
    min_roe            NUMERIC DEFAULT NULL,
    max_debt_to_equity NUMERIC DEFAULT NULL,
    positive_fcf       BOOLEAN DEFAULT FALSE,
    min_growth_years   INTEGER DEFAULT NULL,
    as_of              DATE DEFAULT 'infinity',
    min_revenue        NUMERIC DEFAULT 10000000,
    max_age_months     INTEGER DEFAULT 18
)
RETURNS TABLE (
    cik INTEGER, ticker TEXT, name TEXT, period_end DATE,
    revenue_growth NUMERIC, net_margin NUMERIC, roe NUMERIC,
    debt_to_equity NUMERIC, free_cash_flow NUMERIC, growth_years INTEGER
)
LANGUAGE sql STABLE
AS $$
    -- The current screen reads the stored metrics; a past date recomputes them. Only
    -- one branch runs: the other is skipped by its constant condition.
    WITH m AS MATERIALIZED (
        SELECT * FROM annual_metrics_latest WHERE as_of = 'infinity'
        UNION ALL
        SELECT * FROM annual_metrics_as_of(as_of) WHERE as_of <> 'infinity'
    ),
    latest AS (
        SELECT DISTINCT ON (m.cik) m.* FROM m ORDER BY m.cik, m.period_end DESC
    ),
    -- consecutive years of revenue growth, counted back from the newest year
    streak AS (
        SELECT s.cik, count(*) FILTER (WHERE s.breaks = 0)::INTEGER AS growth_years
        FROM (
            SELECT m.cik,
                count(*) FILTER (WHERE m.revenue_growth IS NULL OR m.revenue_growth <= 0)
                    OVER (PARTITION BY m.cik ORDER BY m.period_end DESC) AS breaks
            FROM m
        ) s
        GROUP BY s.cik
    )
    SELECT l.cik, c.ticker, c.name, l.period_end,
        l.revenue_growth, l.net_margin, l.roe, l.debt_to_equity,
        l.free_cash_flow, s.growth_years
    FROM latest l
    JOIN companies c ON c.cik = l.cik
    JOIN streak s ON s.cik = l.cik
    WHERE (min_revenue_growth IS NULL OR l.revenue_growth >= min_revenue_growth)
      AND (min_net_margin IS NULL OR l.net_margin >= min_net_margin)
      AND (min_roe IS NULL OR l.roe >= min_roe)
      AND (max_debt_to_equity IS NULL OR l.debt_to_equity <= max_debt_to_equity)
      AND (NOT positive_fcf OR l.free_cash_flow > 0)
      AND (min_growth_years IS NULL OR s.growth_years >= min_growth_years)
      AND (min_revenue IS NULL
           OR (l.revenue >= min_revenue AND l.prior_revenue >= min_revenue))
      AND (max_age_months IS NULL
           OR l.period_end >=
              (LEAST(as_of, CURRENT_DATE) - make_interval(months => max_age_months))::DATE)
    ORDER BY l.revenue_growth DESC NULLS LAST, l.cik
$$;
