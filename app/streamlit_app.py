"""Streamlit interface for the shared NYC taxi dashboard service."""

from datetime import date
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from app.charts import weather_fare_chart, zone_map
from app.homepage import render_homepage
from app.time_analysis import render_time_analysis
from app.weather_impact import render_weather_impact
from src.services.dashboard import get_dashboard_data


ZONE_FILE = Path(__file__).resolve().parents[1] / "data/reference/taxi_zones.geojson"
PICKUP_MAP_BOROUGH = Path(__file__).with_name("pickup_map_borough.html")
DASHBOARD_STYLES = Path(__file__).with_name("dashboard.css")
INSIGHTS_EN = Path(__file__).resolve().parents[1] / "data/reference/insight_catalog_en.json"
WEATHER = {
    "all": "All weather",
    "dry": "No precipitation",
    "rain": "Rain",
    "other_precipitation": "Other precipitation",
}
SERVICE = {"green": "Green taxi", "yellow": "Yellow taxi", "all": "Yellow and Green taxis"}
DAY_TYPE = {"Weekday": "Weekday", "Weekend": "Weekend", "Federal holiday": "Federal holiday"}
ERRORS = {
    "invalid_filter": "Invalid filters. Check the dates, hours and zones, then try again.",
    "source_coverage": "The selected dates or taxi type are outside the loaded trip data. Adjust the filters.",
    "weather_coverage": "Weather observations are missing for the selected range. Choose “All weather” or narrow the dates.",
    "database_error": "Could not query PostgreSQL. Check the local database settings, then apply the filters again.",
}
EMPTY_STATES = {
    "no_matching_hours": "No hours match these filters.",
    "zero_pickups": "Some hours match, but they have 0 recorded pickups.",
}


@st.cache_data
def load_zones():
    geometry = json.loads(ZONE_FILE.read_text(encoding="utf-8"))
    zones = {
        int(feature["properties"]["zone_id"]): feature["properties"]
        for feature in geometry["features"]
    }
    return geometry, zones


@st.cache_data
def load_insight_text():
    return json.loads(INSIGHTS_EN.read_text(encoding="utf-8"))


def format_metric(value, pattern):
    return "—" if value is None else pattern.format(value)


def filters_sidebar(zones):
    with st.sidebar.form("dashboard_filters"):
        st.header("Filters")
        dates = st.date_input(
            "Pickup dates", value=(date(2025, 1, 1), date(2025, 1, 31)), key="dashboard_pickup_dates",
            format="YYYY-MM-DD",
        )
        taxi = st.selectbox("Taxi type", list(SERVICE), format_func=SERVICE.get)
        start, end = st.slider("Pickup hours", 0, 24, (17, 20), format="%02d:00")
        days = st.multiselect("Day type", list(DAY_TYPE), format_func=DAY_TYPE.get)
        boroughs = sorted({zone["borough"] for zone in zones.values()})
        borough = st.selectbox("Borough", [None, *boroughs], format_func=lambda x: x or "All five boroughs")
        zone_ids = st.multiselect(
            "Pickup zones", sorted(zones, key=lambda key: zones[key]["zone_name"]),
            format_func=lambda key: f"{zones[key]['zone_name']} ({key})",
        )
        weather = st.selectbox("Weather", list(WEATHER), format_func=WEATHER.get)
        comparison = st.selectbox(
            "Compare with weather", [None, "dry", "rain", "other_precipitation"],
            format_func=lambda x: WEATHER[x] if x else "No comparison",
        )
        submitted = st.form_submit_button("Apply filters", type="primary", width="stretch")

    if submitted:
        st.session_state.pop("time_date_proposed", None)
    if st.session_state.get("time_date_proposed"):
        st.sidebar.caption("Date selected from Time Analysis. Select Apply filters to update the dashboard.")

    if not isinstance(dates, (tuple, list)) or len(dates) != 2 or start >= end:
        return submitted, None

    filters = {
        "date_start": dates[0].isoformat(), "date_end": dates[1].isoformat(),
        "service": taxi, "hours": list(range(start, end)), "nyc_only": True,
        "weather_class": weather,
    }
    if days:
        filters["day_types"] = days
    if borough:
        filters["borough"] = borough
    if zone_ids:
        filters["zone_ids"] = zone_ids
    if comparison and comparison != weather:
        filters["compare_to"] = {"weather_class": comparison}
    return submitted, filters


def render_metrics(summary):
    tiles = st.columns(4)
    tiles[0].metric("Recorded pickups", format_metric(summary.get("trip_count"), "{:,}"))
    tiles[1].metric("Pickups per hour", format_metric(summary.get("avg_trips_per_hour"), "{:,.1f}"))
    tiles[2].metric("Mean base fare", format_metric(summary.get("avg_base_fare"), "${:,.2f}"))
    tiles[3].metric("Mean trip duration", format_metric(summary.get("avg_trip_duration_minutes"), "{:,.1f} min"))
    st.caption(
        f"Matching hours {summary['eligible_hours']:,} · "
        f"Valid fare trips {summary['fare_trip_count']:,} · "
        f"Valid duration trips {summary['duration_trip_count']:,}"
    )


