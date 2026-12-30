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