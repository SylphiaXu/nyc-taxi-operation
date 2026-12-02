"""Weather contrasts using matched time strata and B's observed pickup zones."""

from contextlib import nullcontext
from datetime import date

from psycopg import Error as PostgresError

from src.database.connection import connect
from src.database.queries import CoverageError, _coverage
from src.services.dashboard import _normalize


MIN_HOURS = 12
MIN_RECORDS = 30
BASELINES = {
    "higher_intensity_rain": "dry",
    "all_rain": "dry",
    "light_rain": "dry",
    "moderate_rain": "dry",
    "heavy_rain": "dry",
    "snow": "dry",
    "other_precipitation": "dry",
    "cold_dry": "mild_dry",
    "hot_dry": "mild_dry",
    "windy_dry": "mild_dry",
}

# Generate real clocks from loaded sources, with the same local-time, calendar and
# ambiguous fall-back exclusions as dashboard_rollups. Each cell is one NYC pickup
# zone by real hour and taxi service. Aggregate the shared weather-grid clocks
# before joining back to individual zones to retain zero-pickup cells. The blank
# grid key keeps unmapped zones in the requested (but unobserved) denominator.
# Materialize date-filtered facts so the planner can join instead of probing the
# fact index once for every possible zone-service-hour.
MATCHED_ZONE_SQL = """
WITH loaded_hours AS (
    SELECT s.source_file, s.service_type, g.hour_start_utc,
           g.hour_start_utc AT TIME ZONE 'America/New_York' AS local_start,
           count(*) OVER (
               PARTITION BY s.source_file, g.hour_start_utc AT TIME ZONE 'America/New_York'
           ) AS local_occurrences
    FROM taxi.source_batch s
    CROSS JOIN LATERAL generate_series(
        s.period_start_utc, s.period_end_utc - interval '1 hour', interval '1 hour'
    ) g(hour_start_utc)
    WHERE s.service_type = ANY(%(services)s::text[])
      AND s.source_month BETWEEN date_trunc('month', %(start)s::date)::date
                             AND date_trunc('month', %(end)s::date)::date
), hours AS (
    SELECT h.*, date_trunc('month', h.local_start)::date AS local_month,
           extract(hour FROM h.local_start)::integer AS pickup_hour, c.day_type
    FROM loaded_hours h
    JOIN taxi.dim_calendar c ON c.date = h.local_start::date
    WHERE h.local_occurrences = 1 AND c.date BETWEEN %(start)s::date AND %(end)s::date
      AND extract(hour FROM h.local_start)::integer = ANY(%(hours)s::integer[])
      AND (%(days)s::text[] IS NULL OR c.day_type = ANY(%(days)s::text[]))
      AND (%(weekdays)s::integer[] IS NULL OR c.weekday_number = ANY(%(weekdays)s::integer[]))
), zones AS (
    SELECT z.zone_id, z.zone_name, z.borough, coalesce(m.weather_grid_id, '') AS weather_grid_id
    FROM taxi.dim_zone z
    LEFT JOIN taxi.zone_weather_map m USING (zone_id)
    WHERE (NOT %(nyc_only)s OR z.is_nyc)
      AND (%(zones)s::integer[] IS NULL OR z.zone_id = ANY(%(zones)s::integer[]))
      AND (%(boroughs)s::text[] IS NULL OR z.borough = ANY(%(boroughs)s::text[]))
), grids AS (
    SELECT DISTINCT weather_grid_id FROM zones
), weather_cells AS (
    SELECT g.weather_grid_id, h.source_file, h.service_type,
           h.hour_start_utc, h.local_month, h.pickup_hour, h.day_type,
           w.hour_start_utc IS NOT NULL AS observed,
           w.temperature_2m, w.wind_speed_10m, w.rain,
           CASE
               WHEN w.snowfall > 0 THEN 'snow'
               WHEN w.rain >= 7.6 THEN 'heavy_rain'
               WHEN w.rain >= 2.5 THEN 'moderate_rain'
               WHEN w.rain >= 0.1 THEN 'light_rain'
               WHEN w.rain = 0 AND w.precipitation = 0 THEN 'dry'
               WHEN w.precipitation > 0 THEN 'other_precipitation'
           END AS category,
           w.snowfall = 0 AS no_snow
    FROM hours h CROSS JOIN grids g
    LEFT JOIN taxi.weather_hour w
      ON w.weather_grid_id = g.weather_grid_id AND w.hour_start_utc = h.hour_start_utc
), cohorts AS (
    SELECT w.*,
           CASE
               WHEN category = %(condition)s
                   OR (%(condition)s = 'all_rain' AND no_snow AND rain >= 0.1)
                   OR (%(condition)s = 'higher_intensity_rain' AND no_snow AND rain >= 2.5)
                   OR (category = 'dry' AND (
                       (%(condition)s = 'cold_dry' AND temperature_2m <= 0)
                       OR (%(condition)s = 'hot_dry' AND temperature_2m >= 30)
                       OR (%(condition)s = 'windy_dry' AND wind_speed_10m >= 30)
                   )) THEN 'target'
               WHEN category = 'dry' AND (
                   %(baseline)s = 'dry'
                   OR (temperature_2m > 0 AND temperature_2m < 30 AND wind_speed_10m < 30)
               ) THEN 'baseline'
           END AS cohort
    FROM weather_cells w
), grid_strata AS (
    SELECT weather_grid_id, service_type, local_month, pickup_hour, day_type,
           count(*) AS requested_zone_service_hours,
           count(*) FILTER (WHERE w.observed) AS observed_zone_service_hours,
           count(*) FILTER (WHERE w.cohort = 'target') AS target_hours,
           count(*) FILTER (WHERE w.cohort = 'baseline') AS baseline_hours
    FROM cohorts w
    GROUP BY weather_grid_id, service_type, local_month, pickup_hour, day_type
), selected_facts AS MATERIALIZED (
    SELECT f.source_file, f.zone_id, f.hour_start_utc, f.trip_count,
           f.fare_trip_count, f.fare_amount_sum, f.duration_trip_count, f.duration_minutes_sum
    FROM taxi.fact_zone_hour f
    JOIN zones z USING (zone_id)
    JOIN taxi.source_batch s USING (source_file)
    WHERE s.service_type = ANY(%(services)s::text[])
      AND f.hour_start_utc >= (%(start)s::date::timestamp AT TIME ZONE 'America/New_York')
      AND f.hour_start_utc < ((%(end)s::date + 1)::timestamp AT TIME ZONE 'America/New_York')
      AND extract(hour FROM f.hour_start_utc AT TIME ZONE 'America/New_York')::integer
          = ANY(%(hours)s::integer[])
), fact_strata AS (
    SELECT z.zone_id, w.service_type, w.local_month, w.pickup_hour, w.day_type,
           coalesce(sum(f.trip_count) FILTER (WHERE w.cohort = 'target'), 0) AS target_pickups,
           coalesce(sum(f.trip_count) FILTER (WHERE w.cohort = 'baseline'), 0) AS baseline_pickups,
           coalesce(sum(f.fare_trip_count) FILTER (WHERE w.cohort = 'target'), 0) AS target_fare_count,
           coalesce(sum(f.fare_trip_count) FILTER (WHERE w.cohort = 'baseline'), 0) AS baseline_fare_count,
           coalesce(sum(f.fare_amount_sum) FILTER (WHERE w.cohort = 'target'), 0) AS target_fare_sum,
           coalesce(sum(f.fare_amount_sum) FILTER (WHERE w.cohort = 'baseline'), 0) AS baseline_fare_sum,
           coalesce(sum(f.duration_trip_count) FILTER (WHERE w.cohort = 'target'), 0) AS target_duration_count,
           coalesce(sum(f.duration_trip_count) FILTER (WHERE w.cohort = 'baseline'), 0) AS baseline_duration_count,
           coalesce(sum(f.duration_minutes_sum) FILTER (WHERE w.cohort = 'target'), 0) AS target_duration_sum,
           coalesce(sum(f.duration_minutes_sum) FILTER (WHERE w.cohort = 'baseline'), 0) AS baseline_duration_sum
    FROM selected_facts f
    JOIN zones z USING (zone_id)
    JOIN cohorts w ON w.weather_grid_id = z.weather_grid_id
                  AND w.source_file = f.source_file AND w.hour_start_utc = f.hour_start_utc
    WHERE w.cohort IS NOT NULL
    GROUP BY z.zone_id, w.service_type, w.local_month, w.pickup_hour, w.day_type
), strata AS (
    SELECT z.zone_id, z.zone_name, z.borough, g.requested_zone_service_hours,
           g.observed_zone_service_hours, g.target_hours, g.baseline_hours,
           coalesce(f.target_pickups, 0) AS target_pickups,
           coalesce(f.baseline_pickups, 0) AS baseline_pickups,
           coalesce(f.target_fare_count, 0) AS target_fare_count,
           coalesce(f.baseline_fare_count, 0) AS baseline_fare_count,
           coalesce(f.target_fare_sum, 0) AS target_fare_sum,
           coalesce(f.baseline_fare_sum, 0) AS baseline_fare_sum,
           coalesce(f.target_duration_count, 0) AS target_duration_count,
           coalesce(f.baseline_duration_count, 0) AS baseline_duration_count,
           coalesce(f.target_duration_sum, 0) AS target_duration_sum,
           coalesce(f.baseline_duration_sum, 0) AS baseline_duration_sum
    FROM zones z JOIN grid_strata g USING (weather_grid_id)
    LEFT JOIN fact_strata f ON f.zone_id = z.zone_id AND f.service_type = g.service_type
        AND f.local_month = g.local_month AND f.pickup_hour = g.pickup_hour AND f.day_type = g.day_type
), paired AS (
    SELECT *,
           target_hours > 0 AND baseline_hours > 0 AS pickup_match,
           target_fare_count > 0 AND baseline_fare_count > 0 AS fare_match,
           target_duration_count > 0 AND baseline_duration_count > 0 AS duration_match
    FROM strata
)
SELECT zone_id, zone_name, borough,
       sum(requested_zone_service_hours)::bigint AS requested_zone_service_hours,
       sum(observed_zone_service_hours)::bigint AS observed_zone_service_hours,
       sum(target_hours)::bigint AS target_observed_hours,
       sum(baseline_hours)::bigint AS baseline_observed_hours,
       count(*) FILTER (WHERE pickup_match) AS matched_strata,
       coalesce(sum(target_hours) FILTER (WHERE pickup_match), 0)::bigint AS target_hours,
       coalesce(sum(baseline_hours) FILTER (WHERE pickup_match), 0)::bigint AS baseline_hours,
       coalesce(sum(target_pickups) FILTER (WHERE pickup_match), 0)::bigint AS target_pickups,
       coalesce(sum(baseline_pickups) FILTER (WHERE pickup_match), 0)::bigint AS baseline_pickups,
       sum(target_hours * baseline_pickups::double precision / nullif(baseline_hours, 0))
           FILTER (WHERE pickup_match) AS expected_baseline_pickups,
       count(*) FILTER (WHERE fare_match) AS fare_matched_strata,
       coalesce(sum(target_hours) FILTER (WHERE fare_match), 0)::bigint AS fare_target_hours,
       coalesce(sum(baseline_hours) FILTER (WHERE fare_match), 0)::bigint AS fare_baseline_hours,
       coalesce(sum(target_fare_count) FILTER (WHERE fare_match), 0)::bigint AS target_fare_count,
       coalesce(sum(baseline_fare_count) FILTER (WHERE fare_match), 0)::bigint AS baseline_fare_count,
       sum(target_fare_sum) FILTER (WHERE fare_match) AS target_fare_sum,
       sum(target_fare_count * baseline_fare_sum / nullif(baseline_fare_count, 0))
           FILTER (WHERE fare_match) AS expected_baseline_fare_sum,
       count(*) FILTER (WHERE duration_match) AS duration_matched_strata,
       coalesce(sum(target_hours) FILTER (WHERE duration_match), 0)::bigint AS duration_target_hours,
       coalesce(sum(baseline_hours) FILTER (WHERE duration_match), 0)::bigint AS duration_baseline_hours,
       coalesce(sum(target_duration_count) FILTER (WHERE duration_match), 0)::bigint AS target_duration_count,
       coalesce(sum(baseline_duration_count) FILTER (WHERE duration_match), 0)::bigint AS baseline_duration_count,
       sum(target_duration_sum) FILTER (WHERE duration_match) AS target_duration_sum,
       sum(target_duration_count * baseline_duration_sum / nullif(baseline_duration_count, 0))
           FILTER (WHERE duration_match) AS expected_baseline_duration_sum
FROM paired GROUP BY zone_id, zone_name, borough ORDER BY zone_id
"""


