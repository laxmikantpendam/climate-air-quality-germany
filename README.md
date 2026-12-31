# Climate and Air Quality Germany

Heatwaves, warming trends and air pollution in the 16 German state capitals, built with Open-Meteo, PostgreSQL, Python and Streamlit.

**Live app:** https://climate-air-quality-germany-laxmikant.streamlit.app
**Report:** [docs/report.md](docs/report.md) | **Data dictionary:** [docs/data_dictionary.md](docs/data_dictionary.md)

Source: Open-Meteo.com (CC BY 4.0)

## Objectives
- Collect 2015-2025 daily weather and hourly air quality (from 2022-08-01) for 16 cities.
- Store both in a PostgreSQL star schema and define a heatwave in SQL.
- Measure warming per city and test whether pollution depends on weather.

## Workflow
```mermaid
flowchart LR
    A[Open-Meteo APIs] --> B[Raw JSON files]
    B --> C[Load: staging + upsert]
    C --> D[(PostgreSQL star schema)]
    D --> E[Data-quality rules]
    E -->|ERROR rule fails| X[Stop mart refresh]
    E -->|all ERROR rules pass| F[Marts: fact_air_daily + materialized view]
    F --> G[Streamlit app]
```

## ER diagram
```mermaid
erDiagram
    dim_city ||--o{ fact_weather_daily : "city_id"
    dim_city ||--o{ fact_air_hourly : "city_id"
    dim_city ||--o{ fact_air_daily : "city_id"
    dim_date ||--o{ fact_weather_daily : "date_key"
    dim_date ||--o{ fact_air_daily : "date_key"
    dim_city { smallint city_id PK
               varchar city_name
               varchar state_name
               numeric latitude
               numeric longitude
               numeric elevation_m }
    dim_date { date date_key PK
               smallint year
               smallint month
               smallint day_of_year
               varchar meteorological_season }
    fact_weather_daily { smallint city_id PK
                         date date_key PK
                         numeric temp_max_c
                         numeric precipitation_mm
                         numeric sunshine_hours }
    fact_air_hourly { smallint city_id PK
                      timestamptz ts_utc PK
                      numeric pm10_ugm3
                      numeric pm25_ugm3
                      numeric no2_ugm3
                      numeric o3_ugm3 }
    fact_air_daily { smallint city_id PK
                     date date_key PK
                     numeric pm25_mean
                     numeric o3_max8h
                     smallint hours_present }
```

## Setup
1. Install PostgreSQL and create a database: `CREATE DATABASE climate_air;`
2. Copy `.env.example` to `.env` and set `DATABASE_URL`.
3. `python -m venv .venv`, activate it, then `pip install -r requirements.txt`
4. `psql -d climate_air -f sql/01_schema.sql` and `psql -d climate_air -f sql/01_tables.sql`
5. `python -m src.pipeline --mode full` (first run downloads the raw files, about 240 API requests)
6. `python -m src.pipeline --mode incremental` (re-requests the last 10 days)
7. `python -m pytest -q` and `streamlit run app/app.py`

For the hosted app, `app/requirements.txt` is the light package list and the database URL is stored as the Streamlit secret `DATABASE_URL`.

## Pipeline
- Raw layer: every API response is saved to `data/raw/openmeteo/`; the database can be rebuilt without calling the API.
- Idempotent loads: staging table + `INSERT ... ON CONFLICT`; a second run adds 0 rows (64,288 / 479,616 / 19,984 rows).
- `fact_air_daily` is rebuilt by SQL from `fact_air_hourly` (daily mean only with at least 18 of 24 hours; ozone 8-hour rolling maximum).
- Run log in `etl_run_log`, 14 data-quality rules in `dq_results` (an ERROR rule stops the mart refresh), up to 3 attempts per step (own retry runner instead of Prefect), 12 pytest tests.
- Error handling: retries and back-off on API failures, error responses are never saved as data, failed steps are logged with the error message, the app shows a short message when the database is unreachable.

## Definitions
- Heatwave: at least 3 consecutive days with daily maximum >= 30 °C (gaps and islands).
- Guideline values: WHO 2021 24-hour values (PM2.5 15, PM10 45, NO2 25, ozone 8-hour 100 µg/m³).
- Air quality history: earlier data exists, but data was collected from 2022-08-01 to keep the project light.

## Data cleaning decisions (summary)
UTC timestamps everywhere; missing values kept as NULL (no imputation); sunshine converted from seconds to hours; daily air means only with at least 18 hourly values; duplicate keys removed before each upsert; impossible values flagged by data-quality rules, not deleted. Details: [docs/report.md](docs/report.md).

## Performance proof (EXPLAIN ANALYZE, rolling 8-hour ozone)
- Before (computed on the fly): 1494.253 ms
- After (materialized view + index): 13.670 ms (about 110 times faster)

## Key insights
- Hottest day: Mainz, 39.5 °C on 2019-07-25; 198 heatwaves across all cities.
- Warming trend 2015-2025: Munich is highest (about 1.0 °C per decade), Potsdam lowest (about 0.4 °C per decade).
- PM2.5 (Aug 2022 - Dec 2025): Kiel cleanest (7.96 µg/m³ average), Düsseldorf most polluted (10.43 µg/m³ average).
- Limit: 11 years of weather are too short for a climate claim; air quality covers only about 3.4 years.

## Folders
`src/` pipeline code, `sql/` schema and analysis queries, `app/` Streamlit, `tests/` pytest, `docs/` report, data dictionary, query results and EXPLAIN output.
