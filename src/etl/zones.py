import argparse
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import shutil

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "data" / "reference"
OUTPUT = ROOT / "data" / "processed" / "zones"

LOCATION_COLUMNS = {"pu": "PULocationID", "do": "DOLocationID"}
LOCATION_STATUSES = (
    "nyc", "newark_airport", "outside_nyc", "unknown", "missing", "unmapped"
)
DISTANCE_STATUSES = ("positive", "zero", "negative", "missing", "nonfinite")
ADDED_COLUMNS = [
    "pu_zone", "pu_borough", "pu_location_status",
    "do_zone", "do_borough", "do_location_status",
    "distance_status",
]


def load_zones():
    zones = pd.read_csv(REFERENCE / "taxi_zone_lookup.csv", keep_default_na=False)
    zones["location_status"] = zones["LocationID"].map({
        1: "newark_airport",
        264: "unknown",
        265: "outside_nyc",
    }).fillna("nyc")
    zones["is_nyc"] = zones["location_status"].eq("nyc")
    # The supplied shapefile has exactly LocationIDs 1-263.
    zones["has_geometry"] = zones["LocationID"].between(1, 263)
    return zones


def clean_location(trips, zones):
    """Add spatial and mileage fields to a pandas DataFrame of TLC trips."""
    cleaned = trips.copy(deep=False)
    lookup = zones.set_index("LocationID")

    for prefix, id_column in LOCATION_COLUMNS.items():
        zone_id = trips[id_column]
        cleaned[f"{prefix}_zone"] = zone_id.map(lookup["Zone"])
        cleaned[f"{prefix}_borough"] = zone_id.map(lookup["Borough"])
        status = zone_id.map(lookup["location_status"]).fillna("unmapped")
        cleaned[f"{prefix}_location_status"] = status.mask(zone_id.isna(), "missing")

    distance = trips["trip_distance"].astype("float64")
    status = pd.Series("positive", index=trips.index, dtype="string")
    status.loc[distance.eq(0)] = "zero"
    status.loc[distance.lt(0)] = "negative"
    status.loc[distance.isin([float("inf"), float("-inf")])] = "nonfinite"
    status.loc[distance.isna()] = "missing"
    cleaned["distance_status"] = status
    return cleaned


def clean_file(source_path, zones):
    taxi_type, month = source_path.stem.split("_tripdata_")
    target = OUTPUT / "trips" / source_path.name
    temporary = target.with_suffix(".parquet.tmp")
    totals = {
        "pu_location_status": Counter(),
        "do_location_status": Counter(),
        "distance_status": Counter(),
    }
    output_rows = 0
    max_positive_miles = 0.0

    with pq.ParquetFile(source_path) as source:
        schema = source.schema_arrow
        for column in ADDED_COLUMNS:
            schema = schema.append(pa.field(column, pa.string()))

        with pq.ParquetWriter(temporary, schema, compression="zstd") as writer:
            for batch in source.iter_batches(batch_size=250_000):
                spatial = batch.select(["PULocationID", "DOLocationID", "trip_distance"])
                trips = spatial.to_pandas(types_mapper=pd.ArrowDtype)
                cleaned = clean_location(trips, zones)
                added = [pa.array(cleaned[column], type=pa.string()) for column in ADDED_COLUMNS]
                writer.write_batch(pa.RecordBatch.from_arrays(batch.columns + added, schema=schema))

                output_rows += batch.num_rows
                for column, counts in totals.items():
                    counts.update(cleaned[column].value_counts(sort=False).to_dict())
                positive_miles = trips["trip_distance"].where(cleaned["distance_status"].eq("positive"), 0)
                max_positive_miles = max(max_positive_miles, positive_miles.max())

        source_rows = source.metadata.num_rows

    temporary.replace(target)
    report = {
        "file": source_path.name,
        "taxi_type": taxi_type,
        "month": month,
        "input_rows": source_rows,
        "output_rows": output_rows,
        "max_positive_miles": max_positive_miles,
    }
    for prefix in LOCATION_COLUMNS:
        counts = totals[f"{prefix}_location_status"]
        for status in LOCATION_STATUSES:
            report[f"{prefix}_{status}"] = counts[status]
    for status in DISTANCE_STATUSES:
        report[f"distance_{status}"] = totals["distance_status"][status]
    return report


def main():
    parser = argparse.ArgumentParser(description="Clean NYC taxi locations and distances.")
    parser.add_argument("--pilot", action="store_true", help="Run only January 2025 Green and Yellow.")
    args = parser.parse_args()

    (OUTPUT / "trips").mkdir(parents=True, exist_ok=True)
    zones = load_zones()
    zones.to_csv(OUTPUT / "zones.csv", index=False)
    shutil.copytree(REFERENCE / "taxi_zones", OUTPUT / "taxi_zones", dirs_exist_ok=True)

    taxi_types = ("green", "yellow")
    if args.pilot:
        inputs = [
            ROOT / "data" / "raw" / "tlc" / f"{taxi_type}_tripdata_2025-01.parquet"
            for taxi_type in taxi_types
        ]
        report_name = "pilot_quality_report.csv"
    else:
        inputs = sorted(
            path
            for year in ("2025", "2026")
            for taxi_type in taxi_types
            for path in (ROOT / "data" / "raw" / "tlc").rglob(f"{taxi_type}_tripdata_{year}-*.parquet")
        )
        report_name = "quality_report.csv"

    report = []
    for path in inputs:
        summary = clean_file(path, zones)
        report.append(summary)
        print(f"{path.name}: {summary['input_rows']:,} -> {summary['output_rows']:,} rows", flush=True)
    pd.DataFrame(report).to_csv(OUTPUT / report_name, index=False)


if __name__ == "__main__":
    main()
