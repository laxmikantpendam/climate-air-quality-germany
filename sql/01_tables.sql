CREATE TABLE IF NOT EXISTS dim_city (
    city_id SMALLINT PRIMARY KEY,
    city_name VARCHAR(60) UNIQUE NOT NULL,
    state_name VARCHAR(60) NOT NULL,
    latitude NUMERIC(8,5) NOT NULL,
    longitude NUMERIC(8,5) NOT NULL,
    elevation_m NUMERIC(6,1)
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key DATE PRIMARY KEY,
    year SMALLINT NOT NULL,
    month SMALLINT NOT NULL,
    day_of_year SMALLINT NOT NULL,
    meteorological_season VARCHAR(10) NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_weather_daily (
    city_id SMALLINT REFERENCES dim_city(city_id),
    date_key DATE REFERENCES dim_date(date_key),
    temp_max_c NUMERIC(5,2),
    temp_min_c NUMERIC(5,2),
    temp_mean_c NUMERIC(5,2),
    precipitation_mm NUMERIC(6,2),
    wind_max_kmh NUMERIC(5,1),
    sunshine_hours NUMERIC(5,2),
    PRIMARY KEY (city_id, date_key)
);

CREATE TABLE IF NOT EXISTS fact_air_hourly (
    city_id SMALLINT REFERENCES dim_city(city_id),
    ts_utc TIMESTAMPTZ,
    pm10_ugm3 NUMERIC(7,2),
    pm25_ugm3 NUMERIC(7,2),
    no2_ugm3 NUMERIC(7,2),
    o3_ugm3 NUMERIC(7,2),
    PRIMARY KEY (city_id, ts_utc)
);

CREATE TABLE IF NOT EXISTS fact_air_daily (
    city_id SMALLINT REFERENCES dim_city(city_id),
    date_key DATE REFERENCES dim_date(date_key),
    pm10_mean NUMERIC(7,2),
    pm25_mean NUMERIC(7,2),
    no2_mean NUMERIC(7,2),
    o3_max8h NUMERIC(7,2),
    hours_present SMALLINT NOT NULL,
    PRIMARY KEY (city_id, date_key)
);