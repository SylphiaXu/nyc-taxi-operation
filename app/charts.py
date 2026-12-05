"""Plotly figures for the PostgreSQL dashboard service's JSON payload."""

import math
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots


BOROUGH_ZOOM = Path(__file__).with_name("pickup_map_borough.html")


NAVY = "#142e3d"
TEAL = "#086f67"
AMBER = "#c77b25"
MUTED = "#536974"
GRID = "#dce6e7"
UNAVAILABLE = "#e9edef"
WEATHER_LABELS = {
    "all": "All weather",
    "rain": "Rain",
    "dry": "Dry",
    "other_precipitation": "Other precipitation",
}


def _layout(figure, height):
    figure.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=8, r=12, t=16, b=14),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(color=NAVY, family="Arial, sans-serif", size=13),
        hoverlabel=dict(bgcolor=NAVY, font_color="white"),
    )


def borough_zoom_html(container_key, *, tooltip="pickup"):
    """Hover enlargement, click-to-zoom and right-click reset for the zone map in st.container(key=container_key).

    tooltip="pickup" reads zone_map's customdata tuples; "html" shows each zone's customdata hover text.
    """
    return (
        BOROUGH_ZOOM.read_text(encoding="utf-8")
        .replace("__MAP_KEY__", container_key)
        .replace("__TOOLTIP__", tooltip)
    )


def zone_map(zone_table, geojson):
    """Map pickups per eligible hour on B's WGS84 zone features."""
    rows = {int(row["zone_id"]): row for row in zone_table}
    features = {int(feature["properties"]["zone_id"]): feature for feature in geojson["features"]}
    observed = []
    unavailable = []
    for zone_id in features:
        row = rows.get(zone_id)
        rate = row.get("avg_trips_per_hour") if row else None
        if rate is not None and math.isfinite(rate):
            observed.append(zone_id)
        else:
            unavailable.append(zone_id)

    figure = go.Figure()
    if unavailable:
        labels = []
        for zone_id in unavailable:
            props = features[zone_id]["properties"]
            if zone_id not in rows:
                reason = "Outside the selection"
            elif rows[zone_id].get("eligible_hours") == 0:
                reason = "No eligible hours"
            else:
                reason = "Rate unavailable"
            labels.append((props["zone_name"], props["borough"], reason))
        figure.add_trace(go.Choroplethmap(
            name="Unavailable",
            geojson={"type": "FeatureCollection", "features": [features[zone_id] for zone_id in unavailable]},
            featureidkey="properties.zone_id",
            locations=unavailable,
            z=[1] * len(unavailable),
            zmin=0,
            zmax=1,
            colorscale=[(0, UNAVAILABLE), (1, UNAVAILABLE)],
            showscale=False,
            customdata=labels,
            marker=dict(line=dict(color="#bac5cc", width=0.7)),
            hoverinfo="none",
        ))
    if observed:
        rates = [rows[zone_id]["avg_trips_per_hour"] for zone_id in observed]
        labels = [
            (
                features[zone_id]["properties"]["zone_name"], features[zone_id]["properties"]["borough"],
                rows[zone_id].get("trip_count"), rows[zone_id].get("eligible_hours"),
                rows[zone_id].get("fare_trip_count"),
            )
            for zone_id in observed
        ]
        figure.add_trace(go.Choroplethmap(
            name="Pickups per eligible hour",
            geojson={"type": "FeatureCollection", "features": [features[zone_id] for zone_id in observed]},
            featureidkey="properties.zone_id",
            locations=observed,
            z=rates,
            zmin=0,
            zmax=max(rates) or 1,
            colorscale=[(0, "#e0f3ef"), (0.45, "#55aca0"), (1, "#075869")],
            colorbar=dict(
                title=dict(text="Pickups per<br>eligible hour", font=dict(size=18)),
                tickfont=dict(size=16),
                thickness=13,
                len=0.67,
            ),
            customdata=labels,
            marker=dict(line=dict(color="#f8fbfa", width=0.7)),
            hoverinfo="none",
        ))
    _layout(figure, 430)
    figure.update_layout(
        margin=dict(l=0, r=0, t=0, b=0),
        map=dict(style="white-bg", center=dict(lat=40.71, lon=-73.98), zoom=8.45),
        showlegend=False,
    )
    return figure


