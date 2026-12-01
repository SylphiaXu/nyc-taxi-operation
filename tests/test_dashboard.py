"""Contract and PostgreSQL integration tests for the dashboard service."""

import json
import os

import pandas as pd
import pytest

from src.database.loaders import load_time_source, load_weather
from src.etl.time import transform
from src.services.dashboard import get_dashboard_data
from test_database import db, sample, weather_sample


POSTGRES = pytest.mark.skipif(
    os.environ.get("RUN_POSTGRES_TESTS") != "1",
    reason="Set RUN_POSTGRES_TESTS=1 with a test-capable PostgreSQL connection",
)
JANUARY_1 = {"date_start": "2025-01-01", "date_end": "2025-01-01"}
RESPONSE_FIELDS = {"meta", "summary", "zone_table", "hourly_profile", "comparisons", "insights"}


@pytest.mark.parametrize("override", [
    {"date_start": 20250101},
    {"service": 123},
    {"hours": "17"},
    {"hours": [True]},
    {"hours": [24]},
    {"weekday_numbers": [0]},
    {"borough": [5]},
    {"zone_ids": [161.5]},
    {"zone_ids": [0]},
    {"nyc_only": 1},
    {"weather_class": "sunny"},
    {"compare_to": {"hours": [0]}},
])
def test_invalid_filter_returns_structured_error_before_querying_database(override):
    result = get_dashboard_data({**JANUARY_1, **override}, connection=object())
    assert set(result) == RESPONSE_FIELDS
    assert result["meta"]["status"] == "error"
    assert result["meta"]["error"]["code"] == "invalid_filter"


def test_yoy_hints_require_the_actual_matching_prior_window(monkeypatch):
    from src.services import dashboard

    metrics = {"eligible_hours": 100, "trip_count": 300, "avg_trips_per_hour": 3, "sample_status": "ok"}
    monkeypatch.setattr(dashboard, "_coverage_metadata", lambda db: {})
    monkeypatch.setattr(dashboard, "_query", lambda db, active: (
        metrics, [{"zone_id": 74}, {"zone_id": 75}], [],
    ))
    filters = {
        "date_start": "2026-01-01", "date_end": "2026-09-30",
        "service": "yellow", "day_types": ["Weekday"],
        "location_scope": "source_all_pickups", "view": "period_comparison",
    }
    assert dashboard.get_dashboard_data(filters, connection=object())["insights"] == []
    assert dashboard.get_dashboard_data({
        **filters, "compare_to": {"date_start": "2025-04-01", "date_end": "2025-04-30"},
    }, connection=object())["insights"] == []
    matched = dashboard.get_dashboard_data({
        **filters, "compare_to": {"date_start": "2025-01-01", "date_end": "2025-09-30"},
    }, connection=object())
    assert any(card["match_type"] == "exact" for card in matched["insights"])


def load_dashboard_sample(db, tmp_path, service, rows):
    prefix = "tpep" if service == "yellow" else "lpep"
    source = f"{service}_tripdata_2025-01.parquet"
    pickups, zones, minutes, fares = zip(*rows)
    pickup_times = pd.to_datetime(list(pickups))
    raw = pd.DataFrame({
        f"{prefix}_pickup_datetime": pickup_times,
        f"{prefix}_dropoff_datetime": pickup_times + pd.to_timedelta(list(minutes), unit="min"),
        "PULocationID": zones,
        "DOLocationID": 162,
        "fare_amount": fares,
        "total_amount": fares,
    })
    detail = tmp_path / f"trip_time_{source}"
    frame = transform(raw, service, source, "2025-01", 0)
    frame.to_parquet(detail, index=False)
    quality = tmp_path / f"qa_{source}.json"
    quality.write_text(json.dumps({
        "source_file": source,
        "source_rows": len(rows),
        "output_rows": len(rows),
        "source_sha256": "a" * 64,
        "source_bytes": 1234,
        "is_valid_pickup_time": int(frame["is_valid_pickup_time"].sum()),
        "is_valid_duration": int(frame["is_valid_duration"].sum()),
    }), encoding="utf-8")
    load_time_source(db, detail, quality)


