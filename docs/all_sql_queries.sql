CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_step VARCHAR(100) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL CHECK (status IN ('RUNNING','SUCCESS','FAILED')),
    rows_extracted INT,
    rows_loaded INT,
    watermark TEXT,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    check_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id BIGINT REFERENCES etl_run_log(run_id),
    rule_name VARCHAR(150) NOT NULL,
    table_name VARCHAR(100) NOT NULL,
    severity VARCHAR(10) NOT NULL CHECK (severity IN ('ERROR','WARN')),
    passed BOOLEAN NOT NULL,
    failed_rows INT NOT NULL DEFAULT 0,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS dim_city (
    city_id SMALLINT PRIMARY KEY,
    city_name VARCHAR(60) UNIQUE NOT NULL,
    state_name VARCHAR(60) NOT NULL,
    latitude NUMERIC(8,5) NOT NULL,
    longitude NUMERIC(8,5) NOT NULL,
    elevation_m NUMERIC(6,1)
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key DATE PRIMARY KEY,
    year SMALLINT NOT NULL,
    month SMALLINT NOT NULL,
    day_of_year SMALLINT NOT NULL,
    meteorological_season VARCHAR(10) NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_weather_daily (
    city_id SMALLINT REFERENCES dim_city(city_id),
    date_key DATE REFERENCES dim_date(date_key),
    temp_max_c NUMERIC(5,2),
    temp_min_c NUMERIC(5,2),
    temp_mean_c NUMERIC(5,2),
    precipitation_mm NUMERIC(6,2),
    wind_max_kmh NUMERIC(5,1),
    sunshine_hours NUMERIC(5,2),
    PRIMARY KEY (city_id, date_key)
);

CREATE TABLE IF NOT EXISTS fact_air_hourly (
    city_id SMALLINT REFERENCES dim_city(city_id),
    ts_utc TIMESTAMPTZ,
    pm10_ugm3 NUMERIC(7,2),
    pm25_ugm3 NUMERIC(7,2),
    no2_ugm3 NUMERIC(7,2),
    o3_ugm3 NUMERIC(7,2),
    PRIMARY KEY (city_id, ts_utc)
);

CREATE TABLE IF NOT EXISTS fact_air_daily (
    city_id SMALLINT REFERENCES dim_city(city_id),
    date_key DATE REFERENCES dim_date(date_key),
    pm10_mean NUMERIC(7,2),
    pm25_mean NUMERIC(7,2),
    no2_mean NUMERIC(7,2),
    o3_max8h NUMERIC(7,2),
    hours_present SMALLINT NOT NULL,
    PRIMARY KEY (city_id, date_key)
);
-- Q1: per city and year - avg temp, hot/summer/frost days, total rain
SELECT c.city_name, d.year,
       ROUND(AVG(w.temp_mean_c), 2) AS avg_temp_c,
       COUNT(*) FILTER (WHERE w.temp_max_c >= 30) AS hot_days,
       COUNT(*) FILTER (WHERE w.temp_max_c >= 25) AS summer_days,
       COUNT(*) FILTER (WHERE w.temp_min_c < 0)  AS frost_days,
       ROUND(SUM(w.precipitation_mm), 1) AS total_rain_mm
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
GROUP BY c.city_name, d.year
ORDER BY c.city_name, d.year;

-- Q2: 20 hottest days
SELECT c.city_name, w.date_key, w.temp_max_c
FROM fact_weather_daily w JOIN dim_city c USING (city_id)
WHERE w.temp_max_c IS NOT NULL
ORDER BY w.temp_max_c DESC LIMIT 20;

-- Q3: 2015-2019 vs 2020-2025 average temperature per city
SELECT c.city_name,
       ROUND(AVG(w.temp_mean_c) FILTER (WHERE d.year <= 2019), 2) AS avg_2015_19,
       ROUND(AVG(w.temp_mean_c) FILTER (WHERE d.year >= 2020), 2) AS avg_2020_25,
       ROUND(AVG(w.temp_mean_c) FILTER (WHERE d.year >= 2020)
           - AVG(w.temp_mean_c) FILTER (WHERE d.year <= 2019), 2) AS difference_c
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
GROUP BY c.city_name
ORDER BY difference_c DESC;

-- Q4: hot days per summer (all cities together); year with most hot days first
SELECT d.year, COUNT(*) AS hot_days
FROM fact_weather_daily w JOIN dim_date d USING (date_key)
WHERE d.meteorological_season = 'summer' AND w.temp_max_c >= 30
GROUP BY d.year
ORDER BY hot_days DESC;

-- Q5: monthly climate table for Berlin
SELECT d.month,
       ROUND(AVG(w.temp_max_c), 1) AS avg_max_c,
       ROUND(AVG(w.temp_min_c), 1) AS avg_min_c,
       ROUND(SUM(w.precipitation_mm) / COUNT(DISTINCT d.year), 1) AS avg_monthly_rain_mm
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
WHERE c.city_name = 'Berlin'
GROUP BY d.month
ORDER BY d.month;

-- Q6: city with the largest average daily temperature range
SELECT c.city_name, ROUND(AVG(w.temp_max_c - w.temp_min_c), 2) AS avg_daily_range_c
FROM fact_weather_daily w JOIN dim_city c USING (city_id)
GROUP BY c.city_name
ORDER BY avg_daily_range_c DESC;

-- Q7: heatwaves = 3+ consecutive days with temp_max_c >= 30 (gaps and islands)
CREATE OR REPLACE VIEW v_heatwaves AS
WITH hot AS (
    SELECT city_id, date_key, temp_max_c,
           date_key - (ROW_NUMBER() OVER (PARTITION BY city_id ORDER BY date_key))::int AS grp
    FROM fact_weather_daily
    WHERE temp_max_c >= 30
)
SELECT c.city_name, MIN(date_key) AS start_date, MAX(date_key) AS end_date,
       COUNT(*) AS length_days, MAX(temp_max_c) AS peak_temp_c
FROM hot JOIN dim_city c USING (city_id)
GROUP BY c.city_name, hot.city_id, grp
HAVING COUNT(*) >= 3;

SELECT * FROM v_heatwaves ORDER BY city_name, start_date;

-- Q8: longest heatwave per year across all cities, then which cities appear most
WITH longest AS (
    SELECT DISTINCT ON (EXTRACT(year FROM start_date))
           EXTRACT(year FROM start_date)::int AS year, city_name, length_days, peak_temp_c
    FROM v_heatwaves
    ORDER BY EXTRACT(year FROM start_date), length_days DESC, peak_temp_c DESC
)
SELECT * FROM longest ORDER BY year;

WITH longest AS (
    SELECT DISTINCT ON (EXTRACT(year FROM start_date)) city_name
    FROM v_heatwaves
    ORDER BY EXTRACT(year FROM start_date), length_days DESC, peak_temp_c DESC
)
SELECT city_name, COUNT(*) AS years_with_longest_heatwave
FROM longest GROUP BY city_name ORDER BY years_with_longest_heatwave DESC;

-- Q9: warming trend per city (slope of annual mean temperature on year)
-- Note: 11 years is too short for a climate claim. Year-to-year weather
-- variability is large compared with a slow trend, and climate is defined over
-- at least 30 years, so this slope shows only a recent tendency, not a climate trend.
WITH annual AS (
    SELECT w.city_id, d.year, AVG(w.temp_mean_c) AS annual_mean
    FROM fact_weather_daily w JOIN dim_date d USING (date_key)
    GROUP BY w.city_id, d.year
)
SELECT c.city_name,
       ROUND(REGR_SLOPE(a.annual_mean, a.year)::numeric, 4) AS deg_per_year,
       ROUND((REGR_SLOPE(a.annual_mean, a.year) * 10)::numeric, 2) AS deg_per_decade,
       RANK() OVER (ORDER BY REGR_SLOPE(a.annual_mean, a.year) DESC) AS trend_rank
FROM annual a JOIN dim_city c USING (city_id)
GROUP BY c.city_name
ORDER BY trend_rank;
-- Q10: days with daily PM2.5 mean above 15 ug/m3 (WHO guideline), per city and year
SELECT c.city_name, d.year, COUNT(*) AS days_above_15
FROM fact_air_daily a
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
WHERE a.pm25_mean > 15
GROUP BY c.city_name, d.year
ORDER BY c.city_name, d.year;

-- Q11: rolling 8-hour ozone mean, daily maximum (built into fact_air_daily.o3_max8h)
-- Window: AVG(o3_ugm3) OVER (PARTITION BY city_id ORDER BY ts_utc
--         ROWS BETWEEN 7 PRECEDING AND CURRENT ROW); see src/load.py
SELECT c.city_name, ROUND(AVG(a.o3_max8h), 1) AS avg_o3_max8h, MAX(a.o3_max8h) AS peak_o3_max8h
FROM fact_air_daily a JOIN dim_city c USING (city_id)
GROUP BY c.city_name ORDER BY avg_o3_max8h DESC;

-- Q12a: correlation between daily max wind and PM10, per city
SELECT c.city_name, ROUND(CORR(w.wind_max_kmh, a.pm10_mean)::numeric, 3) AS corr_wind_pm10
FROM fact_air_daily a
JOIN fact_weather_daily w USING (city_id, date_key)
JOIN dim_city c USING (city_id)
GROUP BY c.city_name ORDER BY corr_wind_pm10;

-- Q12b: average PM10 on rain days (> 1 mm) vs dry days (<= 1 mm)
SELECT c.city_name,
       ROUND(AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm > 1), 2) AS pm10_rain_days,
       ROUND(AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm <= 1), 2) AS pm10_dry_days
