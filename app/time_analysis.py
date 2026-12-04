"""Calendar, daily rhythm, and activity–duration views for the time tab."""

import calendar
from collections import defaultdict
from datetime import date

import plotly.graph_objects as go
import streamlit as st

from app.charts import AMBER, GRID, MUTED, NAVY, TEAL, UNAVAILABLE
from src.database.queries import CoverageError
from src.services.time_analysis import get_time_rows


HOURS = range(24)
WEEKDAYS = list(calendar.day_abbr)
TOTALS = ("eligible_hours", "trip_count", "duration_trip_count", "duration_minutes_sum")
METRICS = {
    "Pickups / hour": ("trip_count", "eligible_hours", "#e5f4f0", "#0b625f"),
    "Mean trip minutes": ("duration_minutes_sum", "duration_trip_count", "#ecf0f9", "#3e568d"),
}
PICKUPS, DURATION = METRICS
INSPECTED = "time_inspected_date"
MONTH = "time_calendar_month"
METRIC = "time_calendar_metric"
MONTH_WIDGET = "time_calendar_month_widget"
METRIC_WIDGET = "time_calendar_metric_widget"


def _aggregate(rows, key):
    groups = defaultdict(lambda: dict.fromkeys(TOTALS, 0))
    for row in rows:
        totals = groups[key(row)]
        for field in TOTALS:
            totals[field] += row[field]
    return groups


def _rate(row, metric):
    numerator, denominator, _, _ = METRICS[metric]
    return row[numerator] / row[denominator] if row and row[denominator] else None


def _display(value):
    return "—" if value is None else f"{value:,.1f}"


def _month_dates(month):
    first = date.fromisoformat(f"{month}-01")
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    return first, last


def _available_months(filters, coverage):
    selected = filters.get("service", "all")
    if selected in (None, "all"):
        selected = ("green", "yellow")
    elif isinstance(selected, str):
        selected = (selected,)
    by_service = coverage.get("source_months", {})
    months = sorted(set.intersection(*(set(by_service.get(service, ())) for service in selected)))
    return months or [str(filters["date_start"])[:7]]


@st.cache_data(ttl=300, show_spinner=False)
def _time_rows(filters, start_date, end_date):
    return get_time_rows(filters, start_date, end_date)


def _read_rows(filters, first, last):
    predicates = {key: value for key, value in filters.items()
                  if key not in ("date_start", "date_end", "hours", "view", "compare_to")}
    try:
        return _time_rows(predicates, str(first), str(last))
    except CoverageError as error:
        st.warning(str(error))
    except (RuntimeError, ValueError):
        st.warning("Time background is unavailable. Check the warehouse setup and the applied dates.")
    return None


def _calendar_style(days, totals, metric, maximum, inspected, start, end):
    _, _, light, dark = METRICS[metric]
    styles = ["""
        .st-key-time-calendar {overflow-x:auto; padding:0.15rem 0.15rem 0.35rem;}
        .st-key-time-calendar [data-testid='stHorizontalBlock'] {flex-wrap:nowrap; min-width:395px; gap:.35rem;}
        .st-key-time-calendar [data-testid='stColumn'] {min-width:0;}
        .st-key-time-calendar [data-testid='stButton'] button {
            min-height:3.5rem; padding:.2rem .15rem; border-radius:.5rem; font-size:.9rem;
        }
        .st-key-time-calendar [data-testid='stButton'] button:hover {outline:2px solid #688a8a;}
        .st-key-time-calendar [data-testid='stButton'] button:focus-visible {outline:2px solid #172d45;}
    """]
    for day in days:
        value = _rate(totals.get(day.isoformat()), metric)
        fraction = (value / maximum) ** 0.65 if value is not None else 0
        if value is None:
            background = UNAVAILABLE
        else:
            background = f"color-mix(in srgb, {dark} {fraction:.1%}, {light})"
        color = "#fff" if fraction >= 0.72 else NAVY
        border = NAVY if day == inspected else AMBER if start <= day <= end else background
        styles.append(
            f".st-key-time-day-{day.isoformat()} button {{"
            f"background:{background};color:{color};border:2px solid {border};}}"
        )
    return "<style>" + "".join(styles) + "</style>"


def _select_day(day):
    st.session_state[INSPECTED] = day


