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