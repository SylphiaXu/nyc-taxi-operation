"""Clean TLC fares and attach weather by NYC pickup zone and local hour."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .fare import MONEY, clean_fare, field_map
from .weather import NYC_TZ, WEATHER_NUMERIC


PICKUP_COLUMNS = {"yellow": "tpep_pickup_datetime", "green": "lpep_pickup_datetime"}
WEATHER_KEYS = ("zone_id", "pickup_hour")
WEATHER_COLUMNS = (
    "weather_grid_id", "time_utc", *WEATHER_NUMERIC, "is_rainy", "is_dry", "weather_class",
)
MATCH_REASONS = (
    "matched", "invalid_pickup_timestamp", "out_of_file_month", "invalid_pickup_zone_in_month",
    "dst_fall_back_ambiguous", "spring_forward_nonexistent", "other_unmatched",
)
SOURCE_MONTH = r"202[56]-(?:0[1-9]|1[0-2])"
FILE_NAME = re.compile(rf"(yellow|green)_tripdata_({SOURCE_MONTH})")


def _month(value):
    if not re.fullmatch(SOURCE_MONTH, str(value)):
        raise ValueError("source_month must be a 2025 or 2026 month (YYYY-MM)")
    return pd.Period(value, freq="M")


def _pickup_field(columns, service, pickup_col):
    if service not in PICKUP_COLUMNS:
        raise ValueError("service must be yellow or green")
    column = pickup_col or ("pickup_datetime" if "pickup_datetime" in columns else PICKUP_COLUMNS[service])
    if column not in columns:
        raise ValueError(f"Missing pickup timestamp field: {column}")
    return column


def _local_time(values):
    # A timezone-aware Series already identifies real instants in a single timezone.
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        return values.dt.tz_convert(NYC_TZ).dt.tz_localize(None)
    parsed = pd.to_datetime(values, format="mixed", errors="coerce")
    if isinstance(parsed.dtype, pd.DatetimeTZDtype):
        return parsed.dt.tz_convert(NYC_TZ).dt.tz_localize(None)
    if not pd.api.types.is_datetime64_any_dtype(parsed.dtype):
        raise ValueError("Use NYC-local naive pickup timestamps or a timezone-aware datetime column")
    return parsed


def _weather_month(weather, month, columns):
    missing = set((*WEATHER_KEYS, *columns)).difference(weather.columns)
    if missing:
        raise ValueError(f"Missing weather columns: {sorted(missing)}")
    hours = pd.to_datetime(weather["pickup_hour"], errors="raise")
    zones = pd.to_numeric(weather["zone_id"], errors="raise")
    if hours.dt.tz is not None or hours.isna().any() or not hours.eq(hours.dt.floor("h")).all():
        raise ValueError("Weather pickup_hour must contain nonmissing, NYC-local naive whole hours")
    if zones.isna().any() or not np.isfinite(zones).all() or not zones.mod(1).eq(0).all():
        raise ValueError("Weather zone_id must contain finite, whole zone IDs")
    in_month = hours.ge(month.start_time) & hours.lt((month + 1).start_time)
    keys = pd.MultiIndex.from_arrays([zones[in_month], hours[in_month]])
    if len(keys) == 0:
        raise ValueError(f"Weather table has no rows for source month {month}")
    if not keys.is_unique:
        raise ValueError(f"Duplicate weather (zone_id, pickup_hour) keys for {month}")
    values = weather.loc[in_month, list(columns)].reset_index(drop=True) if columns else None
    return keys, pd.Index(zones.unique()), values


def _transition_hours(month):
    start = month.start_time
    end = (month + 1).start_time
    wall_hours = pd.date_range(start, end, freq="h", inclusive="left")
    observed_hours = pd.date_range(
        start.tz_localize(NYC_TZ), end.tz_localize(NYC_TZ), freq="h", inclusive="left"
    ).tz_localize(None)
    return observed_hours[observed_hours.duplicated()], wall_hours.difference(observed_hours)


def _lookup(trips, pickup_col, zone_col, month, weather_keys, valid_zones):
    if zone_col not in trips:
        raise ValueError(f"Missing pickup zone field: {zone_col}")
    pickup = _local_time(trips[pickup_col])
    hours = pickup.dt.floor("h")
    zones = pd.to_numeric(trips[zone_col], errors="coerce")
    keys = pd.MultiIndex.from_arrays([zones, hours])
    positions = weather_keys.get_indexer(keys)
    ambiguous_hours, nonexistent_hours = _transition_hours(month)
    reason_codes = np.select(
        [pickup.isna(), ~pickup.ge(month.start_time) | ~pickup.lt((month + 1).start_time),
         ~zones.isin(valid_zones), hours.isin(ambiguous_hours), hours.isin(nonexistent_hours), positions < 0],
        [1, 2, 3, 4, 5, 6],
        default=0,
    )
    positions[reason_codes != 0] = -1
    if len(positions) != len(trips):
        raise RuntimeError("Weather join changed the trip row count")
    return positions, hours, reason_codes


def _weather_report(counts, month, pickup_col, zone_col):
    trips = int(counts.sum())
    matched = int(counts[0])
    return {
        "source_month": str(month),
        "join_keys": [f"{zone_col} = zone_id", f"NYC local hour of {pickup_col} = pickup_hour"],
        "trip_rows_before": trips,
        "trip_rows_after": trips,
        "matched": matched,
        "unmatched": trips - matched,
        "match_rate": matched / trips if trips else None,
        "unmatched_by_reason": {name: int(counts[i]) for i, name in enumerate(MATCH_REASONS) if i},
    }


def run_fare_weather(
    trips, weather_zone_hour, *, service, source_month, pickup_col=None, zone_col="PULocationID",
    fare_high=500.0, total_high=500.0,
):
    """Return enriched trip rows in input order, plus fare and weather quality counts.

    Pass one service and source file month per DataFrame, including any off-month rows.
    The input index and all trip rows are preserved. Weather must cover the source month.
    """
    month = _month(source_month)
    pickup_col = _pickup_field(trips.columns, service, pickup_col)
    weather_keys, zones, values = _weather_month(weather_zone_hour, month, WEATHER_COLUMNS)
    enriched_names = (*WEATHER_COLUMNS, "weather_pickup_hour", "weather_matched", "weather_match_reason")
    collisions = set(enriched_names).intersection(trips.columns)
    if collisions:
        raise ValueError(f"Trip input already contains weather output fields: {sorted(collisions)}")

    cleaned, fare_report = clean_fare(trips, service, fare_high=fare_high, total_high=total_high)
    positions, hours, codes = _lookup(cleaned, pickup_col, zone_col, month, weather_keys, zones)
    # -1 is outside the range index, so reindex gives an empty payload for unmatched rows.
    attached = values.reindex(positions)
    attached.index = cleaned.index
    attached["weather_pickup_hour"] = hours.array
    attached["weather_matched"] = codes == 0
    attached["weather_match_reason"] = pd.Categorical.from_codes(codes, MATCH_REASONS)
    counts = np.bincount(codes, minlength=len(MATCH_REASONS))
    return pd.concat([cleaned, attached], axis=1), {
        "fare": fare_report,
        "weather_join": _weather_report(counts, month, pickup_col, zone_col),
    }


def _audit_file(parquet, weather, service, month, pickup_col, zone_col, fare_high, total_high):
    # Read only the fare columns needed for monetary flags and exact medians.
    fare_fields = set(MONEY) | {"payment_type", "ratecodeid", "trip_type"}
    fare_columns = list(field_map(parquet.schema_arrow.names, fare_fields).values())
    fares = parquet.read(columns=fare_columns).to_pandas(ignore_metadata=True)
    cleaned, fare_report = clean_fare(fares, service, fare_high=fare_high, total_high=total_high)
    del fares, cleaned

    weather_keys, zones, _ = _weather_month(weather, month, ())
    counts = np.zeros(len(MATCH_REASONS), dtype=np.int64)
    for batch in parquet.iter_batches(columns=[pickup_col, zone_col], batch_size=250_000):
        _, _, codes = _lookup(batch.to_pandas(), pickup_col, zone_col, month, weather_keys, zones)
        counts += np.bincount(codes, minlength=len(MATCH_REASONS))
    if int(counts.sum()) != parquet.metadata.num_rows:
        raise RuntimeError("Trip row count in source Parquet differs from the report")
    return {"fare": fare_report, "weather_join": _weather_report(counts, month, pickup_col, zone_col)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, nargs="+", required=True)
    parser.add_argument("--weather", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--service", choices=PICKUP_COLUMNS)
    parser.add_argument("--source-month", help="Source NYC-local month for a renamed file, YYYY-MM")
    parser.add_argument("--pickup-col", help="Defaults to pickup_datetime, then the TLC service field")
    parser.add_argument("--zone-col", default="PULocationID")
    parser.add_argument("--fare-high", type=float, default=500.0)
    parser.add_argument("--total-high", type=float, default=500.0)
    parser.add_argument("--write-parquet", action="store_true", help="Also export the row-level joined Parquet")
    args = parser.parse_args()

    if len({path.stem for path in args.input}) != len(args.input):
        parser.error("Input file stems must be distinct")
    weather_columns = [*WEATHER_KEYS, *WEATHER_COLUMNS] if args.write_parquet else list(WEATHER_KEYS)
    weather = pd.read_parquet(args.weather, columns=weather_columns, engine="pyarrow")
    args.outdir.mkdir(parents=True, exist_ok=True)
    for path in args.input:
        name = FILE_NAME.fullmatch(path.stem)
        service = args.service or (name[1] if name else None)
        source_month = args.source_month or (name[2] if name else None)
        if service is None or source_month is None:
            parser.error(f"Cannot infer service and month from {path.name}; supply --service and --source-month")
        month = _month(source_month)
        parquet = pq.ParquetFile(path)
        pickup_col = _pickup_field(parquet.schema_arrow.names, service, args.pickup_col)
        if args.zone_col not in parquet.schema_arrow.names:
            parser.error(f"Missing pickup zone field in {path.name}: {args.zone_col}")

        target = args.outdir / f"{path.stem}_fare_weather_quality.json"
        with TemporaryDirectory(dir=args.outdir) as temporary:
            staging_directory = Path(temporary)
            if args.write_parquet:
                rows, report = run_fare_weather(
                    parquet.read().to_pandas(), weather,
                    service=service, source_month=month, pickup_col=pickup_col, zone_col=args.zone_col,
                    fare_high=args.fare_high, total_high=args.total_high,
                )
                output = f"{path.stem}_fare_weather.parquet"
                rows.to_parquet(staging_directory / output, index=False, engine="pyarrow")
                del rows
                report["joined_file"] = output
            else:
                report = _audit_file(
                    parquet, weather, service, month, pickup_col, args.zone_col,
                    args.fare_high, args.total_high,
                )
            report.update(source_trip_file=path.name, source_weather_file=args.weather.name)
            report_file = staging_directory / target.name
            report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if args.write_parquet:
                (staging_directory / output).replace(args.outdir / output)
            report_file.replace(target)
        print(target, flush=True)


if __name__ == "__main__":
    main()