def _propose_date(day):
    st.session_state["dashboard_pickup_dates"] = (day, day)
    st.session_state["time_date_proposed"] = True


def _calendar(first, last, totals, metric, maximum, inspected, start, end):
    days = [first.replace(day=number) for number in range(1, last.day + 1)]
    st.html(_calendar_style(days, totals, metric, maximum, inspected, start, end))
    with st.container(key="time-calendar", gap="small"):
        for col, weekday in zip(st.columns(7, gap="small"), WEEKDAYS):
            col.caption(weekday)
        for week in calendar.Calendar().monthdatescalendar(first.year, first.month):
            for col, day in zip(st.columns(7, gap="small"), week):
                if day.month != first.month:
                    continue
                row = totals.get(day.isoformat())
                value = _display(_rate(row, metric))
                col.button(
                    f"**{day.day}**  \n{value}", key=f"time-day-{day.isoformat()}",
                    help=f"{day:%a, %b %d} · {value} {metric.lower()}", width="stretch",
                    on_click=_select_day, args=(day,),
                )
    st.caption("Gold border · applied dates     Dark border · inspected date     Gray · unavailable")


def _chart_layout(figure, height):
    figure.update_layout(
        template="plotly_white", height=height, paper_bgcolor="white", plot_bgcolor="white",
        margin=dict(l=15, r=18, t=12, b=50), font=dict(color=NAVY, size=13),
        hoverlabel=dict(bgcolor=NAVY, font_color="white"),
    )


def _hour_axis(figure, *, title=None):
    figure.update_xaxes(
        range=(-0.5, 23.5), tickmode="array", tickvals=list(range(0, 24, 2)) + [23],
        ticktext=[f"{hour:02d}:00" for hour in range(0, 24, 2)] + ["23:00"],
        showgrid=False, title_text=title, fixedrange=True,
    )


def _hour_overlay(figure, selected_hours, *, outline=False):
    for hour in selected_hours:
        figure.add_vrect(
            x0=hour - 0.49, x1=hour + 0.49, fillcolor="rgba(255, 226, 150, .37)" if not outline else None,
            line_width=1 if outline else 0, line_color=AMBER, layer="above" if outline else "below",
        )


def _samples(row):
    if not row:
        return (0, 0, 0)
    return row["trip_count"], row["eligible_hours"], row["duration_trip_count"]


def _heatmap(matrix, labels, metric, maximum, selected_hours, *, focus=None):
    _, _, low, high = METRICS[metric]
    figure = go.Figure(go.Heatmap(
        x=list(HOURS), y=list(range(len(labels))),
        z=[[_rate(row, metric) for row in line] for line in matrix],
        zmin=0, zmax=maximum, colorscale=[[0, low], [1, high]],
        xgap=2, ygap=2, showscale=len(labels) > 1, hoverongaps=False,
        colorbar=dict(title=metric, thickness=12, len=.82),
        customdata=[[_samples(row) for row in line] for line in matrix],
        hovertemplate=(f"%{{x:02d}}:00 · %{{z:,.1f}} {metric.lower()}"
                       "<br>%{customdata[0]:,} pickups · %{customdata[1]:,} eligible hours"
                       "<br>%{customdata[2]:,} valid-duration trips<extra></extra>"),
    ))
    _chart_layout(figure, 290 if len(labels) > 1 else 106)
    _hour_axis(figure)
    figure.update_layout(plot_bgcolor=UNAVAILABLE)
    figure.update_yaxes(
        tickmode="array", tickvals=list(range(len(labels))), ticktext=labels,
        range=(len(labels) - .5, -.5), showgrid=False, fixedrange=True,
    )
    _hour_overlay(figure, selected_hours, outline=True)
    if focus is not None:
        figure.add_shape(type="rect", x0=-.5, x1=23.5, y0=focus - .48, y1=focus + .48,
                         line=dict(color=NAVY, width=1.7))
    return figure


def _save_widget(widget, state):
    st.session_state[state] = st.session_state[widget]


