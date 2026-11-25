#!/usr/bin/env python3
"""Repair timezone annotation in the NYC taxi weather zone-hour Parquet.

Use the previously supplied weather_zone_hour.csv.gz as authoritative source.
The CSV's pickup_hour is a naive America/New_York wall-clock label, while
its time_utc is an explicitly UTC timestamp. Write a corrected Parquet in
bounded chunks using standard PyArrow; do not overwrite the existing file.

Run from 5400_C_deliverables:
    python repair_weather_parquet.py
    python verify_parquet.py weather_zone_hour_fixed.parquet
"""
from pathlib import Path
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

INPUT = Path('weather_zone_hour.csv.gz')
OUTPUT = Path('weather_zone_hour_fixed.parquet')
EXPECTED_ROWS = 2_294_596
CHUNKSIZE = 50_000

if not INPUT.is_file():
    raise SystemExit(f'Missing {INPUT.name}: run this script inside 5400_C_deliverables')
if OUTPUT.exists():
    raise SystemExit(f'{OUTPUT.name} already exists; leave it intact until you check it, or rename it before rerunning')

writer = None
count = 0
try:
    for chunk in pd.read_csv(INPUT, chunksize=CHUNKSIZE, parse_dates=['pickup_hour']):
        chunk['pickup_hour'] = pd.to_datetime(chunk['pickup_hour'], errors='raise')
        chunk['time_utc'] = pd.to_datetime(chunk['time_utc'], utc=True, errors='raise')
        if chunk['pickup_hour'].dt.tz is not None:
            raise AssertionError('pickup_hour must be naive local time, not UTC')
        converted = chunk['time_utc'].dt.tz_convert('America/New_York').dt.tz_localize(None)
        if not converted.eq(chunk['pickup_hour']).all():
            raise AssertionError('pickup_hour does not match New York local time')
        if chunk['is_rainy'].dtype != bool or chunk['is_dry'].dtype != bool:
            raise AssertionError('Expected boolean rain indicators')
        table = pa.Table.from_pandas(chunk, preserve_index=False)
        if writer is None:
            writer = pq.ParquetWriter(OUTPUT, table.schema, compression='snappy')
        writer.write_table(table)
        count += len(chunk)
finally:
    if writer is not None:
        writer.close()

if count != EXPECTED_ROWS:
    raise AssertionError(f'Wrong row count: {count} instead of {EXPECTED_ROWS}')

p = pd.read_parquet(OUTPUT, columns=['zone_id','pickup_hour','time_utc'])
assert p['pickup_hour'].dt.tz is None, 'pickup_hour should be timezone-naive'
assert p['pickup_hour'].min() == pd.Timestamp('2025-01-01 00:00:00')
assert p['pickup_hour'].max() == pd.Timestamp('2025-12-31 23:00:00')
assert not p.duplicated(['zone_id', 'pickup_hour']).any()
print(f'SUCCESS: saved {OUTPUT} with {count:,} rows.')
print('pickup_hour: naive New York local time (correct for taxi join).')
print('time_utc: explicit UTC (correct for weather provenance).')
print('Next: python verify_parquet.py weather_zone_hour_fixed.parquet')
