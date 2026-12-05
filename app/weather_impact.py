"""Interactive weather comparisons using the shared calendar and pickup zones."""

import pandas as pd
import streamlit as st

from app.charts import borough_zoom_html
from app.weather_charts import IMPACT_METRICS, impact_bars, impact_map, impact_treemap
from src.services.weather_impact import get_weather_impact


CONDITIONS = {
    "higher_intensity_rain": "Moderate or heavy rain · ≥2.5 mm/h",
    "all_rain": "All rain · ≥0.1 mm/h",
    "light_rain": "Light rain · 0.1 to <2.5 mm/h",
    "moderate_rain": "Moderate rain · 2.5 to <7.6 mm/h",
    "heavy_rain": "Heavy rain · ≥7.6 mm/h",
    "snow": "Snowfall · includes rain mixed with snow",
    "other_precipitation": "Other precipitation",
    "cold_dry": "Freezing and dry · ≤0 °C",
    "hot_dry": "Hot and dry · ≥30 °C",
    "windy_dry": "Windy and dry · ≥30 km/h",
}
BASELINES = {
    "dry": "No precipitation",
    "mild_dry": "Mild, less windy, no precipitation",
}
READOUT = {
    "pickup_change_pct": "Pickup-rate change (%)",
    "fare_change_usd": "Base-fare change (USD)",
    "duration_change_min": "Trip-duration change (min)",
}
REVIEW = {
    "date_start": "2025-01-01",
    "date_end": "2025-12-31",
    "service": "yellow",
    "hours": list(range(24)),
    "day_types": ["Weekday", "Weekend"],
    "nyc_only": True,
}
TABLE_COLUMNS = {
    "zone_name": "Pickup zone",
    "borough": "Borough",
    "target_hours": "Matched weather hours",
    "baseline_hours": "Matched reference hours",
    "target_pickups": "Weather pickups",
    "baseline_pickups": "Reference pickups",
    "pickup_target": "Weather pickups per hour",
    "pickup_baseline": "Standardized reference pickups per hour",
    "pickup_change_pct": "Pickup-rate change (%)",
    "target_fare_count": "Weather valid base fares",
    "baseline_fare_count": "Reference valid base fares",
    "fare_target": "Weather mean base fare (USD)",
    "fare_baseline": "Standardized reference base fare (USD)",
    "fare_change_usd": "Base-fare change (USD)",
    "target_duration_count": "Weather valid durations",
    "baseline_duration_count": "Reference valid durations",
    "duration_target": "Weather mean duration (min)",
    "duration_baseline": "Standardized reference duration (min)",
    "duration_change_min": "Trip-duration change (min)",
}


def _scope_description(scope):
    service = {"yellow": "Yellow taxi", "green": "Green taxi", "all": "Yellow and Green taxis"}
    days = ", ".join(scope.get("day_types") or ["All day types"])
    if scope.get("borough"):
        area = scope["borough"]
    else:
        area = "NYC five boroughs"
    if scope.get("zone_ids"):
        area += f" · {len(scope['zone_ids'])} selected pickup zones"
    hours = scope["hours"]
    return (
        f"{scope['date_start']} to {scope['date_end']} · {service[scope['service']]} · "
        f"{hours[0]:02d}:00–{hours[-1] + 1:02d}:00 New York time · {days} · {area}"
    )


def _zone_evidence(rows):
    joint = [row for row in rows if row["pickup_change_pct"] is not None and row["fare_change_usd"] is not None]
    higher_pickups = [row["pickup_change_pct"] for row in rows if row["pickup_change_pct"] is not None]
    higher_fares = [row["fare_change_usd"] for row in rows if row["fare_change_usd"] is not None]
    if not joint:
        return
    tiles = st.columns(3)
    tiles[0].metric("Higher pickup rate", f"{sum(value > 0 for value in higher_pickups)}/{len(higher_pickups)} zones")
    tiles[1].metric("Higher mean base fare", f"{sum(value > 0 for value in higher_fares)}/{len(higher_fares)} zones")
    tiles[2].metric(
        "Higher in both",
        f"{sum(row['pickup_change_pct'] > 0 and row['fare_change_usd'] > 0 for row in joint)}/{len(joint)} zones",
    )
    st.caption("Each denominator includes only zones with the relevant matched estimates.")


def _export(rows, scope, meta):
    frame = pd.DataFrame(rows)
    for name, value in scope.items():
        frame[f"filter_{name}"] = ",".join(map(str, value)) if isinstance(value, list) else value
    frame["condition"] = meta["condition"]
    frame["baseline"] = meta["baseline"]
    st.download_button(
        "Download weather comparison CSV",
        frame.to_csv(index=False).encode("utf-8-sig"),
        file_name="nyc_weather_comparison_by_zone.csv",
        mime="text/csv",
    )


