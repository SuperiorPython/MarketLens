-- Blank out meaningless return on equity.
--
-- When average equity is close to zero the ratio explodes (Nutanix showed 37,460%),
-- and such a value would rank first in its industry and pass any minimum-ROE filter.
-- Anything beyond +-1000% is now stored as unknown. Unknown values are already left out
-- of ranks, medians and the min_roe filter. Only the stored snapshot needs refreshing.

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
        -- beyond +-1000% the ratio only reflects near-zero equity: show it as unknown
        CASE WHEN abs(r.roe) <= 10 THEN r.roe END,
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
    -- return on average equity when the prior year is known, else on ending equity
    LEFT JOIN LATERAL (
        SELECT y.net_income / NULLIF(greatest(
            CASE WHEN pe.equity IS NULL THEN y.equity ELSE (y.equity + pe.equity) / 2 END,
            0), 0) AS roe
    ) r ON true
    WHERE y.revenue IS NOT NULL OR y.net_income IS NOT NULL
$$;

SELECT refresh_annual_metrics();
