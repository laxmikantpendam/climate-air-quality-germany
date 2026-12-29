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