"""Visualize weather associations in B's taxi zones."""

import math
from collections import defaultdict
from html import escape
from statistics import quantiles

import plotly.graph_objects as go
from plotly.colors import sample_colorscale

from app.charts import GRID, MUTED, NAVY, UNAVAILABLE, _layout


IMPACT_METRICS = {
    "pickup_change_pct": {
        "label": "Pickup rate change (%)",
        "target": "pickup_target",
        "baseline": "pickup_baseline",
        "support": "pickup_status",
        "unit": "%",
        "format": ".1f",
        "scale_floor": 1,
    },
    "fare_change_usd": {
        "label": "Average base fare change (USD)",
        "target": "fare_target",
        "baseline": "fare_baseline",
        "support": "fare_status",
        "unit": "$",
        "format": ".2f",
        "scale_floor": 0.05,
    },
    "duration_change_min": {
        "label": "Average trip duration change (min)",
        "target": "duration_target",
        "baseline": "duration_baseline",
        "support": "duration_status",
        "unit": " min",
        "format": ".1f",
        "scale_floor": 0.1,
    },
}
COLORSCALE = [[0, "#dc9b66"], [0.5, "#f5f4ed"], [1, "#589ac4"]]
PARENT_COLOR = "#dce6ee"
UNAVAILABLE_LABELS = {
    "no_overlap": "No comparable weather and reference strata",
    "low_sample": "Insufficient matched exposure or valid samples",
    "zero_baseline": "The reference pickup rate is zero",
}


def _finite(value):
    return value is not None and math.isfinite(value)


def _scores(rows, metric):
    support = IMPACT_METRICS[metric]["support"]
    return {
        row["zone_id"]: row[metric]
        for row in rows
        if row.get(support) == "ok" and _finite(row.get(metric))
    }


def _scale_edge(scores, metric, *, robust=True):
    magnitudes = [abs(value) for value in scores.values()]
    # Limit the influence of a few extreme zones when enough estimates are available.
    if robust and len(magnitudes) >= 20:
        edge = quantiles(magnitudes, n=20, method="inclusive")[-1]
    else:
        edge = max(magnitudes, default=0)
    return max(IMPACT_METRICS[metric]["scale_floor"], edge)


def _delta(value, metric):
    spec = IMPACT_METRICS[metric]
    sign = "+" if value > 0 else "−" if value < 0 else ""
    number = format(abs(value), spec["format"])
    return f"{sign}${number}" if spec["unit"] == "$" else f"{sign}{number}{spec['unit']}"


def _paired(row, target, baseline, pattern):
    return " / ".join(
        pattern.format(row[key]) if _finite(row.get(key)) else "—"
        for key in (target, baseline)
    )


def _zone_hover(row, metric, score):
    name = escape(str(row["zone_name"]))
    borough = escape(str(row["borough"]))
    details = [
        f"<b>{name}</b> · {borough} · Zone {row['zone_id']}",
        (
            f"<b>{IMPACT_METRICS[metric]['label']} {_delta(score, metric)}</b>"
            if score is not None else UNAVAILABLE_LABELS.get(
                row.get(IMPACT_METRICS[metric]["support"]), "Comparison unavailable"
            )
        ),
        "<br><b>Selected weather / matched reference</b>",
        f"Pickups per eligible zone-service hour: {_paired(row, 'pickup_target', 'pickup_baseline', '{:,.2f}')}",
        f"Average base fare: {_paired(row, 'fare_target', 'fare_baseline', '${:,.2f}')}",
        f"Average trip duration: {_paired(row, 'duration_target', 'duration_baseline', '{:,.1f} min')}",
        "<br><b>Observed counts in matched strata</b>",
        f"Pickups: {_paired(row, 'target_pickups', 'baseline_pickups', '{:,.0f}')}"
        f" · {_paired(row, 'target_hours', 'baseline_hours', '{:,.0f}')} zone-service hours",
        f"Valid base fares: {_paired(row, 'target_fare_count', 'baseline_fare_count', '{:,.0f}')}"
        f" · {_paired(row, 'fare_target_hours', 'fare_baseline_hours', '{:,.0f}')} zone-service hours",
        f"Valid durations: {_paired(row, 'target_duration_count', 'baseline_duration_count', '{:,.0f}')}"
        f" · {_paired(row, 'duration_target_hours', 'duration_baseline_hours', '{:,.0f}')} zone-service hours",
        f"Hours before matching: {_paired(row, 'target_observed_hours', 'baseline_observed_hours', '{:,.0f}')}",
    ]
    return "<br>".join(details)


def _color(score, edge):
    if score is None:
        return UNAVAILABLE
    clipped = min(edge, max(-edge, score))
    return sample_colorscale(COLORSCALE, [0.5 + 0.5 * clipped / edge])[0]


