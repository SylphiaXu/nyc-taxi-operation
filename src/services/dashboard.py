"""Shared filter and result contract for the Streamlit dashboard."""

from contextlib import nullcontext
from datetime import date
import json

from psycopg import Error as PostgresError

from src.database.connection import connect
from src.database.queries import CoverageError, available_data, dashboard_rollups
from src.insights.catalog import load_catalog, select_hints


SERVICES = ("green", "yellow")
BOROUGHS = ("Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island")
DAY_TYPES = ("Weekday", "Weekend", "Federal holiday")
WEATHER = ("all", "dry", "rain", "other_precipitation")
VIEWS = ("general", "hourly_profile", "period_comparison", "holiday_overview")
SMALL_SAMPLE = 30
FILTERS = {
    "date_start", "date_end", "service", "hours", "weekday_numbers", "day_types",
    "borough", "zone_ids", "weather_class", "nyc_only", "location_scope", "view", "compare_to",
}


class WeatherCoverageError(CoverageError):
    """A weather filter requested data for an unobserved zone-hour."""


def _values(value, allowed, label):
    if value is None:
        return None
    values = [value] if isinstance(value, str) else list(value)
    if not values or len(set(values)) != len(values) or any(v not in allowed for v in values):
        raise ValueError(f"Invalid {label}")
    return sorted(values)


def _integers(value, low, high, label):
    if value is None:
        return None
    values = list(value)
    if not values or len(set(values)) != len(values) or any(
        type(v) is not int or not low <= v <= high for v in values
    ):
        raise ValueError(f"{label} must contain distinct integers from {low} to {high}")
    return sorted(values)


def _filter_date(value):
    if type(value) is date:
        return value
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("Use ISO dates in YYYY-MM-DD format")


def _normalize(given):
    if not isinstance(given, dict) or given.keys() - FILTERS:
        raise ValueError("Unknown dashboard filter")
    start = _filter_date(given.get("date_start"))
    end = _filter_date(given.get("date_end"))
    if end < start:
        raise ValueError("date_end must be on or after date_start")
    weather = given.get("weather_class", "all")
    view = given.get("view", "general")
    scope = given.get("location_scope")
    if weather not in WEATHER or view not in VIEWS:
        raise ValueError("Invalid weather_class or view")
    if scope not in (None, "nyc_only", "source_all_pickups", "single_zone"):
        raise ValueError("Invalid location_scope")
    nyc_only = given.get("nyc_only", scope != "source_all_pickups")
    if type(nyc_only) is not bool or (
        scope in ("nyc_only", "source_all_pickups") and nyc_only != (scope == "nyc_only")
    ):
        raise ValueError("nyc_only must agree with location_scope")
    zones = _integers(given.get("zone_ids"), -1, 265, "zone_ids")
    if zones and 0 in zones:
        raise ValueError("zone_id 0 is absent from the warehouse")
    if scope == "single_zone" and len(zones or ()) != 1:
        raise ValueError("single_zone requires one zone_id")
    services = given.get("service")
    if services in (None, "all"):
        services = SERVICES
    return {
        "date_start": start.isoformat(),
        "date_end": end.isoformat(),
        "service": _values(services, SERVICES, "service"),
        "hours": _integers(given.get("hours"), 0, 23, "hours") or list(range(24)),
        "weekday_numbers": _integers(given.get("weekday_numbers"), 1, 7, "weekday_numbers"),
        "day_types": _values(given.get("day_types"), DAY_TYPES, "day_types"),
        "borough": _values(given.get("borough"), BOROUGHS, "borough"),
        "zone_ids": zones,
        "weather_class": weather,
        "nyc_only": nyc_only,
        "view": view,
    }


def _sample_status(row):
    if row["eligible_hours"] == 0:
        return "no_matching_hours"
    if row["trip_count"] == 0:
        return "zero_pickups"
    return "low_sample" if row["trip_count"] < SMALL_SAMPLE else "ok"


def _metrics(row, keys=()):
    dimensions = {"level", "zone_id", "zone_name", "borough", "pickup_hour", "missing_weather_cells"}
    result = {k: v for k, v in row.items() if k not in dimensions or k in keys}
    for key in ("zone_id", "pickup_hour"):
        if key in result:
            result[key] = int(result[key])
    result["weather_zone_hours_complete"] = (
        row["missing_weather_cells"] == 0 if row["requested_hours"] else None
    )
    result["sample_status"] = _sample_status(row)
    return result


def _query(db, active):
    frame = dashboard_rollups(
        db, start_date=date.fromisoformat(active["date_start"]),
        end_date=date.fromisoformat(active["date_end"]), services=active["service"],
        hours=active["hours"], zone_ids=active["zone_ids"], day_types=active["day_types"],
        weekdays=active["weekday_numbers"], boroughs=active["borough"],
        weather_class=active["weather_class"], nyc_only=active["nyc_only"],
    )
    rows = json.loads(frame.to_json(orient="records", double_precision=12))
    overall = next(row for row in rows if row["level"] == "summary")
    if active["weather_class"] != "all" and overall["missing_weather_cells"]:
        raise WeatherCoverageError("Weather is missing for one or more selected zone-hours. Choose all weather or a covered window.")
    return (
        _metrics(overall),
        [_metrics(r, ("zone_id", "zone_name", "borough")) for r in rows if r["level"] == "zone"],
        [_metrics(r, ("pickup_hour",)) for r in rows if r["level"] == "hour"],
    )


