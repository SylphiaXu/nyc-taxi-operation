"""Normalize TLC fare amounts and produce quality counts without dropping trips."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq


MONEY = (
    "fare_amount", "total_amount", "tip_amount", "tolls_amount", "extra",
    "mta_tax", "improvement_surcharge", "congestion_surcharge",
    "airport_fee", "cbd_congestion_fee", "ehail_fee",
)
PAYMENT_CODES = {
    0: "flex_fare", 1: "credit_card", 2: "cash", 3: "no_charge",
    4: "dispute", 5: "unknown", 6: "voided",
}
RATE_CODES = {
    1: "standard", 2: "jfk", 3: "newark", 4: "nassau_or_westchester",
    5: "negotiated", 6: "group_ride", 99: "unknown",
}
TRIP_TYPES = {1: "street_hail", 2: "dispatch"}


def field_map(columns, expected):
    """Resolve known fields case-insensitively without silently picking duplicates."""
    fields = {}
    for column in columns:
        key = column.lower()
        if key in expected:
            if key in fields:
                raise ValueError(f"Ambiguous input columns: {fields[key]}, {column}")
            fields[key] = column
    return fields


def counts(values):
    return {str(key): int(count) for key, count in values.value_counts().items() if count}


def clean_fare(trips, service, *, fare_high=500.0, total_high=500.0):
    """Return (row-preserved DataFrame, quality report). Amounts are USD."""
    if service not in {"yellow", "green"}:
        raise ValueError("service must be yellow or green")
    thresholds = {"fare_amount": fare_high, "total_amount": total_high}
    if any(not math.isfinite(v) or v <= 0 for v in thresholds.values()):
        raise ValueError("High thresholds must be finite positive amounts")
    code_specs = {
        "payment_type": PAYMENT_CODES,
        "ratecodeid": RATE_CODES,
    }
    if service == "green":
        code_specs["trip_type"] = TRIP_TYPES
    fields = field_map(trips.columns, set(MONEY) | code_specs.keys())
    if missing_required := thresholds.keys() - fields.keys():
        raise ValueError(f"Missing required money fields: {sorted(missing_required)}")

    out = trips.rename(columns={fields[c]: c for c in MONEY if c in fields})
    report = {
        "service": service, "trip_rows_before": len(trips), "trip_rows_after": len(out),
        "high_threshold_usd_strictly_greater": thresholds, "money_fields": {}, "codes": {},
        "absent_money_columns": [c for c in MONEY if c not in fields],
    }
    missing_money = np.zeros(len(out), dtype=bool)
    negative_money = np.zeros(len(out), dtype=bool)
    high_core = np.zeros(len(out), dtype=bool)
    for field in MONEY:
        if field not in fields:
            continue
        raw = out[field]
        value = pd.to_numeric(raw, errors="coerce").astype("float64")
        value = value.where(np.isfinite(value))
        missing = value.isna()
        invalid = missing & raw.notna()
        negative = value.lt(0)
        zero = value.eq(0)
        out[field] = value
        missing_money |= missing.to_numpy()
        negative_money |= negative.to_numpy()
        stats = {
            "source_null": int(raw.isna().sum()),
            "invalid_numeric": int(invalid.sum()),
            "missing_after_conversion": int(missing.sum()),
            "negative": int(negative.sum()), "zero": int(zero.sum()),
        }
        report["money_fields"][field] = stats
        if field in thresholds:
            high = value.gt(thresholds[field])
            positive = value.gt(0)
            usable = positive & ~high
            high_core |= high.to_numpy()
            flag_codes = np.select([invalid, missing, negative, zero, high], [0, 1, 2, 3, 4], default=5)
            out[f"{field}_flag"] = pd.Categorical.from_codes(
                flag_codes, ["invalid_numeric", "missing", "negative", "zero", "high_review", "positive_in_range"]
            )
            out[f"{field}_usable"] = usable
            stats.update(
                high_review=int(high.sum()), usable=int(usable.sum()),
                median_positive_usd=float(value[positive].median()) if positive.any() else None,
                median_usable_usd=float(value[usable].median()) if usable.any() else None,
            )

    for column, labels in code_specs.items():
        if column in fields:
            raw = out[fields[column]]
            label = pd.to_numeric(raw, errors="coerce").map(labels)
            label = label.where(label.notna(), "unrecognized").mask(raw.isna(), "missing")
        else:
            label = pd.Series("column_absent", index=out.index)
        out[f"{column}_label"] = pd.Categorical(label)
        report["codes"][column] = {
            "column_present": column in fields,
            "counts": counts(out[f"{column}_label"]),
            "negative_base_fare": counts(out.loc[out["fare_amount"].lt(0), f"{column}_label"]),
            "negative_total": counts(out.loc[out["total_amount"].lt(0), f"{column}_label"]),
            "zero_total": counts(out.loc[out["total_amount"].eq(0), f"{column}_label"]),
        }
    report["trip_rows_with_flags"] = {
        "any_present_money_missing": int(missing_money.sum()),
        "any_present_money_negative": int(negative_money.sum()),
        "either_core_amount_high": int(high_core.sum()),
    }
    return out, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", nargs="+", type=Path, required=True)
    parser.add_argument("--service", choices=["yellow", "green"])
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--fare-high", type=float, default=500)
    parser.add_argument("--total-high", type=float, default=500)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)
    for path in args.input:
        service = args.service or path.name.split("_")[0]
        if service not in {"yellow", "green"}:
            parser.error(f"Cannot infer taxi service for {path.name}; pass --service")
        parquet = pq.ParquetFile(path)
        columns = None
        if args.report_only:
            supported = set(MONEY) | {"payment_type", "ratecodeid", "trip_type"}
            columns = list(field_map(parquet.schema_arrow.names, supported).values())
        trips = parquet.read(columns=columns).to_pandas(ignore_metadata=args.report_only)
        cleaned, report = clean_fare(
            trips, service, fare_high=args.fare_high, total_high=args.total_high
        )
        report["source_file"] = path.name
        if not args.report_only:
            output = args.outdir / f"{path.stem}_fare_clean.parquet"
            cleaned.to_parquet(output, index=False, engine="pyarrow")
        report_file = args.outdir / f"{path.stem}_fare_quality.json"
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(report_file, flush=True)
        del trips, cleaned


if __name__ == "__main__":
    main()
