-- Screen filters for stale and very small companies.
--
--   * max_age_months: the newest fiscal year must have ended this recently, counted
--     back from as_of, or from today when no as_of is given. Without it, companies
--     that stopped filing years ago stay in the results.
--   * min_revenue: applies to BOTH years of the growth figure, because growth from a
--     tiny base produces huge percentages. A company with no prior-year revenue to
--     compare against does not pass.
--
-- Pass NULL to either one to switch it off.

DROP FUNCTION screen(NUMERIC, NUMERIC, NUMERIC, NUMERIC, BOOLEAN, INTEGER, DATE);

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
      AND (min_revenue IS NULL
           OR (l.revenue >= min_revenue AND l.prior_revenue >= min_revenue))
      AND (max_age_months IS NULL
           OR l.period_end >=
              (LEAST(as_of, CURRENT_DATE) - make_interval(months => max_age_months))::DATE)
    ORDER BY l.revenue_growth DESC NULLS LAST, l.cik
$$;