@POSTGRES
def test_weekday_and_borough_share_clock_hours_and_weight_valid_samples(db, tmp_path):
    load_dashboard_sample(db, tmp_path, "green", [
        ("2025-01-01 00:05", 161, 20, 20),
        ("2025-01-01 00:10", 161, 0, 0),
        ("2025-01-01 01:05", 161, 40, 10),
        ("2025-01-01 01:10", 161, 60, 30),
        ("2025-01-01 01:20", 161, 50, 80),
        ("2025-01-01 00:15", 132, 55, 63),
        ("2025-01-02 00:05", 161, 60, 80),
    ])
    load_dashboard_sample(db, tmp_path, "yellow", [
        ("2025-01-01 00:15", 161, 10, 10),
        ("2025-01-01 01:15", 132, 50, 75),
        ("2025-01-02 00:15", 161, 15, 65),
    ])
    result = get_dashboard_data({
        "date_start": "2025-01-01",
        "date_end": "2025-01-02",
        "service": ["green", "yellow"],
        "hours": [0, 1, 2],
        "weekday_numbers": [3],
        "borough": "Manhattan",
    }, connection=db)

    assert set(result) == RESPONSE_FIELDS
    assert result["meta"]["status"] in {"ok", "low_sample"}
    summary = result["summary"]
    assert summary["trip_count"] == 6
    assert summary["eligible_hours"] == 3
    assert summary["avg_trips_per_hour"] == pytest.approx(2)
    assert summary["duration_trip_count"] == 5
    assert summary["avg_trip_duration_minutes"] == pytest.approx(36)
    assert summary["fare_trip_count"] == 5
    assert summary["avg_base_fare"] == pytest.approx(30)
    assert {zone["zone_id"] for zone in result["zone_table"] if zone["trip_count"]} == {161}

    by_hour = {hour["pickup_hour"]: hour for hour in result["hourly_profile"]}
    assert set(by_hour) == {0, 1, 2}
    assert [(by_hour[h]["trip_count"], by_hour[h]["eligible_hours"]) for h in range(3)] == [
        (3, 1), (3, 1), (0, 1),
    ]
    assert by_hour[2]["duration_trip_count"] == by_hour[2]["fare_trip_count"] == 0
    assert by_hour[2]["avg_trip_duration_minutes"] is None
    assert by_hour[2]["avg_base_fare"] is None


@POSTGRES
def test_weather_filter_rejects_both_missing_and_partially_observed_hours(db, tmp_path):
    load_time_source(db, *sample(tmp_path))
    load_weather(db, weather_sample(db, tmp_path))
    filters = {**JANUARY_1, "service": "green", "zone_ids": [161], "weather_class": "rain"}

    observed = get_dashboard_data({**filters, "hours": [0, 1]}, connection=db)
    assert observed["meta"]["status"] in {"ok", "low_sample"}
    assert observed["summary"]["trip_count"] == 4
    assert observed["summary"]["eligible_hours"] == 1
    assert observed["summary"]["weather_zone_hours_complete"] is True

    for hours in ([2], [0, 1, 2]):
        incomplete = get_dashboard_data({**filters, "hours": hours}, connection=db)
        assert incomplete["meta"]["status"] == "error"
        assert incomplete["meta"]["error"]["code"] == "weather_coverage"

    no_weather_filter = get_dashboard_data({**filters, "hours": [2], "weather_class": "all"}, connection=db)
    assert no_weather_filter["meta"]["status"] == "zero_pickups"
    assert no_weather_filter["summary"]["trip_count"] == 0
    assert no_weather_filter["summary"]["eligible_hours"] == 1
    assert no_weather_filter["summary"]["weather_zone_hours_complete"] is False
