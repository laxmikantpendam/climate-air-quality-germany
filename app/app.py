"""Streamlit app: Climate and Air Quality Germany (reads SQL only)."""
import os

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
st.set_page_config(page_title="Climate & Air Quality Germany", layout="wide")

# column in fact_air_daily and WHO 2021 24-hour guideline value (ug/m3)
POLLUTANTS = {"PM2.5": ("pm25_mean", 15), "PM10": ("pm10_mean", 45),
              "NO2": ("no2_mean", 25), "Ozone (max 8h)": ("o3_max8h", 100)}
PAGES = ["Overview", "Heatwave Calendar", "Warming Stripes", "City Comparison",
         "Air Quality", "Weather vs Pollution", "Data Health"]


@st.cache_resource
def get_engine():
    """Create the database engine from a Streamlit secret or the local .env."""
    try:
        url = st.secrets["DATABASE_URL"]  # Streamlit Cloud secret
    except Exception:
        url = os.environ["DATABASE_URL"]  # local .env
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(show_spinner=False)
def q(sql, **params):
    """Run a read-only query and return a DataFrame."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


try:
    cities = q("SELECT city_name FROM dim_city ORDER BY city_name")["city_name"].tolist()
except Exception:
    st.error("Cannot connect to the database. Check the DATABASE_URL secret or the .env file.")
    st.stop()
page = st.sidebar.radio("Page", PAGES)
city = st.sidebar.selectbox("City", cities, index=cities.index("Berlin"))
y0, y1 = st.sidebar.slider("Year range", 2015, 2025, (2015, 2025))
pollutant = st.sidebar.selectbox("Pollutant", list(POLLUTANTS))
col, guide = POLLUTANTS[pollutant]

if page == "Overview":
    st.title("Climate and Air Quality Germany")
    hot10 = q("SELECT c.city_name, w.date_key, w.temp_max_c FROM fact_weather_daily w "
              "JOIN dim_city c USING (city_id) JOIN dim_date d USING (date_key) "
              "WHERE d.year BETWEEN :a AND :b AND w.temp_max_c IS NOT NULL "
              "ORDER BY w.temp_max_c DESC LIMIT 10", a=y0, b=y1)
    n_hw = q("SELECT COUNT(*) AS n FROM v_heatwaves "
             "WHERE EXTRACT(year FROM start_date) BETWEEN :a AND :b", a=y0, b=y1).iloc[0, 0]
    air = q("SELECT c.city_name, ROUND(AVG(a.pm25_mean), 2) AS avg_pm25 "
            "FROM fact_air_daily a JOIN dim_city c USING (city_id) "
            "GROUP BY c.city_name ORDER BY avg_pm25")
    hot, clean, dirty = hot10.iloc[0], air.iloc[0], air.iloc[-1]
    k = st.columns(4)
    k[0].metric("Hottest day", f"{hot.temp_max_c:.1f} °C",
                f"{hot.city_name}, {hot.date_key}", delta_color="off")
    k[1].metric("Heatwaves (3+ days >= 30 °C)", int(n_hw))
    k[2].metric("Cleanest city (PM2.5)", clean.city_name,
                f"{clean.avg_pm25} µg/m³", delta_color="off")
    k[3].metric("Most polluted (PM2.5)", dirty.city_name,
                f"{dirty.avg_pm25} µg/m³", delta_color="off")
    st.caption("Weather: 2015-2025. Air quality: Aug 2022 - Dec 2025 only.")
    st.subheader("10 hottest days in the selected years")
    st.dataframe(hot10, width="stretch")

elif page == "Heatwave Calendar":
    st.title(f"Heatwave calendar - {city}")
    year = st.selectbox("Year", list(range(y1, y0 - 1, -1)))
    df = q("SELECT w.date_key, w.temp_max_c FROM fact_weather_daily w "
           "JOIN dim_city c USING (city_id) "
           "WHERE c.city_name = :c AND EXTRACT(year FROM w.date_key) = :y ORDER BY 1",
           c=city, y=year)
    df["date_key"] = pd.to_datetime(df["date_key"])
    offset = pd.Timestamp(year, 1, 1).weekday()
    df["week"] = (df["date_key"].dt.day_of_year - 1 + offset) // 7
    df["dow"] = df["date_key"].dt.day_of_week
    z = df.pivot(index="dow", columns="week", values="temp_max_c")
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    fig = go.Figure(go.Heatmap(z=z.values, x=z.columns, y=[names[i] for i in z.index],
                               colorscale="YlOrRd", colorbar=dict(title="°C")))
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(height=300, xaxis_title="Week of year")
    st.plotly_chart(fig, width="stretch")
    st.subheader("Heatwaves (3+ consecutive days with max >= 30 °C)")
    st.dataframe(q("SELECT start_date, end_date, length_days, peak_temp_c FROM v_heatwaves "
                   "WHERE city_name = :c AND EXTRACT(year FROM start_date) BETWEEN :a AND :b "
                   "ORDER BY start_date", c=city, a=y0, b=y1), width="stretch")

elif page == "Warming Stripes":
    st.title(f"Warming stripes - {city}")
    df = q("SELECT d.year, AVG(w.temp_mean_c) AS annual_mean FROM fact_weather_daily w "
           "JOIN dim_city c USING (city_id) JOIN dim_date d USING (date_key) "
           "WHERE c.city_name = :c GROUP BY d.year ORDER BY d.year", c=city)
    df["anomaly"] = df["annual_mean"] - df["annual_mean"].mean()
    fig = go.Figure(go.Bar(
        x=df["year"], y=[1] * len(df), hovertext=df["anomaly"].round(2),
        marker=dict(color=df["anomaly"], colorscale="RdBu_r", cmid=0,
                    colorbar=dict(title="Anomaly °C"))))
    fig.update_layout(bargap=0, height=320, yaxis_visible=False)
    fig.update_xaxes(type="category")
    st.plotly_chart(fig, width="stretch")
    st.caption("Anomaly = annual mean minus the 2015-2025 mean. "
               "11 years are too short for a climate claim.")

elif page == "City Comparison":
    st.title(f"City comparison, {y0}-{y1}")
    df = q("SELECT c.city_name, c.latitude, c.longitude, "
           "COUNT(*) FILTER (WHERE w.temp_max_c >= 30) AS hot_days, "
           "COUNT(*) FILTER (WHERE w.temp_min_c < 0) AS frost_days, "
           "ROUND(SUM(w.precipitation_mm) / (:b - :a + 1), 0) AS rain_mm_per_year, "
           "ROUND(SUM(w.sunshine_hours) / (:b - :a + 1), 0) AS sunshine_h_per_year, "
           "ROUND(AVG(a.pm25_mean), 2) AS avg_pm25 "
           "FROM fact_weather_daily w JOIN dim_city c USING (city_id) "
           "JOIN dim_date d USING (date_key) "
           "LEFT JOIN fact_air_daily a ON a.city_id = w.city_id AND a.date_key = w.date_key "
           "WHERE d.year BETWEEN :a AND :b "
           "GROUP BY c.city_name, c.latitude, c.longitude ORDER BY c.city_name", a=y0, b=y1)
    metric = st.selectbox("Metric", ["hot_days", "frost_days", "rain_mm_per_year",
                                     "sunshine_h_per_year", "avg_pm25"])
    st.plotly_chart(px.bar(df.sort_values(metric), x=metric, y="city_name",
                           orientation="h", height=500), width="stretch")
    vals = df[metric].fillna(0)
    df["size"] = 5000 + 30000 * vals / max(vals.max(), 1)
    st.map(df, latitude="latitude", longitude="longitude", size="size")
    st.dataframe(df.drop(columns=["latitude", "longitude", "size"]), width="stretch")

elif page == "Air Quality":
    st.title(f"{pollutant} - {city}")
    df = q(f"SELECT a.date_key, a.{col} AS value FROM fact_air_daily a "
           "JOIN dim_city c USING (city_id) WHERE c.city_name = :c "
           "AND a.date_key BETWEEN make_date(:a, 1, 1) AND make_date(:b, 12, 31) "
           "ORDER BY 1", c=city, a=y0, b=y1)
    if df.empty:
        st.info("Air quality data starts on 2022-08-01. Choose a year range from 2022.")
    else:
        fig = px.line(df, x="date_key", y="value", labels={"value": f"{pollutant} (µg/m³)"})
        fig.add_hline(y=guide, line_dash="dash", line_color="red",
                      annotation_text=f"WHO 2021 24-h guideline ({guide})")
        st.plotly_chart(fig, width="stretch")
        st.subheader("Days above the guideline")
        st.dataframe(q(f"SELECT CAST(EXTRACT(year FROM a.date_key) AS int) AS year, "
                       f"COUNT(*) FILTER (WHERE a.{col} > :g) AS days_above_guideline, "
                       f"COUNT(a.{col}) AS days_with_data FROM fact_air_daily a "
                       "JOIN dim_city c USING (city_id) WHERE c.city_name = :c "
                       "GROUP BY 1 ORDER BY 1", c=city, g=guide), width="stretch")

elif page == "Weather vs Pollution":
    st.title(f"Weather vs {pollutant} - {city}")
    xname = st.radio("Weather variable", ["Wind (km/h)", "Rain (mm)"], horizontal=True)
    days = st.radio("Days", ["All", "Rain days (>1 mm)", "Dry days (<=1 mm)"], horizontal=True)
    xcol = {"Wind (km/h)": "w.wind_max_kmh", "Rain (mm)": "w.precipitation_mm"}[xname]
    cond = {"All": "TRUE", "Rain days (>1 mm)": "w.precipitation_mm > 1",
            "Dry days (<=1 mm)": "w.precipitation_mm <= 1"}[days]
    df = q(f"SELECT {xcol} AS x, a.{col} AS y FROM fact_air_daily a "
           "JOIN fact_weather_daily w USING (city_id, date_key) "
           "JOIN dim_city c USING (city_id) "
           f"WHERE c.city_name = :c AND {cond} AND a.{col} IS NOT NULL "
           f"AND {xcol} IS NOT NULL", c=city)
    if len(df) > 2:
        fig = px.scatter(df, x="x", y="y", opacity=0.4,
                         labels={"x": xname, "y": f"{pollutant} (µg/m³)"})
        slope, intercept = np.polyfit(df["x"], df["y"], 1)
        xs = np.array([df["x"].min(), df["x"].max()])
        fig.add_trace(go.Scatter(x=xs, y=slope * xs + intercept, mode="lines",
                                 name="Regression", line=dict(color="red")))
        st.plotly_chart(fig, width="stretch")
        st.metric("Correlation", f"{df['x'].corr(df['y']):.3f}")
    else:
        st.info("Not enough data for this selection.")

else:  # Data Health
    st.title("Data health")
    st.subheader("Latest pipeline runs (etl_run_log)")
    st.dataframe(q("SELECT run_id, pipeline_step, started_at, finished_at, status, "
                   "rows_loaded, error_message FROM etl_run_log "
                   "ORDER BY run_id DESC LIMIT 20"), width="stretch")
    st.subheader("Latest data-quality results (dq_results)")
    st.dataframe(q("SELECT rule_name, table_name, severity, passed, failed_rows, checked_at "
                   "FROM dq_results WHERE run_id IN (SELECT MAX(run_id) FROM etl_run_log "
                   "WHERE pipeline_step LIKE 'dq_%' GROUP BY pipeline_step) "
                   "ORDER BY check_id"), width="stretch")
    st.subheader("Air quality completeness (% of expected hours)")
    comp = q("SELECT c.city_name, to_char(date_trunc('month', a.date_key), 'YYYY-MM') AS month, "
             "ROUND(100.0 * SUM(a.hours_present) / (24 * COUNT(*)), 1) AS pct "
             "FROM fact_air_daily a JOIN dim_city c USING (city_id) GROUP BY 1, 2 ORDER BY 1, 2")
    z = comp.pivot(index="city_name", columns="month", values="pct")
    st.plotly_chart(px.imshow(z, aspect="auto", zmin=0, zmax=100,
                              color_continuous_scale="Blues", height=450), width="stretch")

st.divider()
st.caption("Source: Open-Meteo.com (CC BY 4.0)")
