"""Extract: request plan and raw Open-Meteo JSON download."""
import json
import time
from pathlib import Path

import requests

RAW_DIR = Path("data/raw/openmeteo")
RAW_DIR.mkdir(parents=True, exist_ok=True)
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY = ("temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
         "precipitation_sum,wind_speed_10m_max,sunshine_duration")
YEARS = range(2015, 2026)

# (city, state, latitude, longitude)
CITIES = [
    ("Berlin", "Berlin", 52.52, 13.41),
    ("Hamburg", "Hamburg", 53.55, 10.00),
    ("Munich", "Bavaria", 48.14, 11.58),
    ("Düsseldorf", "North Rhine-Westphalia", 51.23, 6.78),
    ("Stuttgart", "Baden-Württemberg", 48.78, 9.18),
    ("Dresden", "Saxony", 51.05, 13.74),
    ("Hannover", "Lower Saxony", 52.37, 9.74),
    ("Mainz", "Rhineland-Palatinate", 50.00, 8.27),
    ("Wiesbaden", "Hesse", 50.08, 8.24),
    ("Saarbrücken", "Saarland", 49.24, 6.99),
    ("Kiel", "Schleswig-Holstein", 54.32, 10.14),
    ("Schwerin", "Mecklenburg-Vorpommern", 53.63, 11.41),
    ("Potsdam", "Brandenburg", 52.40, 13.07),
    ("Magdeburg", "Saxony-Anhalt", 52.13, 11.63),
    ("Erfurt", "Thuringia", 50.98, 11.03),
    ("Bremen", "Bremen", 53.08, 8.80),
]


def plan_requests():
    """Return the list of (city, source, year) requests before any call is sent."""
    return [(c[0], "weather", y) for c in CITIES for y in YEARS]


def get_json(url, params, retries=5):
    """GET with retries; backs off on HTTP 429. Returns JSON or None."""
    for attempt in range(retries):
        try:
            response = requests.get(url, params=params, timeout=60)
            if response.status_code == 429:
                time.sleep(10 * 2 ** attempt)
                continue
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as error:
            print(f"Attempt {attempt + 1} failed: {error}")
            time.sleep(2 ** attempt)
        finally:
            time.sleep(1)
    return None


def fetch_weather(city, lat, lon, year):
    """Download one city-year of daily weather; skip if the raw file exists."""
    target = RAW_DIR / f"weather_{city}_{year}.json"
    if target.exists():
        return "skipped"
    data = get_json(WEATHER_URL, {
        "latitude": lat, "longitude": lon,
        "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
        "daily": DAILY, "timezone": "UTC"})
    # An API error body must never be saved as if it were data
    if data and not data.get("error"):
        target.write_text(json.dumps(data), encoding="utf-8")
        return "saved"
    return "failed"


if __name__ == "__main__":
    plan = plan_requests()
    print("Planned weather requests:", len(plan))
    coords = {c[0]: (c[2], c[3]) for c in CITIES}
    counts = {"saved": 0, "skipped": 0, "failed": 0}
    for city, _, year in plan:
        lat, lon = coords[city]
        status = fetch_weather(city, lat, lon, year)
        counts[status] += 1
        print(city, year, status)
    print("Summary:", counts)
