"""Run the B-to-C dashboard examples against the configured PostgreSQL warehouse."""

import argparse
import json
import sys
from datetime import UTC, datetime
from math import isclose
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "outputs" / "handoff" / "B_dashboard_examples.json"
RESPONSE_KEYS = {"meta", "summary", "zone_table", "hourly_profile", "comparisons", "insights"}


def january(year, service, **filters):
    return {
        "date_start": f"{year}-01-01",
        "date_end": f"{year}-01-31",
        "service": service,
        "hours": [17, 18, 19],
        "nyc_only": True,
        **filters,
    }


SCENARIOS = (
    ("green_jan2025_evening_nyc", january(2025, "green"), "ok"),
    ("yellow_jan2025_fridays_midtown", january(
        2025, "yellow", weekday_numbers=[5], borough="Manhattan", zone_ids=[161],
        view="hourly_profile",
    ), "ok"),
    ("yellow_jan2025_rain", january(2025, "yellow", weather_class="rain"), "ok"),
    ("yellow_jan2026_rain_uncovered", january(2026, "yellow", weather_class="rain"), "error"),
    ("mixed_jan2026_vs_jan2025", january(
        2026, ["green", "yellow"], view="period_comparison",
        compare_to={"date_start": "2025-01-01", "date_end": "2025-01-31"},
    ), "ok"),
    ("thursday_date_with_friday_filter", january(
        2025, "yellow", date_start="2025-01-02", date_end="2025-01-02", weekday_numbers=[5],
    ), "no_matching_hours"),
    ("green_2025_weekend_east_harlem_hint", january(
        2025, "green", date_end="2025-12-31", hours=[20, 21, 22, 23],
        day_types=["Weekend"], zone_ids=[74], borough="Manhattan",
    ), "ok"),
)


def check_response(name, expected_status, data):
    errors = []

    def check(label, actual, expected):
        if actual != expected:
            errors.append(f"{label}: expected {expected!r}, got {actual!r}")

    check("response fields", sorted(data), sorted(RESPONSE_KEYS))
    meta = data.get("meta") or {}
    summary = data.get("summary") or {}
    zones = data.get("zone_table") or []
    hourly = data.get("hourly_profile") or []
    comparison = data.get("comparisons") or {}
    check("meta.status", meta.get("status"), expected_status)
    if meta.get("status") != expected_status:
        return errors

    if expected_status == "error":
        check("meta.error.code", (meta.get("error") or {}).get("code"), "weather_coverage")
        check("no summary for rejected weather window", summary, {})
        check("no chart data for rejected weather window", zones + hourly, [])
        return errors

    check("meta.error", meta.get("error"), None)
    if expected_status == "ok":
        check("positive eligible hours", summary.get("eligible_hours", 0) > 0, True)
        check("positive pickup count", summary.get("trip_count", 0) > 0, True)
        check("zone pickups equal summary", sum(row["trip_count"] for row in zones), summary.get("trip_count"))
        check("hourly pickups equal summary", sum(row["trip_count"] for row in hourly), summary.get("trip_count"))

    if name == "green_jan2025_evening_nyc":
        check("frozen pickup count", summary.get("trip_count"), 10_943)
        check("frozen clock hour count", summary.get("eligible_hours"), 93)
        check("frozen NYC zone IDs", sorted(row["zone_id"] for row in zones), list(range(2, 264)))
    elif name == "yellow_jan2025_fridays_midtown":
        check("Midtown zone IDs", [row["zone_id"] for row in zones], [161])
        check("five Fridays times three clock hours", summary.get("eligible_hours"), 15)
        check("Friday hours per bin", sorted((row["pickup_hour"], row["eligible_hours"]) for row in hourly),
              [(17, 5), (18, 5), (19, 5)])
    elif name == "yellow_jan2025_rain":
        check("rain filters the available clock hours", 0 < summary.get("eligible_hours", 0) < 93, True)
    elif name == "mixed_jan2026_vs_jan2025":
        check("combined services share clock hours", summary.get("eligible_hours"), 93)
        check("comparison status", comparison.get("status"), "ok")
        baseline = comparison.get("summary") or {}
        check("comparison clock hours", baseline.get("eligible_hours"), 93)
        check("positive comparison pickups", baseline.get("trip_count", 0) > 0, True)
        difference = (comparison.get("difference") or {}).get("avg_trips_per_hour")
        current_rate = summary.get("avg_trips_per_hour")
        baseline_rate = baseline.get("avg_trips_per_hour")
        matches_difference = all(value is not None for value in (difference, current_rate, baseline_rate)) and isclose(
            difference, current_rate - baseline_rate, abs_tol=1e-9,
        )
        check("comparison hourly-rate difference matches both rates", matches_difference, True)
    elif name == "thursday_date_with_friday_filter":
        check("unmatched clock hours", summary.get("eligible_hours"), 0)
        check("unmatched pickups", summary.get("trip_count"), 0)
        check("undefined hourly rate", summary.get("avg_trips_per_hour"), None)
    elif name == "green_2025_weekend_east_harlem_hint":
        hints = data["insights"]
        check("exact historical card for the queried scope",
              1 <= len(hints) <= 2 and any(hint["match_type"] == "exact" for hint in hints), True)

    if name != "mixed_jan2026_vs_jan2025":
        check("comparison omitted", comparison.get("status"), "not_requested")
    return errors


def run_examples(get_dashboard_data):
    cases = []
    for name, filters, expected_status in SCENARIOS:
        started = perf_counter()
        data = get_dashboard_data(filters)
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        errors = check_response(name, expected_status, data)
        zones = data.get("zone_table") or []
        cases.append({
            "case": name,
            "filters": filters,
            "elapsed_ms": elapsed_ms,
            "checks": "fail" if errors else "pass",
            "errors": errors,
            "zone_table_total_rows": len(zones),
            "data": {**data, "zone_table": zones[:5]},
        })
    return {
        "status": "pass" if all(case["checks"] == "pass" for case in cases) else "fail",
        "mode": "configured_postgresql",
        "executed_at_utc": datetime.now(UTC).isoformat(),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="JSON report path")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT))
    from src.services.dashboard import get_dashboard_data

    report = run_examples(get_dashboard_data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    for case in report["cases"]:
        print(f"{case['checks']:<4} {case['case']} ({case['elapsed_ms']:.3f} ms)")
        for error in case["errors"]:
            print(f"  {error}", file=sys.stderr)
    print(f"Report: {args.output}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
