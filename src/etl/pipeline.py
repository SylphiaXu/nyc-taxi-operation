"""Combine the reviewed A/B/C transformations for 2025 source files.

Run from the repository root: python -m src.etl.pipeline --help
This entry point preserves source-row identity and writes one atomic output per source.
"""
from __future__ import annotations

import argparse
from collections import Counter
import glob
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .fare_weather import run_fare_weather
from .time import CONTEXT, transform
from .zones import clean_location

ROOT = Path(__file__).resolve().parents[2]
SOURCE_NAME = re.compile(r"(yellow|green)_tripdata_(2025-(?:0[1-9]|1[0-2]))\.parquet")


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def enrich_batch(raw, *, service, month, source_file, first_row, zones, weather, calendar_keys):
    """Return the same rows in the same order; each metric keeps its own quality mask."""
    times = transform(raw, service, source_file, month, first_row)
    result, _ = run_fare_weather(raw, weather, service=service, source_month=month)
    # C's numeric fare values and flags remain authoritative; add A's time fields.
    for column in times.columns:
        if column not in CONTEXT:
            result[column] = times[column].array
    result['trip_distance'] = pd.to_numeric(result['trip_distance'], errors='coerce')
    for column in ['PULocationID', 'DOLocationID']:
        result[column] = pd.to_numeric(result[column], errors='coerce').astype('Int32')
    result = clean_location(result, zones)
    result['calendar_matched'] = result['pickup_date_key'].isin(calendar_keys)
    if len(result) != len(raw) or not result.index.equals(raw.index):
        raise RuntimeError('A transformation changed input row identity')
    return result


def process_file(source, output_dir, zones, weather, calendar_keys, batch_size=250_000):
    matched = SOURCE_NAME.fullmatch(source.name)
    if not matched:
        raise ValueError('The integrated weather/fare workflow currently supports 2025 monthly Yellow/Green source names only')
    service, month = matched.groups()
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f'{source.stem}_enriched.parquet'
    first_row = 0
    flags = Counter()
    with pq.ParquetFile(source) as parquet, TemporaryDirectory(dir=output_dir) as temp:
        staging = Path(temp) / target.name
        writer = None
        try:
            for batch in parquet.iter_batches(batch_size=batch_size):
                raw = batch.to_pandas(ignore_metadata=True)
                result = enrich_batch(
                    raw, service=service, month=month, source_file=source.name,
                    first_row=first_row, zones=zones, weather=weather, calendar_keys=calendar_keys,
                )
                table = pa.Table.from_pandas(result, preserve_index=False)
                if writer is None:
                    writer = pq.ParquetWriter(staging, table.schema, compression='zstd')
                    schema = table.schema
                writer.write_table(table.cast(schema))
                for column in ['is_valid_pickup_time', 'is_valid_duration', 'calendar_matched',
                               'weather_matched', 'fare_amount_usable', 'total_amount_usable']:
                    flags[column] += int(result[column].sum())
                first_row += len(result)
        finally:
            if writer is not None:
                writer.close()
        if first_row != parquet.metadata.num_rows or not first_row:
            raise RuntimeError('Empty or mismatched source/output row counts')
        if pq.ParquetFile(staging).metadata.num_rows != first_row:
            raise RuntimeError('Written output row count mismatch')
        report = {
            'source_file': source.name, 'source_sha256': digest(source),
            'source_rows': first_row, 'output_rows': first_row, 'counts': dict(flags),
            'row_key': ['source_file', 'source_row_number'], 'status': 'PASS',
            'scope': '2025 integrated time, zone, fare and weather transformations',
            'note': 'Counts are summed across batches; no batch median is used as a whole-file median.',
        }
        report_path = Path(temp) / f'{source.stem}_quality.json'
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        staging.replace(target)
        report_path.replace(output_dir / report_path.name)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', nargs='+', required=True, help='Source paths or quoted globs; 2025 only')
    parser.add_argument('--zones', type=Path, default=ROOT/'data/reference/zones.csv')
    parser.add_argument('--calendar', type=Path, default=ROOT/'data/reference/calendar.csv')
    parser.add_argument('--weather', type=Path, required=True, help='C-reviewed weather_zone_hour.parquet')
    parser.add_argument('--out-dir', type=Path, default=ROOT/'data/processed/integrated')
    parser.add_argument('--batch-size', type=int, default=250_000)
    args = parser.parse_args()
    if args.batch_size <= 0:
        parser.error('--batch-size must be positive')
    paths = []
    for pattern in args.input:
        found = sorted(Path(p) for p in glob.glob(pattern, recursive=True))
        if not found:
            parser.error(f'No source file matches: {pattern}')
        paths.extend(found)
    if len({p.resolve() for p in paths}) != len(paths) or len({p.name for p in paths}) != len(paths):
        parser.error('Duplicate source paths or duplicate filenames are not allowed')
    if any(not SOURCE_NAME.fullmatch(p.name) for p in paths):
        parser.error('Integrated workflow is restricted to 2025 Yellow/Green source files; 2026 weather extension is pending')
    zones = pd.read_csv(args.zones, keep_default_na=False)
    if not zones.LocationID.is_unique:
        parser.error('Duplicate zone lookup keys')
    calendar = pd.read_csv(args.calendar)
    if not calendar.date_key.is_unique:
        parser.error('Duplicate calendar keys')
    weather = pd.read_parquet(args.weather)
    for source in paths:
        report = process_file(source, args.out_dir, zones, weather, set(calendar.date_key), args.batch_size)
        print(f"{source.name}: {report['output_rows']:,} rows; checks passed", flush=True)


if __name__ == '__main__':
    main()