def _render_report(report, scope, geometry):
    meta, rows = report["meta"], report["zones"]
    if meta["status"] == "error":
        st.error(meta["error"]["message"])
        return

    st.subheader(f"{CONDITIONS[meta['condition']]} vs. {BASELINES[meta['baseline']]}")
    st.caption(_scope_description(scope))
    requested = meta["requested_zone_service_hours"]
    observed = meta["observed_zone_service_hours"]
    st.caption(f"Weather observed for {observed:,} of {requested:,} selected zone–taxi-type hours.")
    if observed < requested:
        st.warning("Some selected zone-hours lack weather observations. Those hours are excluded.")
    if not rows:
        st.info("No NYC pickup zones are available in this selection.")
        return

    if meta["status"] == "no_data":
        st.info("This selection has no matched weather and reference hours. Try a longer date range or a more common condition.")
    target_observed = sum(row["target_observed_hours"] for row in rows)
    target_matched = sum(row["target_hours"] for row in rows)
    st.caption(
        f"{target_matched:,} of {target_observed:,} zone–taxi-type hours with the selected condition "
        "have comparable reference hours."
    )
    _zone_evidence(rows)
    metric = st.selectbox(
        "Map and chart outcome", list(IMPACT_METRICS), format_func=READOUT.get,
        key="weather_impact_metric",
    )
    estimable = sum(row[metric] is not None for row in rows)
    if not estimable and meta["status"] != "no_data":
        st.info("The matching samples are too small for this outcome. Try a longer period or another weather condition.")

    st.markdown("#### Where the change occurs")
    st.caption(
        f"{estimable:,} of {len(rows):,} selected zones have an estimate. "
        "Blue shows an increase from the matched reference. Orange shows a decrease. "
        "Gray means an estimate is unavailable or the zone is outside the selection."
    )
    with st.container(key="weather-zone-map", gap=None):
        st.plotly_chart(
            impact_map(rows, geometry, metric, custom_hover=True), width="stretch", key="weather_impact_map",
        )
        st.html(borough_zoom_html("weather-zone-map", tooltip="html"), unsafe_allow_javascript=True)

    st.markdown("#### Weather comparison by borough and pickup zone")
    st.caption(
        "Rectangle area shows recorded pickups in matched weather hours. Color shows the selected change. "
        "Select a borough to expand it and hover over a zone for its matched samples."
    )
    if any(row["target_pickups"] > 0 for row in rows):
        st.plotly_chart(impact_treemap(rows, metric), width="stretch", key="weather_impact_treemap")
    else:
        st.info("There are no matched pickups to size the treemap.")

    if estimable:
        st.markdown("#### Largest differences by pickup zone")
        st.plotly_chart(impact_bars(rows, metric), width="stretch", key="weather_impact_bars")

    with st.expander("View underlying zone estimates and sample counts"):
        frame = pd.DataFrame(rows)[list(TABLE_COLUMNS)].rename(columns=TABLE_COLUMNS)
        for column in ("pickup_target", "pickup_baseline", "pickup_change_pct", "fare_target", "fare_baseline",
                       "fare_change_usd", "duration_target", "duration_baseline", "duration_change_min"):
            label = TABLE_COLUMNS[column]
            frame[label] = pd.to_numeric(frame[label], errors="coerce").round(2)
        st.dataframe(frame, hide_index=True, width="stretch")
    _export(rows, scope, meta)


def render_weather_impact(filters, geometry):
    st.subheader("Weather, pickup activity and fares")
    st.write(
        "For each NYC pickup zone, compare weather and reference hours in the same month, local hour, "
        "day type and taxi type. "
        "Switch the map between pickups per hour, mean base fare and time in the taxi."
    )
    with st.form("weather_impact_controls"):
        columns = st.columns(2)
        view = columns[0].selectbox("Period and location", ["Use dashboard filters", "2025 Yellow taxi review example"])
        condition = columns[1].selectbox("Weather condition", list(CONDITIONS), format_func=CONDITIONS.get)
        submitted = st.form_submit_button("Run weather comparison", type="primary")

    scope = (
        REVIEW if view == "2025 Yellow taxi review example"
        else {key: value for key, value in filters.items() if key not in {"weather_class", "compare_to"}}
    )
    request = (scope, condition)
    if submitted:
        with st.spinner("Matching weather and reference hours…"):
            st.session_state.weather_impact = (request, get_weather_impact(scope, condition))
    previous = st.session_state.get("weather_impact")
    if previous is not None and previous[0] == request:
        _render_report(previous[1], scope, geometry)
    else:
        st.caption(_scope_description(scope))

    with st.expander("How to interpret this comparison"):
        st.write(
            "Pickups are completed trips recorded by TLC. Trip duration is elapsed time after pickup. "
            "These records contain no ride requests, passenger wait times or count of available taxis."
        )
        st.write(
            "Mean base fare uses valid fare records. Differences can reflect trip length, traffic and fare-type mix. "
            "The matched results describe associations in the selected sample."
        )
        st.write(
            "Rain-only categories exclude hours with any snowfall. The all-rain and moderate-or-heavy choices "
            "overlap the individual rain tiers. Freezing, hot and windy comparisons use dry hours, with a "
            "reference above 0 °C and below 30 °C and less than 30 km/h wind."
        )