def _render_calendar(filters, coverage, start, end, selected_hours):
    state = st.session_state
    months = _available_months(filters, coverage)
    applied = (start, end)
    if state.get("time_calendar_applied") != applied or state.get(MONTH) not in months:
        state[MONTH] = start.strftime("%Y-%m") if start.strftime("%Y-%m") in months else months[0]
        state[MONTH_WIDGET] = state[MONTH]
        state[INSPECTED] = start
        state["time_calendar_applied"] = applied
    state.setdefault(MONTH_WIDGET, state[MONTH])
    state.setdefault(METRIC, PICKUPS)
    state.setdefault(METRIC_WIDGET, state[METRIC])

    month_control, metric_control = st.columns([1, 2], gap="medium")
    month = month_control.selectbox(
        "Month", months, format_func=lambda item: _month_dates(item)[0].strftime("%B %Y"),
        key=MONTH_WIDGET, on_change=_save_widget, args=(MONTH_WIDGET, MONTH),
    )
    metric = metric_control.radio(
        "Measure", list(METRICS), horizontal=True, key=METRIC_WIDGET,
        on_change=_save_widget, args=(METRIC_WIDGET, METRIC),
    )
    first, last = _month_dates(month)
    if not first <= state[INSPECTED] <= last:
        state[INSPECTED] = first
    inspected = state[INSPECTED]
    st.caption("Calendar values use the applied hours. The heatmap and inspected day show all 24 hours.")

    rows = _read_rows(filters, first, last)
    if rows is None:
        return
    daily = _aggregate((row for row in rows if row["pickup_hour"] in selected_hours),
                       lambda row: row["pickup_date"])
    weekly = _aggregate(rows, lambda row: (date.fromisoformat(row["pickup_date"]).weekday(), row["pickup_hour"]))
    day_hours = {row["pickup_hour"]: row for row in rows if row["pickup_date"] == inspected.isoformat()}
    maximum = max((_rate(row, metric) or 0 for row in (*daily.values(), *weekly.values(), *day_hours.values())), default=0) or 1

    left, right = st.columns([3, 1.3], gap="large")
    with left:
        _calendar(first, last, daily, metric, maximum, inspected, start, end)
    with right:
        st.markdown(f"**{inspected:%A, %B %d}**")
        selected_day = daily.get(inspected.isoformat())
        trips, eligible, durations = _samples(selected_day)
        st.metric(metric, _display(_rate(selected_day, metric)))
        st.caption(f"Applied hours · {trips:,} pickups · {eligible:,} eligible hours · {durations:,} valid-duration trips")
        if not (start == end == inspected):
            st.button("Use this date in filters", on_click=_propose_date, args=(inspected,), key="time-propose-date")

    st.markdown("**Weekday × pickup hour**")
    st.caption("Month context · Gold outlines mark applied hours. The dark row marks the inspected weekday.")
    matrix = [[weekly.get((weekday, hour)) for hour in HOURS] for weekday in range(7)]
    st.plotly_chart(_heatmap(matrix, WEEKDAYS, metric, maximum, selected_hours, focus=inspected.weekday()),
                    key="time-week-heatmap", width="stretch")
    st.markdown(f"**{inspected:%b %d} · hour by hour**")
    st.plotly_chart(_heatmap([[day_hours.get(hour) for hour in HOURS]], [inspected.strftime("%a")],
                             metric, maximum, selected_hours), key="time-day-strip", width="stretch")


