-- Industry comparison: how each company's latest year ranks among companies with the
-- same SIC code. Reads the stored current metrics (annual_metrics_latest), so it
-- reflects the last refresh.
--
-- The pool uses the same size and age filters as screen(), with the same meaning for
-- NULL. Ranks are among companies that have a value for that figure; a company without
-- one gets no rank. Industries are 4-digit SIC codes, so some hold only a few companies:
-- industry_summary() leaves out those below min_companies.

CREATE FUNCTION industry_pool(
    min_revenue    NUMERIC DEFAULT 10000000,
    max_age_months INTEGER DEFAULT 18
)
RETURNS TABLE (
    cik INTEGER, ticker TEXT, name TEXT, sic INTEGER, period_end DATE,
    revenue NUMERIC, revenue_growth NUMERIC, net_margin NUMERIC, roe NUMERIC,
    debt_to_equity NUMERIC, free_cash_flow NUMERIC
)
LANGUAGE sql STABLE
AS $$
    SELECT l.cik, c.ticker, c.name, c.sic, l.period_end, l.revenue,
           l.revenue_growth, l.net_margin, l.roe, l.debt_to_equity, l.free_cash_flow
    FROM (
        SELECT DISTINCT ON (m.cik) m.*
        FROM annual_metrics_latest m
        ORDER BY m.cik, m.period_end DESC
    ) l
    JOIN companies c ON c.cik = l.cik
    WHERE c.sic IS NOT NULL
      AND (min_revenue IS NULL
           OR (l.revenue >= min_revenue AND l.prior_revenue >= min_revenue))
      AND (max_age_months IS NULL
           OR l.period_end >= (CURRENT_DATE - make_interval(months => max_age_months))::DATE)
$$;

CREATE FUNCTION industry_summary(
    min_companies  INTEGER DEFAULT 5,
    min_revenue    NUMERIC DEFAULT 10000000,
    max_age_months INTEGER DEFAULT 18
)
RETURNS TABLE (
    sic INTEGER, description TEXT, companies INTEGER,
    median_revenue_growth NUMERIC, median_net_margin NUMERIC, median_roe NUMERIC
)
LANGUAGE sql STABLE
AS $$
    SELECT p.sic, i.description, count(*)::INTEGER,
        (percentile_cont(0.5) WITHIN GROUP (ORDER BY p.revenue_growth))::NUMERIC,
        (percentile_cont(0.5) WITHIN GROUP (ORDER BY p.net_margin))::NUMERIC,
        (percentile_cont(0.5) WITHIN GROUP (ORDER BY p.roe))::NUMERIC
    FROM industry_pool(min_revenue, max_age_months) p
    JOIN industries i ON i.sic = p.sic
    GROUP BY p.sic, i.description
    HAVING count(*) >= min_companies
$$;

CREATE FUNCTION industry_ranking(
    sic_code       INTEGER,
    min_revenue    NUMERIC DEFAULT 10000000,
    max_age_months INTEGER DEFAULT 18
)
RETURNS TABLE (
    cik INTEGER, ticker TEXT, name TEXT, period_end DATE,
    revenue NUMERIC, revenue_growth NUMERIC, net_margin NUMERIC, roe NUMERIC,
    debt_to_equity NUMERIC, free_cash_flow NUMERIC,
    growth_rank INTEGER, growth_peers INTEGER,
    margin_rank INTEGER, margin_peers INTEGER,
    roe_rank INTEGER, roe_peers INTEGER
)
LANGUAGE sql STABLE
AS $$
    SELECT p.cik, p.ticker, p.name, p.period_end, p.revenue,
        p.revenue_growth, p.net_margin, p.roe, p.debt_to_equity, p.free_cash_flow,
        -- partitioning on "has a value" keeps NULLs from taking up ranks
        CASE WHEN p.revenue_growth IS NOT NULL THEN
            (rank() OVER (PARTITION BY p.revenue_growth IS NOT NULL
                          ORDER BY p.revenue_growth DESC))::INTEGER END,
        (count(p.revenue_growth) OVER ())::INTEGER,
        CASE WHEN p.net_margin IS NOT NULL THEN
            (rank() OVER (PARTITION BY p.net_margin IS NOT NULL
                          ORDER BY p.net_margin DESC))::INTEGER END,
        (count(p.net_margin) OVER ())::INTEGER,
        CASE WHEN p.roe IS NOT NULL THEN
            (rank() OVER (PARTITION BY p.roe IS NOT NULL ORDER BY p.roe DESC))::INTEGER END,
        (count(p.roe) OVER ())::INTEGER
    FROM industry_pool(min_revenue, max_age_months) p
    WHERE p.sic = sic_code
$$;
