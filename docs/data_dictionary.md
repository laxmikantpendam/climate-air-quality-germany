# Data Dictionary

All timestamps are UTC. Source: Open-Meteo.com (CC BY 4.0).

## dim_city (16 rows)
| Column | Type | Description |
|---|---|---|
| city_id | SMALLINT, PK | Surrogate key (1-16) |
| city_name | VARCHAR(60), unique | State capital |
| state_name | VARCHAR(60) | Federal state |
| latitude, longitude | NUMERIC(8,5) | Coordinates used for the API requests |
| elevation_m | NUMERIC(6,1) | Elevation returned by the API (nullable) |

## dim_date (4,018 rows, 2015-01-01 to 2025-12-31)
| Column | Type | Description |
|---|---|---|
| date_key | DATE, PK | Calendar date |
| year, month, day_of_year | SMALLINT | Calendar parts |
| meteorological_season | VARCHAR(10) | winter (Dec-Feb), spring (Mar-May), summer (Jun-Aug), autumn (Sep-Nov) |

## fact_weather_daily (64,288 rows; PK city_id + date_key)
| Column | Type | Description |
|---|---|---|
| city_id | SMALLINT, FK dim_city | City |
| date_key | DATE, FK dim_date | Day (UTC) |
| temp_max_c, temp_min_c, temp_mean_c | NUMERIC(5,2) | Daily maximum, minimum and mean temperature in °C |
| precipitation_mm | NUMERIC(6,2) | Rain and snow water in mm |
| wind_max_kmh | NUMERIC(5,1) | Maximum wind speed at 10 m in km/h |
| sunshine_hours | NUMERIC(5,2) | Sunshine duration in hours (API gives seconds, divided by 3600) |

## fact_air_hourly (479,616 rows; PK city_id + ts_utc)
Coverage: 2022-08-01 to 2025-12-31.
| Column | Type | Description |
|---|---|---|
| city_id | SMALLINT, FK dim_city | City |
| ts_utc | TIMESTAMPTZ | Hour (UTC) |
| pm10_ugm3, pm25_ugm3 | NUMERIC(7,2) | Particulate matter below 10 and 2.5 micrometres, µg/m³ |
| no2_ugm3 | NUMERIC(7,2) | Nitrogen dioxide, µg/m³ |
| o3_ugm3 | NUMERIC(7,2) | Ozone, µg/m³ |

## fact_air_daily (19,984 rows; PK city_id + date_key; built by SQL)
| Column | Type | Description |
|---|---|---|
| city_id, date_key | SMALLINT, DATE | Keys (FK dim_city, dim_date) |
| pm10_mean, pm25_mean, no2_mean | NUMERIC(7,2) | Daily mean, only if at least 18 of 24 hourly values exist, else NULL |
| o3_max8h | NUMERIC(7,2) | Highest rolling 8-hour ozone mean of the day |
| hours_present | SMALLINT | Number of hourly rows used (1-24) |

## Views
| Name | Description |
|---|---|
| v_heatwaves | Gaps-and-islands view: city, start_date, end_date, length_days, peak_temp_c for runs of 3 or more days with temp_max_c >= 30 |
| mv_o3_max8h | Materialized view (with index) of the daily maximum 8-hour ozone mean, used for the EXPLAIN ANALYZE comparison |

## Pipeline tables
| Table | Description |
|---|---|
| etl_run_log | One row per pipeline step: start, end, status (RUNNING, SUCCESS, FAILED), rows loaded, error message |
| dq_results | One row per data-quality rule per run: rule name, table, severity (ERROR or WARN), passed, failed rows |
