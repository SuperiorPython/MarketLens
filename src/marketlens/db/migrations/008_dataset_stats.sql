-- Keep the number of stored facts in a one-row table, refreshed with the metrics
-- snapshot. A copy of the database that omits fact_values (the hosted site, which
-- only serves the snapshot) can then still report how large the full dataset was.
CREATE TABLE dataset_stats (facts BIGINT NOT NULL);

INSERT INTO dataset_stats SELECT count(*) FROM fact_values;

CREATE OR REPLACE FUNCTION refresh_annual_metrics() RETURNS VOID
LANGUAGE sql
AS $$
    TRUNCATE annual_metrics_latest;
    INSERT INTO annual_metrics_latest SELECT * FROM annual_metrics_as_of('infinity');
    TRUNCATE dataset_stats;
    INSERT INTO dataset_stats SELECT count(*) FROM fact_values;
$$;
