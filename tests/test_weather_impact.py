"""Weather contrasts preserve exposure and match the warehouse's time convention."""

from datetime import date, timedelta
import os

import pytest

from src.services.weather_impact import _zone_result, get_weather_impact
from test_database import db


postgres = pytest.mark.skipif(
    os.environ.get("RUN_POSTGRES_TESTS") != "1", reason="Requires a test-capable PostgreSQL connection",
)


def test_sparse_cells_and_zero_reference_do_not_produce_a_percent_change():
    aggregate = {
        "matched_strata": 2, "target_hours": 12, "baseline_hours": 12, "target_pickups": 30,
        "expected_baseline_pickups": 0.0,
        "fare_matched_strata": 2, "fare_target_hours": 12, "fare_baseline_hours": 12,
        "target_fare_count": 30, "baseline_fare_count": 29,
        "target_fare_sum": 600.0, "expected_baseline_fare_sum": 450.0,
        "duration_matched_strata": 0, "duration_target_hours": 0, "duration_baseline_hours": 0,
        "target_duration_count": 0, "baseline_duration_count": 0,
        "target_duration_sum": None, "expected_baseline_duration_sum": None,
    }
    row = _zone_result(aggregate)
    assert row["pickup_status"] == "zero_baseline"
    assert row["pickup_target"] == 2.5 and row["pickup_baseline"] == 0
    assert row["pickup_change_pct"] is None
    assert row["fare_status"] == "low_sample" and row["fare_change_usd"] is None
    assert row["duration_status"] == "no_overlap" and row["duration_change_min"] is None


def test_invalid_weather_condition_returns_a_filter_error_without_a_database():
    result = get_weather_impact({}, ["dry"])
    assert result["meta"]["error"]["code"] == "invalid_filter"
    assert not result["zones"]


def insert_month(db, month):
    source = f"synthetic_yellow_{month}"
    db.execute(
        """INSERT INTO taxi.source_batch (
               source_file, service_type, source_month, input_sha256, raw_source_sha256,
               raw_source_bytes, input_rows, valid_pickup_rows, valid_duration_rows, duration_minutes_sum,
               fare_trip_count, fare_amount_sum, total_amount_trip_count, total_amount_sum,
               period_start_utc, period_end_utc, quality_counts, metric_policy
           ) VALUES (
               %s, 'yellow', %s, 'test', 'test', 1, 10000, 0, 0, 0, 0, 0, 0, 0,
               %s::timestamp AT TIME ZONE 'America/New_York',
               (%s::date + interval '1 month') AT TIME ZONE 'America/New_York', '{}', 'test fixture'
           )""",
        (source, month, month, month),
    )
    return source


def insert_weather(db, weather):
    grid = db.execute("SELECT weather_grid_id FROM taxi.zone_weather_map WHERE zone_id = 161").fetchone()
    db.execute(
        """INSERT INTO taxi.weather_batch VALUES (
               'synthetic_weather', 'test', %s, %s, %s::timestamptz, %s::timestamptz
           )""",
        (len(weather), len(weather), min(hour for hour, _, _ in weather), max(hour for hour, _, _ in weather)),
    )
    with db.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO taxi.weather_hour VALUES (
                   %s, %s::timestamptz, 'synthetic_weather', 8, %s, %s, %s, 6, %s, %s, %s
               )""",
            [
                (grid["weather_grid_id"], hour, rain or snow, rain, snow, rain > 0, not (rain or snow),
                 "rain" if rain > 0 else "other_precipitation" if snow else "dry")
                for hour, rain, snow in weather
            ],
        )


@postgres
def test_weather_standardizes_dry_baselines_and_preserves_zero_pickup_hours(db):
    month = date(2025, 1, 1)
    source = insert_month(db, month)
    days = [
        month + timedelta(days=offset)
        for offset in range(30)
        if (month + timedelta(days=offset)).weekday() < 5 and offset not in (0, 19)
    ]
    assert len(days) == 20
    hours = []
    facts = []
    for day_index, day in enumerate(days):
        for utc_hour, target_days in ((22, 8), (23, 4)):
            ts = f"{day} {utc_hour}:00:00Z"
            storm = day_index < target_days
            # One missing-weather cell and a mixed snow/rain cell, neither a
            # heavy rain cohort. Every other cell has its appropriate condition.
            if (day_index, utc_hour) == (18, 23):
                continue
            if (day_index, utc_hour) == (19, 23):
                hours.append((ts, 8.0, 1.0))
                continue
            hours.append((ts, 8.0 if storm else 0.0, 0.0))
            if (day_index, utc_hour) == (0, 22):
                continue   # A known weather exposure with no pickup fact.
            if utc_hour == 22:
                pickups, fare_n, fare = (12, 8, 30) if storm else (6, 5, 10)
            else:
                pickups, fare_n, fare = (15, 5, 50) if storm else (30, 10, 40)
            facts.append((source, ts, pickups, fare_n, fare_n * fare))
    insert_weather(db, hours)
    with db.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO taxi.fact_zone_hour VALUES (%s, 161, %s::timestamptz, %s, 0, 0, %s, %s, 0, 0)""",
            facts,
        )
    result = get_weather_impact(
        {"date_start": "2025-01-01", "date_end": "2025-01-30", "hours": [17, 18], "service": "yellow",
         "borough": "Manhattan", "zone_ids": [161], "day_types": ["Weekday"], "weather_class": "dry",
         "compare_to": {"weather_class": "rain"}},
        "heavy_rain", connection=db,
    )
    meta = result["meta"]
    assert meta["status"] == "ok" and meta["baseline"] == "dry"
    assert meta["requested_zone_service_hours"] == 40 and meta["observed_zone_service_hours"] == 39
    assert meta["estimable_zone_counts"] == {"pickup": 1, "fare": 1, "duration": 0}
    (row,) = result["zones"]
    assert row["target_observed_hours"] == row["target_hours"] == 12
    assert row["baseline_observed_hours"] == row["baseline_hours"] == 26
    assert row["matched_strata"] == 2
    assert row["target_pickups"] == 144 and row["pickup_target"] == 12
    assert row["pickup_baseline"] == 14
    assert row["pickup_change_pct"] == pytest.approx((12 / 14 - 1) * 100)
    assert row["fare_target"] == pytest.approx((56 * 30 + 20 * 50) / 76)
    assert row["fare_baseline"] == pytest.approx((56 * 10 + 20 * 40) / 76)
    assert row["target_fare_count"] == 76 and row["baseline_fare_count"] == 200
    assert row["duration_change_min"] is None

    snow = get_weather_impact(meta["scope"], "snow", connection=db)
    assert snow["meta"]["status"] == "ok"
    assert snow["zones"][0]["target_hours"] == 1
    assert snow["zones"][0]["pickup_status"] == "low_sample"