def impact_map(rows, geojson, metric, *, custom_hover=False):
    """Map a signed change on B's WGS84 taxi zones, with gray unavailable areas.

    custom_hover=True turns off Plotly's hover label so the app's borough-zoom script
    (app/pickup_map_borough.html) can show the same text beside the enlarged zone.
    """
    scores = _scores(rows, metric)
    edge = _scale_edge(scores, metric)
    low = "≤" if min(scores.values(), default=0) < -edge else ""
    high = "≥" if max(scores.values(), default=0) > edge else ""
    rows_by_id = {row["zone_id"]: row for row in rows}
    features = {int(feature["properties"]["zone_id"]): feature for feature in geojson["features"]}
    figure = go.Figure()
    for available in (False, True):
        ids = [zone_id for zone_id in features if (zone_id in scores) == available]
        if not ids:
            continue
        hover = []
        for zone_id in ids:
            if zone_id in rows_by_id:
                hover.append(_zone_hover(rows_by_id[zone_id], metric, scores.get(zone_id)))
            else:
                props = features[zone_id]["properties"]
                hover.append(f"<b>{escape(props['zone_name'])}</b> · {escape(props['borough'])}<br>Outside the selection")
        figure.add_trace(go.Choroplethmap(
            name="Supported change" if available else "Unavailable",
            geojson={"type": "FeatureCollection", "features": [features[zone_id] for zone_id in ids]},
            featureidkey="properties.zone_id",
            locations=ids,
            z=[scores[zone_id] for zone_id in ids] if available else [0] * len(ids),
            zmin=-edge,
            zmax=edge,
            colorscale=COLORSCALE if available else [(0, UNAVAILABLE), (1, UNAVAILABLE)],
            showscale=available,
            colorbar=dict(
                title=dict(text=IMPACT_METRICS[metric]["label"], side="top"),
                orientation="h",
                tickvals=[-edge, 0, edge],
                ticktext=[low + _delta(-edge, metric), _delta(0, metric), high + _delta(edge, metric)],
                x=0.5,
                xanchor="center",
                y=-0.07,
                len=0.77,
                thickness=12,
            ),
            marker=dict(line=dict(color="#ffffff" if available else "#bdc7d2", width=0.6)),
            customdata=hover,
            **({"hoverinfo": "none"} if custom_hover else {"hovertemplate": "%{customdata}<extra></extra>"}),
        ))
    _layout(figure, 520)
    figure.update_layout(
        margin=dict(l=0, r=0, t=0, b=65),
        map=dict(style="white-bg", center=dict(lat=40.71, lon=-73.98), zoom=8.45),
        showlegend=False,
    )
    return figure


def impact_treemap(rows, metric):
    """Group zones by borough, sized by observed pickups in the matched weather cohort."""
    scores = _scores(rows, metric)
    edge = _scale_edge(scores, metric)
    boroughs = defaultdict(list)
    for row in rows:
        if (row.get("target_pickups") or 0) > 0:
            boroughs[row["borough"]].append(row)
    figure = go.Figure()
    _layout(figure, 540)
    if not boroughs:
        figure.add_annotation(text="No weather-side pickups to display", showarrow=False, x=0.5, y=0.5)
        figure.update_xaxes(visible=False)
        figure.update_yaxes(visible=False)
        return figure

    def branch_hover(label):
        return f"<b>{escape(label)}</b><br>%{{value:,.0f}} pickups in matched weather hours<extra></extra>"

    total = sum(row["target_pickups"] for members in boroughs.values() for row in members)
    nodes = [("nyc", "NYC pickup zones", "", total, PARENT_COLOR, branch_hover("NYC pickup zones"))]
    for borough, members in sorted(boroughs.items()):
        parent = f"borough:{borough}"
        size = sum(row["target_pickups"] for row in members)
        nodes.append((parent, borough, "nyc", size, PARENT_COLOR, branch_hover(borough)))
        for row in sorted(members, key=lambda item: (-item["target_pickups"], item["zone_id"])):
            zone_id = row["zone_id"]
            score = scores.get(zone_id)
            nodes.append((
                f"zone:{zone_id}", row["zone_name"], parent, row["target_pickups"], _color(score, edge),
                _zone_hover(row, metric, score) + "<extra></extra>",
            ))

    ids, labels, parents, values, colors, hover = zip(*nodes)
    figure.add_trace(go.Treemap(
        ids=ids,
        labels=labels,
        parents=parents,
        values=values,
        branchvalues="total",
        marker=dict(colors=colors, line=dict(color="white", width=1.2)),
        insidetextfont=dict(color=NAVY),
        tiling=dict(pad=2),
        texttemplate="%{label}<br>%{value:,.0f} pickups",
        hovertemplate=hover,
        pathbar=dict(visible=True),
    ))
    figure.update_layout(margin=dict(l=4, r=4, t=22, b=8), uniformtext=dict(minsize=11, mode="hide"))
    return figure


def impact_bars(rows, metric, *, limit=14):
    """Show the largest supported absolute changes as a signed zone ranking."""
    scores = _scores(rows, metric)
    ranked = sorted(
        (row for row in rows if row["zone_id"] in scores),
        key=lambda row: (-abs(scores[row["zone_id"]]), row["zone_id"]),
    )[:limit]
    selected = [scores[row["zone_id"]] for row in ranked]
    edge = _scale_edge(scores, metric)
    full_edge = _scale_edge(scores, metric, robust=False)
    figure = go.Figure(go.Bar(
        orientation="h",
        x=selected,
        y=[f"{row['zone_name']} ({row['zone_id']})" for row in ranked],
        marker_color=[_color(score, edge) for score in selected],
        text=[_delta(score, metric) for score in selected],
        textposition="outside",
        textfont=dict(color=NAVY),
        cliponaxis=False,
        customdata=[_zone_hover(row, metric, value) for row, value in zip(ranked, selected)],
        hovertemplate="%{customdata}<extra></extra>",
    ))
    _layout(figure, max(270, 40 * len(ranked) + 100))
    figure.update_xaxes(
        title=IMPACT_METRICS[metric]["label"], range=[-full_edge * 1.24, full_edge * 1.24],
        gridcolor=GRID, zerolinecolor=MUTED,
    )
    figure.update_yaxes(autorange="reversed", automargin=True)
    return figure
