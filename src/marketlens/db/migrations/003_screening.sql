-- Annual metrics, screening and risk flags, all answerable "as of" a date.
--
-- Rules
--   * Growth and margin change are like-for-like: both years come from the same
--     filing (the newest one, by the as-of date, that reported BOTH years). The
--     newest filing for a year alone is often one where it is the oldest column,
--     with no year before it to compare against.
--   * Ratios are NULL when they would mislead: growth from a base <= 0, margin
--     without positive revenue, equity ratios without positive equity.
--   * Free cash flow and debt are NULL for financial companies (SIC 6000-6411).
--   * Risk-flag thresholds are rules of thumb and ignore industry norms.

CREATE FUNCTION annual_metrics_as_of(as_of DATE)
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
    LEFT JOIN debt pd
        ON pd.cik = y.cik
        AND pd.period_end BETWEEN y.period_end - 380 AND y.period_end - 350
    LEFT JOIN years pe
        ON pe.cik = y.cik
        AND pe.period_end BETWEEN y.period_end - 380 AND y.period_end - 350
    WHERE y.revenue IS NOT NULL OR y.net_income IS NOT NULL
$$;

-- Each company's newest fiscal year, filtered. A NULL argument means "no filter";
-- a company whose value is unknown does not pass a filter on it.
CREATE FUNCTION screen(
    min_revenue_growth NUMERIC DEFAULT NULL,
    min_net_margin     NUMERIC DEFAULT NULL,
    min_roe            NUMERIC DEFAULT NULL,
    max_debt_to_equity NUMERIC DEFAULT NULL,
    positive_fcf       BOOLEAN DEFAULT FALSE,
    min_growth_years   INTEGER DEFAULT NULL,
    as_of              DATE DEFAULT 'infinity'
)
RETURNS TABLE (
    cik INTEGER, ticker TEXT, name TEXT, period_end DATE,
    revenue_growth NUMERIC, net_margin NUMERIC, roe NUMERIC,
    debt_to_equity NUMERIC, free_cash_flow NUMERIC, growth_years INTEGER
)
LANGUAGE sql STABLE
AS $$
    WITH m AS MATERIALIZED (
        SELECT * FROM annual_metrics_as_of(as_of)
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
    ORDER BY l.revenue_growth DESC NULLS LAST, l.cik
$$;

-- Warning signs in each company's newest fiscal year.
CREATE FUNCTION risk_flags_as_of(as_of DATE)
RETURNS TABLE (
    cik INTEGER, period_end DATE, flag TEXT,
    previous_value NUMERIC, current_value NUMERIC
)
LANGUAGE sql STABLE
AS $$
    WITH latest AS (
        SELECT DISTINCT ON (m.cik) m.*
        FROM annual_metrics_as_of(as_of) m
        ORDER BY m.cik, m.period_end DESC
    )
    SELECT l.cik, l.period_end, f.flag, f.previous_value, f.current_value
    FROM latest l
    CROSS JOIN LATERAL (VALUES
        -- total debt up more than 10%
        ('rising_debt', l.prior_total_debt, l.total_debt,
            l.prior_total_debt > 0 AND l.total_debt > l.prior_total_debt * 1.10),
        -- net margin down more than 2 percentage points
        ('shrinking_margin', l.prior_net_margin, l.net_margin,
            l.net_margin < l.prior_net_margin - 0.02),
        ('negative_free_cash_flow', NULL::NUMERIC, l.free_cash_flow,
            l.free_cash_flow < 0),
        -- values are net income: it fell while revenue rose
        ('revenue_up_profit_down', l.prior_net_income, l.net_income,
            l.revenue > l.prior_revenue AND l.net_income < l.prior_net_income)
    ) AS f (flag, previous_value, current_value, raised)
    WHERE f.raised
$$;
