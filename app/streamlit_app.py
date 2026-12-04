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
PICKUP_MAP_HOVER = Path(__file__).with_name("pickup_map_hover.html")
WEATHER = {
    "all": "全部天气",
    "dry": "无降水",
    "rain": "降雨",
    "other_precipitation": "其他降水",
}
SERVICE = {"green": "绿车", "yellow": "黄车", "all": "黄车和绿车"}
DAY_TYPE = {"Weekday": "工作日", "Weekend": "周末", "Federal holiday": "联邦节假日"}
ERRORS = {
    "invalid_filter": "筛选条件无效，请检查日期、时段和分区后重试。",
    "source_coverage": "所选日期或车型超出已加载的行程范围，请调整筛选。",
    "weather_coverage": "所选范围缺少天气观测。可改选「全部天气」或缩小日期范围。",
    "database_error": "无法查询 PostgreSQL。请检查本地数据库配置，再应用筛选。",
}
EMPTY_STATES = {
    "no_matching_hours": "筛选条件下没有可用小时。",
    "zero_pickups": "有符合条件的小时，接客记录为 0。",
}


@st.cache_data
def load_zones():
    geometry = json.loads(ZONE_FILE.read_text(encoding="utf-8"))
    zones = {
        int(feature["properties"]["zone_id"]): feature["properties"]
        for feature in geometry["features"]
    }
    return geometry, zones


def format_metric(value, pattern):
    return "—" if value is None else pattern.format(value)


def filters_sidebar(zones):
    with st.sidebar.form("dashboard_filters"):
        st.header("筛选")
        dates = st.date_input(
            "上车日期", value=(date(2025, 1, 1), date(2025, 1, 31)), key="dashboard_pickup_dates",
            format="YYYY-MM-DD",
        )
        taxi = st.selectbox("车型", list(SERVICE), format_func=SERVICE.get)
        start, end = st.slider("上车时段", 0, 24, (17, 20), format="%02d:00")
        days = st.multiselect("日期类型", list(DAY_TYPE), format_func=DAY_TYPE.get)
        boroughs = sorted({zone["borough"] for zone in zones.values()})
        borough = st.selectbox("行政区", [None, *boroughs], format_func=lambda x: x or "纽约五区")
        zone_ids = st.multiselect(
            "上车分区", sorted(zones, key=lambda key: zones[key]["zone_name"]),
            format_func=lambda key: f"{zones[key]['zone_name']} ({key})",
        )
        weather = st.selectbox("天气", list(WEATHER), format_func=WEATHER.get)
        comparison = st.selectbox(
            "对照天气", [None, "dry", "rain", "other_precipitation"],
            format_func=lambda x: WEATHER[x] if x else "无对照",
        )
        submitted = st.form_submit_button("应用筛选", type="primary", width="stretch")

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
    tiles[0].metric("有效接客", format_metric(summary.get("trip_count"), "{:,}"))
    tiles[1].metric("每小时接客", format_metric(summary.get("avg_trips_per_hour"), "{:,.1f}"))
    tiles[2].metric("平均基础车费", format_metric(summary.get("avg_base_fare"), "${:,.2f}"))
    tiles[3].metric("平均行程时长", format_metric(summary.get("avg_trip_duration_minutes"), "{:,.1f} 分钟"))
    st.caption(
        f"符合条件的小时 {summary['eligible_hours']:,} · "
        f"有效车费样本 {summary['fare_trip_count']:,} · "
        f"有效时长样本 {summary['duration_trip_count']:,}"
    )


def render_weather(result, filters):
    summary = result["summary"]
    comparison = result.get("comparisons") or {}
    observed, requested = summary.get("weather_observed_hours"), summary.get("requested_hours")
    if requested is not None and observed is not None:
        st.caption(f"有天气观测的小时 {observed:,} / {requested:,}")
    if requested and not observed:
        st.info("所选范围没有天气观测。全部天气下仍可查看行程和收费。")
    elif summary.get("weather_zone_hours_complete") is False:
        st.info("部分分区小时缺少天气观测。")
    if not summary.get("fare_trip_count"):
        st.info("当前筛选下没有有效基础车费样本。")
    if comparison.get("status") == "unavailable":
        code = (comparison.get("error") or {}).get("code")
        st.warning("对照组不可用。" + ERRORS.get(code, "请调整筛选后重试。"))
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
        "下载当前分区结果（CSV）", df.to_csv(index=False).encode("utf-8-sig"),
        file_name="nyc_zone_summary.csv", mime="text/csv",
    )


def render_dashboard(result, filters, geometry):
    meta = result["meta"]
    if meta["status"] == "error":
        error = meta.get("error") or {}
        st.error(ERRORS.get(error.get("code"), error.get("message", "查询失败，请调整筛选后重试。")))
        return

    summary = result["summary"]
    heading = (
        f"{filters['date_start']} 至 {filters['date_end']} · {SERVICE[filters['service']]} · "
        f"{filters['hours'][0]:02d}:00–{filters['hours'][-1] + 1:02d}:00 · {WEATHER[filters['weather_class']]}"
    )
    st.caption(heading)
    state = meta["status"]
    if state in EMPTY_STATES:
        st.info(EMPTY_STATES[state])
    elif state == "low_sample":
        st.warning(f"当前只有 {summary['trip_count']} 条接客记录，请结合样本量解读。")

    render_metrics(summary)
    zone_tab, time_tab, weather_tab = st.tabs(
        ["上车分区", "Time Analysis", "天气与收费"], key="dashboard_panel", on_change="rerun",
    )
    with zone_tab:
        rows = result["zone_table"]
        if rows and summary["eligible_hours"]:
            with st.container(key="pickup-zone-map", gap=None):
                st.plotly_chart(zone_map(rows, geometry), width="stretch")
                st.html(PICKUP_MAP_HOVER, unsafe_allow_javascript=True)
            download_results(rows, filters)
            with st.expander("查看分区明细"):
                st.dataframe(
                    pd.DataFrame(rows)[["zone_id", "zone_name", "trip_count", "eligible_hours",
                                        "avg_trips_per_hour", "avg_base_fare", "fare_trip_count"]],
                    hide_index=True, width="stretch",
                )
        else:
            st.info("当前筛选下没有可显示的分区数据。")
    if time_tab.open:
        with time_tab:
            render_time_analysis(filters, meta["coverage"])
    with weather_tab:
        render_weather_impact(filters, geometry)
        with st.expander("Quick unadjusted base-fare comparison"):
            render_weather(result, filters)
    if result.get("insights"):
        with st.expander("历史提示"):
            for insight in result["insights"]:
                st.markdown(f"**{insight['title_cn']}**")
                st.write(insight["text_cn"])
                st.caption(insight["scope_label"])


def render_dashboard_page():
    st.title("纽约出租车运营分析")
    st.caption("纽约本地上车时间 · 五区 · NYC TLC 历史行程")
    geometry, zones = load_zones()
    submitted, filters = filters_sidebar(zones)
    if submitted or "dashboard" not in st.session_state:
        if filters is None:
            st.warning("请选择起止日期和长度大于零的时段。")
        else:
            with st.spinner("查询行程汇总…"):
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
