"""One-command pipeline: extract -> load -> data quality -> mart refresh.

Usage: python -m src.pipeline --mode full | --mode incremental
"""
import argparse
import json
import sys
import time
from datetime import timedelta

from sqlalchemy import text

from src import load
from src.extract import (CITIES, DAILY, RAW_DIR, WEATHER_URL, YEARS,
                         fetch_weather, get_json)
from src.extract_air import AIR_URL, HOURLY, PERIODS, fetch_air
from src.quality import run_checks


def extract_full():
    """Download all missing raw files (existing files are skipped)."""
    saved, failed = 0, 0
    for name, _, lat, lon in CITIES:
        for year in YEARS:
            status = fetch_weather(name, lat, lon, year)
            saved += status == "saved"
            failed += status == "failed"
        for start, end in PERIODS:
            status = fetch_air(name, lat, lon, start, end)
            saved += status == "saved"
            failed += status == "failed"
    if failed:
        raise RuntimeError(f"{failed} downloads failed")
    return saved


def extract_incremental():
    """Re-request the last 10 days up to the latest loaded date (values get revised)."""
    with load.engine.connect() as conn:
        last_day = conn.execute(text("SELECT max(date_key) FROM fact_weather_daily")).scalar()
        last_air = conn.execute(text(
            "SELECT max(ts_utc AT TIME ZONE 'UTC')::date FROM fact_air_hourly")).scalar()
    saved = 0
    for name, _, lat, lon in CITIES:
        start, end = last_day - timedelta(days=9), last_day
        data = get_json(WEATHER_URL, {
            "latitude": lat, "longitude": lon, "start_date": str(start),
            "end_date": str(end), "daily": DAILY, "timezone": "UTC"})
        if not data:
            raise RuntimeError(f"weather request failed for {name}")
        (RAW_DIR / f"weather_{name}_inc.json").write_text(json.dumps(data), encoding="utf-8")
        start, end = last_air - timedelta(days=9), last_air
        data = get_json(AIR_URL, {
            "latitude": lat, "longitude": lon, "hourly": HOURLY,
            "start_date": str(start), "end_date": str(end), "timezone": "UTC"})
        if not data or data.get("error"):
            raise RuntimeError(f"air quality request failed for {name}")
        (RAW_DIR / f"air_{name}_inc.json").write_text(json.dumps(data), encoding="utf-8")
        saved += 2
    return saved


def refresh_marts():
    """Rebuild fact_air_daily from hourly data and refresh the materialized view."""
    rows = load.build_air_daily()
    with load.engine.begin() as conn:
        if conn.execute(text("SELECT to_regclass('mv_o3_max8h')")).scalar():
            conn.execute(text("REFRESH MATERIALIZED VIEW mv_o3_max8h"))
    return rows


def step(name, func, tries=3):
    """Run one logged step with up to `tries` attempts."""
    for attempt in range(1, tries + 1):
        try:
            load.run_step(name, func)
            return
        except Exception as error:
            print(f"{name}: attempt {attempt} failed: {error}")
            time.sleep(2 * attempt)
    sys.exit(f"{name} failed after {tries} attempts")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    mode = parser.parse_args().mode

    step(f"extract_{mode}", extract_full if mode == "full" else extract_incremental)
    if mode == "full":
        step("load_dim_city", load.load_dim_city)
        step("load_dim_date", load.load_dim_date)
        step("load_weather", load.load_weather)
        step("load_air_hourly", load.load_air_hourly)
    else:
        step("load_weather", lambda: load.load_weather("weather_*_inc.json"))
        step("load_air_hourly", lambda: load.load_air_hourly("air_*_inc.json"))

    if not run_checks("base"):
        sys.exit("ERROR rule failed: mart tables were NOT refreshed")
    step("refresh_marts", refresh_marts)
    if not run_checks("mart"):
        sys.exit("ERROR rule failed on mart tables")
    print("Pipeline finished OK")


if __name__ == "__main__":
    main()