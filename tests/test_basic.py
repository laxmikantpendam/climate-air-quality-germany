"""Tests: request plans, constants and key SQL results vs hand-calculated values."""
from sqlalchemy import text

from src.extract import CITIES, YEARS, plan_requests
from src.extract_air import PERIODS, plan_air_requests
from src.load import engine


def scalar(sql):
    """Run one query and return the first value."""
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar()


def test_weather_plan_has_176_requests():
    assert len(plan_requests()) == 16 * 11


def test_air_plan_has_64_requests():
    assert len(plan_air_requests()) == 16 * 4


def test_16_unique_cities():
    names = [c[0] for c in CITIES]
    assert len(names) == 16 and len(set(names)) == 16


def test_years_cover_2015_to_2025():
    assert list(YEARS) == list(range(2015, 2026))


def test_air_periods_start_and_end():
    assert PERIODS[0][0] == "2022-08-01"
    assert PERIODS[-1][1] == "2025-12-31"


def test_sunshine_seconds_to_hours():
    # 18426.32 s / 3600 = 5.1184 h, stored with 2 decimals
    assert round(18426.32 / 3600, 2) == 5.12


def test_dim_date_rows():
    # 11 years * 365 + 3 leap days (2016, 2020, 2024) = 4018
    assert scalar("SELECT COUNT(*) FROM dim_date") == 4018


def test_weather_rows():
    assert scalar("SELECT COUNT(*) FROM fact_weather_daily") == 16 * 4018


def test_air_hourly_rows():
    # days from 2022-08-01 to 2025-12-31 = 153 + 365 + 366 + 365 = 1249
    assert scalar("SELECT COUNT(*) FROM fact_air_hourly") == 16 * 1249 * 24


def test_air_daily_rows():
    assert scalar("SELECT COUNT(*) FROM fact_air_daily") == 16 * 1249


def test_berlin_first_day_values_match_api():
    row = scalar(
        "SELECT temp_max_c FROM fact_weather_daily w JOIN dim_city c USING (city_id) "
        "WHERE c.city_name = 'Berlin' AND w.date_key = '2024-01-01'")
    assert float(row) == 7.5
    sun = scalar(
        "SELECT sunshine_hours FROM fact_weather_daily w JOIN dim_city c USING (city_id) "
        "WHERE c.city_name = 'Berlin' AND w.date_key = '2024-01-01'")
    assert float(sun) == 5.12


def test_hours_present_never_above_24():
    assert scalar("SELECT MAX(hours_present) FROM fact_air_daily") <= 24