def render_weather(result, filters):
    summary = result["summary"]
    comparison = result.get("comparisons") or {}
    observed, requested = summary.get("weather_observed_hours"), summary.get("requested_hours")
    if requested is not None and observed is not None:
        st.caption(f"Hours with weather observations: {observed:,} / {requested:,}")
    if requested and not observed:
        st.info("No weather observations in the selected range. Trips and fares are still available under All weather.")
    elif summary.get("weather_zone_hours_complete") is False:
        st.info("Some zone-hours are missing weather observations.")
    if not summary.get("fare_trip_count"):
        st.info("No valid base-fare trips for the current filters.")
    if comparison.get("status") == "unavailable":
        code = (comparison.get("error") or {}).get("code")
        st.warning("Comparison group unavailable. " + ERRORS.get(code, "Adjust the filters and try again."))
    if summary.get("fare_trip_count") or (comparison.get("summary") or {}).get("fare_trip_count"):
        st.plotly_chart(
            weather_fare_chart(summary, comparison, weather_class=filters["weather_class"]),
            width="stretch",
        )


def download_results(rows, filters):
    df = pd.DataFrame(rows)
    if df.empty:
        return
    # Keep the effective scope with the exported table.
    df["date_start"] = filters["date_start"]
    df["date_end"] = filters["date_end"]
    df["service_filter"] = filters["service"]
    df["hours_filter"] = ",".join(str(hour) for hour in filters["hours"])
    df["day_types_filter"] = ",".join(filters.get("day_types", []))
    df["borough_filter"] = filters.get("borough", "")
    df["zone_ids_filter"] = ",".join(map(str, filters.get("zone_ids", [])))
    df["weather_class_filter"] = filters["weather_class"]
    st.download_button(
        "Download zone results (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
        file_name="nyc_zone_summary.csv", mime="text/csv",
    )


def render_dashboard(result, filters, geometry):
    meta = result["meta"]
    if meta["status"] == "error":
        error = meta.get("error") or {}
        st.error(ERRORS.get(error.get("code"), error.get("message", "Query failed. Adjust the filters and try again.")))
        return

    summary = result["summary"]
    heading = (
        f"{filters['date_start']} to {filters['date_end']} · {SERVICE[filters['service']]} · "
        f"{filters['hours'][0]:02d}:00–{filters['hours'][-1] + 1:02d}:00 · {WEATHER[filters['weather_class']]}"
    )
    st.caption(heading)
    state = meta["status"]
    if state in EMPTY_STATES:
        st.info(EMPTY_STATES[state])
    elif state == "low_sample":
        st.warning(f"Only {summary['trip_count']} recorded pickups match. Interpret the results with the small sample in mind.")

    render_metrics(summary)
    zone_tab, time_tab, weather_tab = st.tabs(
        ["Pickup zones", "Time Analysis", "Weather & fares"], key="dashboard_panel", on_change="rerun",
    )
    with zone_tab:
        rows = result["zone_table"]
        if rows and summary["eligible_hours"]:
            with st.container(key="pickup-zone-map", gap=None):
                st.plotly_chart(zone_map(rows, geometry), width="stretch")
                st.html(PICKUP_MAP_BOROUGH, unsafe_allow_javascript=True)
            download_results(rows, filters)
            with st.expander("View zone details"):
                st.dataframe(
                    pd.DataFrame(rows)[["zone_id", "zone_name", "trip_count", "eligible_hours",
                                        "avg_trips_per_hour", "avg_base_fare", "fare_trip_count"]],
                    hide_index=True, width="stretch",
                )
        else:
            st.info("No zone data to show for the current filters.")
    if time_tab.open:
        with time_tab:
            render_time_analysis(filters, meta["coverage"])
    with weather_tab:
        render_weather_impact(filters, geometry)
        with st.expander("Quick unadjusted base-fare comparison"):
            render_weather(result, filters)
    if result.get("insights"):
        english = load_insight_text()
        with st.expander("Historical notes"):
            for insight in result["insights"]:
                text = english.get(insight["id"])
                if text is None:
                    continue
                st.markdown(f"**{text['title']}**")
                st.write(text["text"])
                st.caption(text["scope"])


def render_dashboard_page():
    st.html(DASHBOARD_STYLES)
    st.title("NYC Taxi Operations Dashboard")
    st.caption("NYC local pickup time · Five boroughs · NYC TLC historical trips")
    geometry, zones = load_zones()
    submitted, filters = filters_sidebar(zones)
    if submitted or "dashboard" not in st.session_state:
        if filters is None:
            st.warning("Select a start and end date and a pickup window longer than zero hours.")
        else:
            with st.spinner("Querying trip summaries…"):
                st.session_state.dashboard = (filters, get_dashboard_data(filters))
    if "dashboard" in st.session_state:
        active_filters, result = st.session_state.dashboard
        render_dashboard(result, active_filters, geometry)


def main():
    st.set_page_config(layout="wide")
    st.navigation(
        [
            st.Page(render_homepage, title="Home", default=True),
            st.Page(render_dashboard_page, title="NYC Taxi Operations", url_path="dashboard"),
        ],
        position="top",
    ).run()


if __name__ == "__main__":
    main()