@postgres
def test_weather_exposure_excludes_both_dst_folds_and_unsupported_sources(db):
    insert_month(db, date(2025, 11, 1))
    insert_weather(db, [
        ("2025-11-02 04:00Z", 0.0, 0.0),
        ("2025-11-02 05:00Z", 8.0, 0.0),
        ("2025-11-02 06:00Z", 8.0, 0.0),
        ("2025-11-02 07:00Z", 8.0, 0.0),
        ("2025-11-09 05:00Z", 8.0, 0.0),
        ("2025-11-09 07:00Z", 0.0, 0.0),
    ])
    filters = {
        "date_start": "2025-11-02", "date_end": "2025-11-09", "service": "yellow", "hours": [0, 1, 2],
        "zone_ids": [161], "day_types": ["Weekend"], "weekday_numbers": [7],
    }
    result = get_weather_impact(filters, "heavy_rain", connection=db)
    (row,) = result["zones"]
    assert row["requested_zone_service_hours"] == 5
    assert row["observed_zone_service_hours"] == 4
    assert row["target_observed_hours"] == row["target_hours"] == 2
    assert row["baseline_observed_hours"] == row["baseline_hours"] == 2
    assert row["target_pickups"] == 0 and row["pickup_status"] == "low_sample"

    no_overlap = get_weather_impact({**filters, "date_end": filters["date_start"]}, "heavy_rain", connection=db)
    assert no_overlap["meta"]["status"] == "no_data"
    assert no_overlap["zones"][0]["target_observed_hours"] == 1
    assert no_overlap["zones"][0]["target_hours"] == 0
    no_source = get_weather_impact({**filters, "service": "green"}, "heavy_rain", connection=db)
    assert no_source["meta"]["error"]["code"] == "source_coverage"


@postgres
def test_matching_cannot_borrow_dry_hours_across_year_month_strata(db):
    insert_month(db, date(2025, 12, 1))
    insert_month(db, date(2026, 1, 1))
    insert_weather(db, [
        ("2025-12-28 05:00Z", 3.0, 0.0),
        ("2026-01-04 05:00Z", 0.0, 0.0),
    ])
    result = get_weather_impact(
        {"date_start": "2025-12-28", "date_end": "2026-01-04", "service": "yellow", "hours": [0],
         "zone_ids": [161], "day_types": ["Weekend"], "weekday_numbers": [7]},
        "higher_intensity_rain", connection=db,
    )
    assert result["meta"]["status"] == "no_data"
    (row,) = result["zones"]
    assert row["requested_zone_service_hours"] == row["observed_zone_service_hours"] == 2
    assert row["target_observed_hours"] == row["baseline_observed_hours"] == 1
    assert row["matched_strata"] == 0 and row["pickup_status"] == "no_overlap"
