-- BEFORE: rolling 8h ozone, daily max, average per city (computed on the fly)
EXPLAIN ANALYZE
WITH r AS (
    SELECT city_id, ts_utc,
           AVG(o3_ugm3) OVER (PARTITION BY city_id ORDER BY ts_utc
                              ROWS BETWEEN 7 PRECEDING AND CURRENT ROW) AS o3_8h
    FROM fact_air_hourly
), d AS (
    SELECT city_id, (ts_utc AT TIME ZONE 'UTC')::date AS day, MAX(o3_8h) AS o3_max8h
    FROM r GROUP BY 1, 2
)
SELECT city_id, ROUND(AVG(o3_max8h), 2) FROM d GROUP BY city_id;

-- FIX: materialized view + index
DROP MATERIALIZED VIEW IF EXISTS mv_o3_max8h;
CREATE MATERIALIZED VIEW mv_o3_max8h AS
WITH r AS (
    SELECT city_id, ts_utc,
           AVG(o3_ugm3) OVER (PARTITION BY city_id ORDER BY ts_utc
                              ROWS BETWEEN 7 PRECEDING AND CURRENT ROW) AS o3_8h
    FROM fact_air_hourly
)
SELECT city_id, (ts_utc AT TIME ZONE 'UTC')::date AS day, MAX(o3_8h) AS o3_max8h
FROM r GROUP BY 1, 2;
CREATE INDEX idx_mv_o3_city_day ON mv_o3_max8h (city_id, day);
ANALYZE mv_o3_max8h;

-- AFTER: same answer from the materialized view
EXPLAIN ANALYZE
SELECT city_id, ROUND(AVG(o3_max8h), 2) FROM mv_o3_max8h GROUP BY city_id;