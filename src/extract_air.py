"""Extract hourly air quality (2022-08-01 onward) into raw JSON files."""
import json

from src.extract import CITIES, RAW_DIR, get_json

AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
HOURLY = "pm10,pm2_5,nitrogen_dioxide,ozone"
PERIODS = [
    ("2022-08-01", "2022-12-31"),
    ("2023-01-01", "2023-12-31"),
    ("2024-01-01", "2024-12-31"),
    ("2025-01-01", "2025-12-31"),
]


def plan_air_requests():
    """Return (city, 'air', start, end) tuples before any call is sent."""
    return [(c[0], "air", s, e) for c in CITIES for s, e in PERIODS]


def fetch_air(city, lat, lon, start, end):
    """Download one city-period of hourly air quality; skip if file exists."""
    target = RAW_DIR / f"air_{city}_{start[:4]}.json"
    if target.exists():
        return "skipped"
    data = get_json(AIR_URL, {
        "latitude": lat, "longitude": lon,
        "hourly": HOURLY, "start_date": start, "end_date": end,
        "timezone": "UTC"})
    if data and not data.get("error"):
        target.write_text(json.dumps(data), encoding="utf-8")
        return "saved"
    return "failed"


if __name__ == "__main__":
    plan = plan_air_requests()
    print("Planned air quality requests:", len(plan))
    coords = {c[0]: (c[2], c[3]) for c in CITIES}
    counts = {"saved": 0, "skipped": 0, "failed": 0}
    for city, _, start, end in plan:
        lat, lon = coords[city]
        status = fetch_air(city, lat, lon, start, end)
        counts[status] += 1
        print(city, start[:4], status)
    print("Summary:", counts)