def _coverage_metadata(db):
    coverage = available_data(db)
    months = {service: [] for service in SERVICES}
    for row in coverage["zone_sources"]:
        months[row["service_type"]].append(row["source_month"].strftime("%Y-%m"))
    weather = coverage["weather"]
    return {
        "source_months": months,
        "weather_start_utc": weather["min_hour_utc"].isoformat() if weather["min_hour_utc"] else None,
        "weather_end_utc": weather["max_hour_utc"].isoformat() if weather["max_hour_utc"] else None,
        "weather_classes": coverage["weather_classes"],
    }


def _matched_prior_year(active, comparison, start, end):
    if comparison["status"] not in ("ok", "low_sample"):
        return False
    baseline = comparison["filters"]
    return (
        baseline["date_start"] == f"{start.year - 1:04d}-{start:%m-%d}"
        and baseline["date_end"] == f"{end.year - 1:04d}-{end:%m-%d}"
        and baseline["weather_class"] == active["weather_class"]
    )


def _insight_context(active, zones, comparison):
    start = date.fromisoformat(active["date_start"])
    end = date.fromisoformat(active["date_end"])
    if len(active["service"]) != 1 or start.year != end.year:
        return None
    if active["view"] == "period_comparison" and not _matched_prior_year(active, comparison, start, end):
        return None
    days = set(active["day_types"] or DAY_TYPES)
    weekdays = set(active["weekday_numbers"] or range(1, 8))
    if days == {"Weekday"}:
        weekdays &= set(range(1, 6))
    if days == {"Weekend"}:
        weekdays &= {6, 7}
    if start == end:
        weekdays &= {start.isoweekday()}
    single_zone = len(zones) == 1
    context = {
        "service_type": active["service"][0], "zone_id": zones[0]["zone_id"] if single_zone else None,
        "location_scope": "single_zone" if single_zone else (
            "nyc_only" if active["nyc_only"] else "source_all_pickups"
        ),
        "start_date": active["date_start"], "end_date": active["date_end"], "year": start.year,
        "months": list(range(start.month, end.month + 1)), "weekdays": sorted(weekdays),
        "hours": active["hours"], "nonholiday": "Federal holiday" not in days,
        "weather_class": active["weather_class"], "view": active["view"],
        "extra_filters": (not single_zone and bool(active["zone_ids"] or active["borough"])) or (
            "Federal holiday" in days and days != set(DAY_TYPES) and days != {"Federal holiday"}
        ),
    }
    if days == {"Federal holiday"}:
        context["calendar_mode"] = "federal_holiday"
    if start == end:
        context["date"] = start.isoformat()
    return context


def _error(exc):
    if isinstance(exc, WeatherCoverageError):
        return {"code": "weather_coverage", "message": str(exc)}
    if isinstance(exc, CoverageError):
        return {"code": "source_coverage", "message": str(exc)}
    if isinstance(exc, PostgresError):
        return {"code": "database_error", "message": "The PostgreSQL query could not run. Check the local warehouse setup."}
    return {"code": "invalid_filter", "message": str(exc)}


def _comparison(db, filters, primary):
    if filters is None:
        return {"status": "not_requested"}
    try:
        other, _, _ = _query(db, filters)
    except (CoverageError, PostgresError) as exc:
        return {"status": "unavailable", "error": _error(exc)}
    current, reference = primary["avg_trips_per_hour"], other["avg_trips_per_hour"]
    return {
        "status": other["sample_status"], "filters": filters, "summary": other,
        "difference": {"avg_trips_per_hour": current - reference if current is not None and reference is not None else None},
    }


def get_dashboard_data(filters, *, connection=None):
    """Return JSON-ready data for a single, consistent dashboard selection."""
    meta = {"status": "error", "error": None, "sample_threshold": SMALL_SAMPLE}
    result = {
        "meta": meta, "summary": {}, "zone_table": [], "hourly_profile": [],
        "comparisons": {"status": "not_requested"}, "insights": [],
    }
    try:
        active = _normalize(filters)
        override = filters.get("compare_to")
        comparison_filters = None
        if override is not None:
            if not isinstance(override, dict) or not override or override.keys() - {
                "date_start", "date_end", "weather_class"
            }:
                raise ValueError("compare_to accepts date_start, date_end and weather_class")
            comparison_filters = _normalize({**active, **override})
    except (TypeError, ValueError) as exc:
        meta["error"] = _error(exc)
        return result

    meta["filters"] = active
    try:
        manager = nullcontext(connection) if connection is not None else connect()
    except (ValueError, PostgresError):
        meta["error"] = {"code": "database_error", "message": "Check the local PostgreSQL connection settings."}
        return result
    try:
        with manager as db:
            if connection is None:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            meta["coverage"] = _coverage_metadata(db)
            summary, zones, hourly = _query(db, active)
            comparisons = _comparison(db, comparison_filters, summary)
    except (CoverageError, PostgresError) as exc:
        meta["error"] = _error(exc)
        return result

    context = _insight_context(active, zones, comparisons)
    meta.update(status=summary["sample_status"], insight_context=context)
    hints = []
    if context and meta["status"] in ("ok", "low_sample"):
        hints = select_hints(context, load_catalog(), max_cards=2, allow_background=True)
    result.update(summary=summary, zone_table=zones, hourly_profile=hourly,
                  comparisons=comparisons, insights=hints)
    return result