def _rhythm(hourly, selected_hours):
    section_colors = ["#a6c2ce", "#7bafa5", "#47978c", "#186f69"]
    figure = go.Figure(go.Bar(
        x=list(HOURS), y=[_rate(hourly.get(hour), PICKUPS) for hour in HOURS],
        marker_color=[section_colors[hour // 6] for hour in HOURS],
        customdata=[_samples(hourly.get(hour)) for hour in HOURS],
        hovertemplate=("%{x:02d}:00 · %{y:,.1f} pickups per eligible hour"
                       "<br>%{customdata[0]:,} pickups · %{customdata[1]:,} eligible hours<extra></extra>"),
    ))
    zero_hours = [hour for hour in HOURS if _rate(hourly.get(hour), PICKUPS) == 0]
    if zero_hours:
        figure.add_trace(go.Scatter(
            x=zero_hours, y=[0] * len(zero_hours), mode="markers", showlegend=False, cliponaxis=False,
            marker=dict(color=TEAL, size=6), customdata=[hourly[hour]["eligible_hours"] for hour in zero_hours],
            hovertemplate="%{x:02d}:00 · 0 pickups across %{customdata:,} eligible hours<extra></extra>",
        ))
    _chart_layout(figure, 355)
    _hour_axis(figure, title="New York pickup hour")
    _hour_overlay(figure, selected_hours)
    figure.update_yaxes(title_text="Pickups per eligible hour", rangemode="tozero", gridcolor=GRID, fixedrange=True)
    return figure


def _scatter(hourly, selected_hours):
    figure = go.Figure()
    for selected, label, color, outline in ((False, "Context hours", "#adc7ca", "#fff"),
                                             (True, "Applied hours", TEAL, AMBER)):
        hours = [hour for hour, row in hourly.items() if (hour in selected_hours) == selected
                 and _rate(row, PICKUPS) is not None and _rate(row, DURATION) is not None]
        if not hours:
            continue
        figure.add_trace(go.Scatter(
            x=[_rate(hourly[hour], PICKUPS) for hour in hours], y=[_rate(hourly[hour], DURATION) for hour in hours],
            mode="markers+text" if selected and len(hours) <= 6 else "markers", name=label,
            text=[f"{hour:02d}:00" for hour in hours], textposition="top right", textfont=dict(color=MUTED),
            marker=dict(color=color, size=12 if selected else 8, line=dict(color=outline, width=2)),
            customdata=[_samples(hourly[hour]) for hour in hours],
            hovertemplate=("%{text} · %{x:,.1f} pickups per eligible hour · %{y:,.1f} min"
                           "<br>%{customdata[0]:,} pickups · %{customdata[1]:,} eligible hours"
                           "<br>%{customdata[2]:,} valid-duration trips<extra></extra>"),
        ))
    if not figure.data:
        return None
    pooled = _aggregate(hourly.values(), lambda _: "all").get("all")
    figure.add_vline(x=_rate(pooled, PICKUPS), line_dash="dash", line_color=MUTED)
    figure.add_hline(y=_rate(pooled, DURATION), line_dash="dash", line_color=MUTED)
    _chart_layout(figure, 420)
    figure.update_layout(legend=dict(orientation="h", y=1.1))
    figure.update_xaxes(title_text="Pickups per eligible hour", rangemode="tozero", gridcolor=GRID)
    figure.update_yaxes(title_text="Mean valid trip minutes", rangemode="tozero", gridcolor=GRID)
    return figure


def render_time_analysis(filters, coverage):
    """Render time context under the dashboard's already applied selection."""
    start = date.fromisoformat(str(filters["date_start"]))
    end = date.fromisoformat(str(filters["date_end"]))
    selected_hours = set(filters.get("hours") or HOURS)
    st.subheader("Time patterns")
    if filters.get("weather_class", "all") != "all" and len(filters.get("zone_ids") or []) != 1:
        st.caption("With a weather filter, the set of matching pickup zones can vary by hour.")

    month, rhythm, scatter = st.tabs(
        ["Calendar & heatmap", "24-hour rhythm", "Pickups & trip time"], key="time-analysis-tab", on_change="rerun",
    )
    if month.open:
        with month:
            _render_calendar(filters, coverage, start, end, selected_hours)
        return

    with rhythm if rhythm.open else scatter:
        st.caption(f"{start:%b %d, %Y} – {end:%b %d, %Y} · All 24 hours · Same taxi, place, weather and day filters")
        rows = _read_rows(filters, start, end)
        if rows is None:
            return
        hourly = _aggregate(rows, lambda row: row["pickup_hour"])
        if not any(row["eligible_hours"] for row in hourly.values()):
            st.info("No eligible hours in this selection.")
        elif rhythm.open:
            st.caption("Gold shading marks applied hours. Baseline dots mark observed zero pickups.")
            st.plotly_chart(_rhythm(hourly, selected_hours), key="time-rhythm-bars", width="stretch")
        else:
            figure = _scatter(hourly, selected_hours)
            if figure is None:
                st.info("No hours have both an eligible pickup rate and valid trip times.")
                return
            st.caption("Each point is a pickup hour. Dashed guides mark pooled full-day means.")
            st.plotly_chart(figure, key="time-pickups-duration", width="stretch")