def _sample_status(strata, hours, records=None):
    if not strata:
        return "no_overlap"
    if min(hours) < MIN_HOURS or (records is not None and min(records) < MIN_RECORDS):
        return "low_sample"
    return "ok"


def _zone_result(aggregate):
    row = dict(aggregate)
    expected_pickups = row.pop("expected_baseline_pickups")
    pickup_status = _sample_status(row["matched_strata"], (row["target_hours"], row["baseline_hours"]))
    row.update(pickup_status=pickup_status, pickup_target=None, pickup_baseline=None, pickup_change_pct=None)
    if pickup_status == "ok":
        hours = row["target_hours"]
        row["pickup_target"] = row["target_pickups"] / hours
        row["pickup_baseline"] = expected_pickups / hours
        if expected_pickups:
            row["pickup_change_pct"] = 100 * (row["target_pickups"] / expected_pickups - 1)
        else:
            row["pickup_status"] = "zero_baseline"

    for metric, change_key in (("fare", "fare_change_usd"), ("duration", "duration_change_min")):
        target_sum = row.pop(f"target_{metric}_sum")
        expected_sum = row.pop(f"expected_baseline_{metric}_sum")
        records = (row[f"target_{metric}_count"], row[f"baseline_{metric}_count"])
        status = _sample_status(
            row[f"{metric}_matched_strata"],
            (row[f"{metric}_target_hours"], row[f"{metric}_baseline_hours"]),
            records,
        )
        target, baseline = (target_sum / records[0], expected_sum / records[0]) if status == "ok" else (None, None)
        row.update({
            f"{metric}_status": status, f"{metric}_target": target, f"{metric}_baseline": baseline,
            change_key: target - baseline if status == "ok" else None,
        })
    statuses = (row["pickup_status"], row["fare_status"], row["duration_status"])
    if "ok" in statuses:
        row["status"] = "ok"
    elif not row["matched_strata"]:
        row["status"] = "no_overlap"
    elif row["pickup_status"] == "zero_baseline":
        row["status"] = "zero_baseline"
    else:
        row["status"] = "low_sample"
    return row