def hourly_chart(hourly_profile):
    """Plot the service's hourly pickup rate and valid duration and fare counts."""
    rows = {int(row["pickup_hour"]): row for row in hourly_profile}
    hours = list(range(min(rows), max(rows) + 1)) if rows else []
    values = [rows.get(hour, {}) for hour in hours]
    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.6, 0.4], vertical_spacing=0.14)
    figure.add_trace(go.Scatter(
        x=hours,
        y=[value.get("avg_trips_per_hour") for value in values],
        mode="lines+markers",
        name="Pickups per eligible hour",
        line=dict(color=TEAL, width=3),
        marker=dict(size=7, line=dict(color="white", width=1)),
        customdata=[(value.get("trip_count"), value.get("eligible_hours")) for value in values],
        hovertemplate=(
            "%{y:,.2f} pickups per eligible hour"
            "<br>%{customdata[0]:,.0f} pickups · %{customdata[1]:,.0f} eligible hours<extra></extra>"
        ),
        showlegend=False,
    ), row=1, col=1)
    for key, label, color in (
        ("duration_trip_count", "Valid durations", NAVY),
        ("fare_trip_count", "Valid base fares", AMBER),
    ):
        figure.add_trace(go.Bar(
            x=hours,
            y=[value.get(key) for value in values],
            name=label,
            marker_color=color,
            hovertemplate=f"{label} %{{y:,.0f}}<extra></extra>",
        ), row=2, col=1)

    _layout(figure, 410)
    figure.update_layout(
        barmode="group",
        bargap=0.32,
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=-0.29, x=0),
        margin=dict(l=12, r=12, t=12, b=68),
    )
    figure.update_xaxes(showgrid=False, hoverformat="02d")
    tick_hours = hours[::2] if len(hours) > 16 else hours
    figure.update_xaxes(
        title_text="New York pickup hour",
        tickmode="array",
        tickvals=tick_hours,
        ticktext=[f"{hour:02d}:00" for hour in tick_hours],
        row=2,
        col=1,
    )
    figure.update_yaxes(rangemode="tozero", gridcolor=GRID, zerolinecolor=GRID, separatethousands=True)
    figure.update_yaxes(title_text="Pickups / hour", row=1, col=1)
    figure.update_yaxes(title_text="Valid samples", row=2, col=1)
    return figure


def weather_fare_chart(summary, comparison=None, *, weather_class="all"):
    """Plot mean base fares for the selected and optional comparison cohorts."""
    cohorts = [("Selected", weather_class, summary, TEAL)]
    if comparison and comparison.get("summary"):
        comparison_weather = comparison.get("filters", {}).get("weather_class", "all")
        cohorts.append(("Comparison", comparison_weather, comparison["summary"], AMBER))

    labels = []
    amounts = []
    colors = []
    detail = []
    for role, cohort_weather, metrics, color in cohorts:
        count = metrics.get("fare_trip_count")
        sample = f"n = {count:,} valid fares" if count is not None else "Sample count unavailable"
        labels.append(f"{role} · {WEATHER_LABELS[cohort_weather]}<br>{sample}")
        amount = metrics.get("avg_base_fare")
        amounts.append(amount if amount is not None and math.isfinite(amount) else None)
        colors.append(color)
        detail.append((count, metrics.get("eligible_hours")))

    figure = go.Figure(go.Bar(
        x=labels,
        y=amounts,
        marker_color=colors,
        text=[f"${amount:,.2f}" if amount is not None else "" for amount in amounts],
        textposition="outside",
        cliponaxis=False,
        customdata=detail,
        hovertemplate=(
            "<b>Average base fare $%{y:,.2f}</b>"
            "<br>%{customdata[0]:,.0f} valid fares · %{customdata[1]:,.0f} eligible hours<extra></extra>"
        ),
    ))
    _layout(figure, 310)
    figure.update_layout(bargap=0.58, margin=dict(l=12, r=12, t=20, b=18))
    figure.update_xaxes(showgrid=False, tickfont=dict(color=MUTED))
    figure.update_yaxes(title_text="Average base fare", tickprefix="$", rangemode="tozero", gridcolor=GRID)
    return figure
