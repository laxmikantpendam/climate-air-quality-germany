"""Data-quality rules. Each rule counts failing rows; results go to dq_results."""
from sqlalchemy import text

from src.load import engine

# (stage, rule_name, table, severity, SQL returning the number of failing rows)
RULES = [
    ("base", "no duplicate keys", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) - COUNT(DISTINCT (city_id, date_key)) FROM fact_weather_daily"),
    ("base", "temp_min <= temp_mean <= temp_max", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily "
     "WHERE temp_min_c > temp_mean_c OR temp_mean_c > temp_max_c"),
    ("base", "temperature between -35 and 45", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily WHERE temp_min_c < -35 OR temp_max_c > 45"),
    ("base", "precipitation not negative", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily WHERE precipitation_mm < 0"),
    ("base", "wind between 0 and 200 km/h", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily WHERE wind_max_kmh < 0 OR wind_max_kmh > 200"),
    ("base", "pollutant values not negative", "fact_air_hourly", "ERROR",
     "SELECT COUNT(*) FROM fact_air_hourly WHERE pm10_ugm3 < 0 OR pm25_ugm3 < 0 "
     "OR no2_ugm3 < 0 OR o3_ugm3 < 0"),
    ("base", "no future dates", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily WHERE date_key > CURRENT_DATE"),
    ("base", "weather dates exist in dim_date", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_weather_daily w "
     "LEFT JOIN dim_date d ON d.date_key = w.date_key WHERE d.date_key IS NULL"),
    ("base", "all 16 cities present for every date", "fact_weather_daily", "ERROR",
     "SELECT COUNT(*) FROM (SELECT date_key FROM fact_weather_daily "
     "GROUP BY date_key HAVING COUNT(DISTINCT city_id) <> 16) x"),
    ("base", "no missing max/min temperature", "fact_weather_daily", "WARN",
     "SELECT COUNT(*) FROM fact_weather_daily "
     "WHERE temp_max_c IS NULL OR temp_min_c IS NULL"),
    ("mart", "hours_present between 1 and 24", "fact_air_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_air_daily WHERE hours_present NOT BETWEEN 1 AND 24"),
    ("mart", "daily mean only if at least 18 hours", "fact_air_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_air_daily WHERE hours_present < 18 "
     "AND (pm10_mean IS NOT NULL OR pm25_mean IS NOT NULL OR no2_mean IS NOT NULL)"),
    ("mart", "air daily dates exist in dim_date", "fact_air_daily", "ERROR",
     "SELECT COUNT(*) FROM fact_air_daily a "
     "LEFT JOIN dim_date d ON d.date_key = a.date_key WHERE d.date_key IS NULL"),
    ("mart", "at least 90% of hours per city and month", "fact_air_daily", "WARN",
     "SELECT COUNT(*) FROM (SELECT city_id, date_trunc('month', date_key) AS m, "
     "SUM(hours_present) AS hp FROM fact_air_daily GROUP BY 1, 2) t "
     "WHERE hp < 0.9 * 24 * EXTRACT(day FROM m + interval '1 month' - interval '1 day')"),
]


def run_checks(stage):
    """Run the rules of one stage; return False if an ERROR rule failed."""
    ok = True
    with engine.begin() as conn:
        run_id = conn.execute(text(
            "INSERT INTO etl_run_log (pipeline_step, status) "
            "VALUES (:n, 'RUNNING') RETURNING run_id"), {"n": f"dq_{stage}"}).scalar()
        for rule_stage, name, table, severity, sql in RULES:
            if rule_stage != stage:
                continue
            failed = conn.execute(text(sql)).scalar() or 0
            passed = failed == 0
            conn.execute(text(
                "INSERT INTO dq_results (run_id, rule_name, table_name, severity, "
                "passed, failed_rows) VALUES (:r, :n, :t, :s, :p, :f)"),
                {"r": run_id, "n": name, "t": table, "s": severity,
                 "p": passed, "f": int(failed)})
            print(f"[{severity}] {name}: {'PASS' if passed else 'FAIL'} ({failed})")
            if not passed and severity == "ERROR":
                ok = False
        conn.execute(text(
            "UPDATE etl_run_log SET finished_at = now(), status = :s WHERE run_id = :i"),
            {"s": "SUCCESS" if ok else "FAILED", "i": run_id})
    return ok