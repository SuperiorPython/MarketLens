-- Debt metrics, and total debt derived from them.
--
-- Companies split debt across tags in different ways, so the reported figures are
-- stored untouched and combined here:
--   * with a noncurrent figure: noncurrent + all current debt. "All current debt" is
--     the DebtCurrent figure if reported, else the current portion of long-term debt
--     plus short-term borrowings (or commercial paper, which those already include).
--   * with only the combined long-term figure (it includes the current portion):
--     that figure plus short-term borrowings or commercial paper.
--   * with neither: no row. Unknown is better than understated.
-- Financial companies (SIC 6000-6411) are left out: their borrowing is not comparable.

INSERT INTO metrics (name, kind, unit) VALUES
    ('long_term_debt',            'instant', 'USD'),
    ('long_term_debt_noncurrent', 'instant', 'USD'),
    ('long_term_debt_current',    'instant', 'USD'),
    ('debt_current',              'instant', 'USD'),
    ('short_term_borrowings',     'instant', 'USD'),
    ('commercial_paper',          'instant', 'USD');

CREATE FUNCTION total_debt_as_of(as_of DATE)
RETURNS TABLE (cik INTEGER, period_end DATE, total_debt NUMERIC)
LANGUAGE sql STABLE
AS $$
    WITH parts AS (
        SELECT f.cik, f.period_end,
            max(f.value) FILTER (WHERE f.metric = 'long_term_debt')            AS combined,
            max(f.value) FILTER (WHERE f.metric = 'long_term_debt_noncurrent') AS noncurrent,
            max(f.value) FILTER (WHERE f.metric = 'long_term_debt_current')    AS lt_current,
            max(f.value) FILTER (WHERE f.metric = 'debt_current')              AS all_current,
            max(f.value) FILTER (WHERE f.metric = 'short_term_borrowings')     AS short_term,
            max(f.value) FILTER (WHERE f.metric = 'commercial_paper')          AS paper
        FROM facts_as_of(as_of) f
        JOIN companies c ON c.cik = f.cik
        WHERE c.sic IS NULL OR c.sic NOT BETWEEN 6000 AND 6411
        GROUP BY f.cik, f.period_end
    )
    SELECT p.cik, p.period_end,
        CASE
            WHEN p.noncurrent IS NOT NULL THEN
                p.noncurrent + COALESCE(
                    p.all_current,
                    COALESCE(p.lt_current, 0) + COALESCE(p.short_term, p.paper, 0))
            ELSE p.combined + COALESCE(p.short_term, p.paper, 0)
        END
    FROM parts p
    WHERE p.noncurrent IS NOT NULL OR p.combined IS NOT NULL
$$;

CREATE VIEW total_debt_latest AS
    SELECT * FROM total_debt_as_of('infinity'::DATE);