def get_weather_impact(filters, condition, *, connection=None):
    """Compare completed pickups and fares across matched weather and reference hours.

    Standardize reference means to the target's distribution across service, local
    year/month, local hour and day type within each zone. Pickups are weighted by
    target hours; fare and duration use their own valid target record counts.
    The dashboard's legacy weather filter and comparison do not restrict this analysis.
    """
    meta = {
        "status": "error", "error": None, "condition": condition, "baseline": None, "scope": None,
        "requested_zone_service_hours": 0, "observed_zone_service_hours": 0,
        "matched_zone_count": 0, "estimable_zone_counts": dict.fromkeys(("pickup", "fare", "duration"), 0),
        "min_hours_per_cohort": MIN_HOURS, "min_valid_records_per_cohort": MIN_RECORDS,
    }
    result = {"meta": meta, "zones": []}
    try:
        if not isinstance(condition, str) or condition not in BASELINES:
            raise ValueError("Choose a supported weather condition.")
        meta["baseline"] = BASELINES[condition]
        if not isinstance(filters, dict):
            raise ValueError("Use the dashboard filter dictionary.")
        scope = _normalize({k: v for k, v in filters.items() if k not in ("weather_class", "compare_to")})
        meta["scope"] = {k: v for k, v in scope.items() if k not in ("weather_class", "view")}
        start, end = date.fromisoformat(scope["date_start"]), date.fromisoformat(scope["date_end"])
    except (TypeError, ValueError) as exc:
        meta["error"] = {"code": "invalid_filter", "message": str(exc)}
        return result

    try:
        manager = nullcontext(connection) if connection is not None else connect()
        with manager as db:
            if connection is None:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            services = _coverage(db, start, end, scope["service"])
            params = {
                "start": start, "end": end, "services": services, "hours": scope["hours"],
                "days": scope["day_types"], "weekdays": scope["weekday_numbers"],
                "nyc_only": scope["nyc_only"], "zones": scope["zone_ids"], "boroughs": scope["borough"],
                "condition": condition, "baseline": meta["baseline"],
            }
            rows = db.execute(MATCHED_ZONE_SQL, params).fetchall()
    except CoverageError as exc:
        meta["error"] = {"code": "source_coverage", "message": str(exc)}
        return result
    except (PostgresError, ValueError):
        meta["error"] = {"code": "database_error", "message": "Check the local PostgreSQL warehouse and connection settings."}
        return result

    zones = [_zone_result(row) for row in rows]
    meta["requested_zone_service_hours"] = sum(row["requested_zone_service_hours"] for row in zones)
    meta["observed_zone_service_hours"] = sum(row["observed_zone_service_hours"] for row in zones)
    meta["matched_zone_count"] = sum(bool(row["matched_strata"]) for row in zones)
    meta["estimable_zone_counts"] = {
        metric: sum(row[f"{metric}_status"] == "ok" for row in zones)
        for metric in ("pickup", "fare", "duration")
    }
    meta["status"] = "ok" if meta["matched_zone_count"] else "no_data"
    result["zones"] = zones
    return result
