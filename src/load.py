"""Load raw Open-Meteo JSON files into PostgreSQL (idempotent upserts)."""
import json
import os

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from src.extract import CITIES, RAW_DIR

load_dotenv()
engine = create_engine(os.environ["DATABASE_URL"])
CITY_ID = {c[0]: i for i, c in enumerate(CITIES, start=1)}


def upsert(df, table, key_cols):
    """Load a DataFrame into `table` via a staging table + ON CONFLICT."""
    # Overlapping raw files (full + incremental) can repeat a key in one batch
    df = df.drop_duplicates(subset=key_cols, keep="last")
    stage = f"stg_{table}"
    df.to_sql(stage, engine, if_exists="replace", index=False,
              method="multi", chunksize=5000)
    cols = list(df.columns)
    updates = [c for c in cols if c not in key_cols]
    action = ("DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in updates)
              if updates else "DO NOTHING")
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) "
           f"SELECT {', '.join(cols)} FROM {stage} "
           f"ON CONFLICT ({', '.join(key_cols)}) {action}")
    with engine.begin() as conn:
        conn.execute(text(sql))
        conn.execute(text(f"DROP TABLE {stage}"))


def run_step(name, func):
    """Run one step and record it in etl_run_log."""
    with engine.begin() as conn:
        run_id = conn.execute(text(
            "INSERT INTO etl_run_log (pipeline_step, status) "
            "VALUES (:n, 'RUNNING') RETURNING run_id"), {"n": name}).scalar()
    try:
        rows = func()
        status, error = "SUCCESS", None
    except Exception as exc:
        rows, status, error = None, "FAILED", str(exc)[:500]
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE etl_run_log SET finished_at = now(), status = :s, "
            "rows_loaded = :r, error_message = :e WHERE run_id = :i"),
            {"s": status, "r": rows, "e": error, "i": run_id})
    print(f"{name}: {status}, rows={rows}", error or "")
    if status == "FAILED":
        raise RuntimeError(error)


def load_dim_city():
    """Load the 16 cities (coordinates from the config, elevation from the API)."""
    rows = []
    for name, state, lat, lon in CITIES:
        first = json.loads((RAW_DIR / f"weather_{name}_2015.json")
                           .read_text(encoding="utf-8"))
        rows.append((CITY_ID[name], name, state, lat, lon, first.get("elevation")))
    df = pd.DataFrame(rows, columns=["city_id", "city_name", "state_name",
                                     "latitude", "longitude", "elevation_m"])
    upsert(df, "dim_city", ["city_id"])
    return len(df)


def load_dim_date():
    """Load one row per calendar day from 2015 to 2025 with the meteorological season."""
    d = pd.DataFrame({"date_key": pd.date_range("2015-01-01", "2025-12-31")})
    d["year"] = d.date_key.dt.year
    d["month"] = d.date_key.dt.month
    d["day_of_year"] = d.date_key.dt.day_of_year
    season = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring",
              5: "spring", 6: "summer", 7: "summer", 8: "summer",
              9: "autumn", 10: "autumn", 11: "autumn"}
    d["meteorological_season"] = d.month.map(season)
    d["date_key"] = d.date_key.dt.date
    upsert(d, "dim_date", ["date_key"])
    return len(d)


def load_weather(pattern="weather_*.json"):
    """Flatten raw daily weather files and upsert them (sunshine seconds -> hours)."""
    frames = []
    for path in sorted(RAW_DIR.glob(pattern)):
        city = path.stem.split("_")[1]
        daily = json.loads(path.read_text(encoding="utf-8"))["daily"]
        df = pd.DataFrame(daily)
        out = pd.DataFrame({
            "city_id": CITY_ID[city],
            "date_key": pd.to_datetime(df["time"]).dt.date,
            "temp_max_c": df["temperature_2m_max"],
            "temp_min_c": df["temperature_2m_min"],
            "temp_mean_c": df["temperature_2m_mean"],
            "precipitation_mm": df["precipitation_sum"],
            "wind_max_kmh": df["wind_speed_10m_max"],
            "sunshine_hours": df["sunshine_duration"] / 3600,
        })
        frames.append(out)
    all_df = pd.concat(frames, ignore_index=True)
    upsert(all_df, "fact_weather_daily", ["city_id", "date_key"])
    return len(all_df)


def load_air_hourly(pattern="air_*.json"):
    """Flatten raw hourly air-quality files and upsert them (timestamps in UTC)."""
    frames = []
    for path in sorted(RAW_DIR.glob(pattern)):
        city = path.stem.split("_")[1]
        hourly = json.loads(path.read_text(encoding="utf-8"))["hourly"]
        df = pd.DataFrame(hourly)
        out = pd.DataFrame({
            "city_id": CITY_ID[city],
            "ts_utc": pd.to_datetime(df["time"], utc=True),
            "pm10_ugm3": df["pm10"],
            "pm25_ugm3": df["pm2_5"],
            "no2_ugm3": df["nitrogen_dioxide"],
            "o3_ugm3": df["ozone"],
        })
        frames.append(out)
    all_df = pd.concat(frames, ignore_index=True)
    upsert(all_df, "fact_air_hourly", ["city_id", "ts_utc"])
    return len(all_df)


AIR_DAILY_SQL = """
INSERT INTO fact_air_daily
    (city_id, date_key, pm10_mean, pm25_mean, no2_mean, o3_max8h, hours_present)
WITH h AS (
    SELECT city_id, ts_utc, pm10_ugm3, pm25_ugm3, no2_ugm3, o3_ugm3,
           AVG(o3_ugm3) OVER (PARTITION BY city_id ORDER BY ts_utc
                              ROWS BETWEEN 7 PRECEDING AND CURRENT ROW) AS o3_8h
    FROM fact_air_hourly
)
SELECT city_id, (ts_utc AT TIME ZONE 'UTC')::date,
       CASE WHEN COUNT(pm10_ugm3) >= 18 THEN ROUND(AVG(pm10_ugm3), 2) END,
       CASE WHEN COUNT(pm25_ugm3) >= 18 THEN ROUND(AVG(pm25_ugm3), 2) END,
       CASE WHEN COUNT(no2_ugm3)  >= 18 THEN ROUND(AVG(no2_ugm3), 2) END,
       ROUND(MAX(o3_8h), 2),
       COUNT(*)
FROM h GROUP BY city_id, (ts_utc AT TIME ZONE 'UTC')::date
ON CONFLICT (city_id, date_key) DO UPDATE SET
    pm10_mean = EXCLUDED.pm10_mean, pm25_mean = EXCLUDED.pm25_mean,
    no2_mean = EXCLUDED.no2_mean, o3_max8h = EXCLUDED.o3_max8h,
    hours_present = EXCLUDED.hours_present
"""


def build_air_daily():
    """Rebuild fact_air_daily from hourly data, inside one transaction."""
    with engine.begin() as conn:
        return conn.execute(text(AIR_DAILY_SQL)).rowcount


if __name__ == "__main__":
    run_step("load_dim_city", load_dim_city)
    run_step("load_dim_date", load_dim_date)
    run_step("load_weather", load_weather)
    run_step("load_air_hourly", load_air_hourly)
    run_step("build_air_daily", build_air_daily)
