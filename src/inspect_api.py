"""Quick look at Open-Meteo responses (weather fields/units, air quality start date)."""
import time
import requests

WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
LAT, LON = 52.52, 13.41  # Berlin
DAILY = ("temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
         "precipitation_sum,wind_speed_10m_max,sunshine_duration")

# 1) Weather: 3 days only
w = requests.get(WEATHER_URL, params={
    "latitude": LAT, "longitude": LON,
    "start_date": "2024-01-01", "end_date": "2024-01-03",
    "daily": DAILY, "timezone": "UTC"}, timeout=60).json()
print("top-level keys:", list(w.keys()))
print("elevation:", w.get("elevation"))
print("daily_units:", w["daily_units"])
print("daily sample:", {k: v[:3] for k, v in w["daily"].items()})

# 2) Air quality: how far back does it go?
for start in ["2018-01-01", "2020-01-01", "2021-01-01", "2022-01-01", "2022-08-01"]:
    time.sleep(1)
    end = start[:8] + "03"
    r = requests.get(AIR_URL, params={
        "latitude": LAT, "longitude": LON,
        "hourly": "pm10,pm2_5,nitrogen_dioxide,ozone",
        "start_date": start, "end_date": end, "timezone": "UTC"}, timeout=60).json()
    if r.get("error"):
        print(start, "-> ERROR:", r.get("reason"))
        continue
    pm10 = r["hourly"]["pm10"]
    non_null = sum(v is not None for v in pm10)
    print(start, "-> hours:", len(pm10), "| pm10 non-null:", non_null)

print("air hourly_units:", r.get("hourly_units"))