FROM fact_air_daily a
JOIN fact_weather_daily w USING (city_id, date_key)
JOIN dim_city c USING (city_id)
GROUP BY c.city_name ORDER BY c.city_name;

-- Q13: do hot days have more ozone? (max temp >= 30 vs < 25)
SELECT c.city_name,
       ROUND(AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c >= 30), 1) AS o3_hot_days,
       ROUND(AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c < 25), 1)  AS o3_cool_days
FROM fact_air_daily a
JOIN fact_weather_daily w USING (city_id, date_key)
JOIN dim_city c USING (city_id)
GROUP BY c.city_name ORDER BY c.city_name;

-- Q14: combined burden = average of z-scores of hot days and mean PM2.5
-- (same period for all cities: days that have air quality data)
WITH per_city AS (
    SELECT c.city_name,
           COUNT(*) FILTER (WHERE w.temp_max_c >= 30) AS hot_days,
           AVG(a.pm25_mean) AS avg_pm25
    FROM fact_air_daily a
    JOIN fact_weather_daily w USING (city_id, date_key)
    JOIN dim_city c USING (city_id)
    GROUP BY c.city_name
), z AS (
    SELECT city_name, hot_days, ROUND(avg_pm25::numeric, 2) AS avg_pm25,
           (hot_days - AVG(hot_days) OVER ()) / NULLIF(STDDEV_SAMP(hot_days) OVER (), 0) AS z_hot,
           (avg_pm25 - AVG(avg_pm25) OVER ()) / NULLIF(STDDEV_SAMP(avg_pm25) OVER (), 0) AS z_pm25
    FROM per_city
)
SELECT city_name, hot_days, avg_pm25,
       ROUND(((z_hot + z_pm25) / 2)::numeric, 2) AS burden_score,
       RANK() OVER (ORDER BY (z_hot + z_pm25) DESC) AS burden_rank
FROM z ORDER BY burden_rank;

-- Q15: data completeness - % of expected hours present per city and month
SELECT c.city_name, date_trunc('month', a.date_key)::date AS month,
       ROUND(100.0 * SUM(a.hours_present) / (COUNT(*) * 24), 1) AS pct_hours_present
FROM fact_air_daily a JOIN dim_city c USING (city_id)
GROUP BY c.city_name, date_trunc('month', a.date_key)
ORDER BY c.city_name, month;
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
