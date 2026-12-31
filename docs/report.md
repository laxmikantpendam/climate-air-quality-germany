# Project Report: Climate and Air Quality Germany

**Author:** Laxmikant Mahadeo Pendam
**Live app:** https://climate-air-quality-germany-laxmikant.streamlit.app
**Code:** https://github.com/laxmikantpendam/climate-air-quality-germany
**Data source:** Open-Meteo.com (CC BY 4.0)

## 1. Objective
City planners, health authorities and insurers need numbers, not impressions. The project measures heatwaves, warming and air pollution in the 16 German state capitals, using 11 years of daily weather (2015-2025) and hourly air quality (August 2022 - December 2025).

## 2. Workflow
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
1. **Extract:** a request plan is printed first (176 weather + 64 air-quality requests = 240). One city and one year per call, 1 second between calls, back-off on HTTP 429. Every response is saved to `data/raw/`.
2. **Load:** raw files are flattened with pandas and upserted (`INSERT ... ON CONFLICT`) through a staging table. The database can be rebuilt from the raw files without calling the API.
3. **Quality:** 14 SQL rules write pass/fail to `dq_results`. A failed ERROR rule stops the mart refresh.
4. **Marts:** `fact_air_daily` is rebuilt by SQL from `fact_air_hourly` in one transaction; the materialized view is refreshed.
5. **App:** Streamlit reads SQL only (cached queries).

## 3. Data cleaning decisions
| Topic | Decision | Reason |
|---|---|---|
| Time zone | All requests use `timezone=UTC` | No daylight-saving shifts; hourly and daily data join cleanly |
| Missing values | Kept as NULL, not imputed | Invented values would distort trends and correlations; averages ignore NULLs |
| Sunshine | Seconds divided by 3600 to hours | Matches the schema unit |
| Daily air means | Only if at least 18 of 24 hourly values exist | Avoids means from a few hours; `hours_present` keeps the count for audit |
| Ozone | Rolling 8-hour mean, daily maximum | Standard health metric for ozone |
| Duplicates | Keys deduplicated before each upsert (keep last) | Full and incremental raw files overlap; one statement cannot update a row twice |
| Outliers | Not removed; impossible values are flagged by DQ rules | Real heat records must stay in the data |
| API errors | An error response is never saved as a raw file | A saved error body would break the loader later |
| Air-quality start | 2022-08-01 | Keeps the load to 240 requests and about 480,000 rows; earlier data exists but was not collected |

## 4. Data quality (14 rules, all passed)
Duplicate keys; temp_min <= temp_mean <= temp_max; temperature between -35 and 45 °C; precipitation not negative; wind between 0 and 200 km/h; pollutants not negative; no future dates; weather dates exist in dim_date; all 16 cities present for every date; no missing max/min temperature (WARN); hours_present between 1 and 24; daily mean only with at least 18 hours; air daily dates exist in dim_date; at least 90% of hours per city and month (WARN).

## 5. Results
- 64,288 daily weather rows, 479,616 hourly air-quality rows, 19,984 daily air-quality rows; a second run changes no counts.
- Hottest day: Mainz, 39.5 °C on 25 July 2019. 198 heatwaves (3 or more days at 30 °C or above).
- Hot days 2015-2025: most in Mainz (188), fewest in Kiel (21).
- Warming 2015-2025: Munich about 1.0 °C per decade (fastest), Potsdam about 0.4 °C per decade (slowest).
- PM2.5 average: Kiel 7.96 µg/m³ (cleanest), Düsseldorf 10.43 µg/m³ (most polluted).
- Berlin days above the WHO PM2.5 value of 15 µg/m³: 34 (Aug-Dec 2022), 49 (2023), 48 (2024), 60 (2025).
- Berlin: stronger wind goes with lower PM2.5 (correlation -0.403).
- **Performance:** the rolling 8-hour ozone query took 1494.253 ms; with a materialized view and index it takes 13.670 ms (about 110 times faster).

## 6. Challenges and solutions
| Challenge | Solution |
|---|---|
| Request limits of the free API | Request plan printed before any call; one city-year per request; 1 second pause; back-off on 429; raw files make re-runs free |
| Two time grains (daily weather, hourly air) | Daily air table built in SQL from the hourly table, with the 18-of-24-hours rule |
| Repeated keys when full and incremental files overlap | Deduplicate before the upsert |
| Recent values get revised | Incremental mode re-requests the last 10 days up to the latest loaded date |
| API error bodies could be stored as data | Responses with an `error` field are rejected before saving |
| The app needed a database outside the laptop | The 6 tables the app reads (about 41 MB) were copied to a free Neon PostgreSQL database; the connection string lives only in Streamlit secrets |
| The app crashed with a long traceback when the database was unreachable | The app now shows a short error message and stops |

## 7. Limitations
- 11 years of weather are too short for a climate claim; the warming slopes describe a recent tendency only.
- Air quality covers about 3.4 years, so pollution findings apply to that period only.
- The live app reads a snapshot copy of the data; the free hosting may need a few seconds to wake up.

## 8. Possible next steps
Heating and cooling degree days from hourly temperature; a heat-stress-day definition; comparison with DWD values from Bright Sky; orchestration with Prefect.
