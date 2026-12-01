#!/usr/bin/env python3
"""APAN5400, C: validate ERA5 hourly weather, map it to NYC taxi zones,
and build a DST-safe zone-hour dimension. Python >=3.10, pandas, pyarrow.

Example:
python prepare_weather.py --weather NYC_Hourly_Weather_2025_ERA5.csv \
    --lookup NYC_Taxi_Zone_Weather_Lookup.csv --outdir output \
    --provenance PROVENANCE_AND_VALIDATION.json

If pyarrow is unavailable, writes a lossless .csv.gz fallback and explains how
one can create Parquet after installing pyarrow. No taxi trip data is required.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

NYC_TZ = 'America/New_York'
WEATHER_NUMERIC = ['temperature_2m', 'precipitation', 'rain', 'snowfall', 'wind_speed_10m']
NEEDED_WEATHER = ['weather_grid_id', 'pickup_hour', 'time_utc', 'precipitation_window_end_utc',
                  'is_dst_ambiguous_hour', 'is_rainy', 'is_dry', 'weather_class'] + WEATHER_NUMERIC
NEEDED_ZONE = ['LocationID', 'borough', 'zone', 'weather_grid_id']


def _bool_values(s: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(s):
        return s.fillna(False)
    return s.astype('string').str.strip().str.lower().map({'true': True, 'false': False})


def load_and_validate(weather_path: str | Path, lookup_path: str | Path,
                      provenance_path: str | Path | None = None):
    weather_path, lookup_path = Path(weather_path), Path(lookup_path)
    w = pd.read_csv(weather_path, encoding='utf-8-sig', low_memory=False)
    z = pd.read_csv(lookup_path, encoding='utf-8-sig', low_memory=False)
    assert not (set(NEEDED_WEATHER) - set(w.columns)), f'Missing weather columns: {set(NEEDED_WEATHER)-set(w.columns)}'
    assert not (set(NEEDED_ZONE) - set(z.columns)), f'Missing lookup columns: {set(NEEDED_ZONE)-set(z.columns)}'
    assert not w.empty and not z.empty
    assert z['LocationID'].notna().all()
    assert not z['LocationID'].duplicated().any(), 'Duplicate TLC LocationID in lookup'
    assert set(z['LocationID']) == set(range(2, 264)), 'Lookup must contain official TLC zone IDs 2–263'
    assert z['weather_grid_id'].notna().all() and z['borough'].notna().all()
    assert len(set(w['weather_grid_id'])) == 8, 'Unexpected number of ERA5 weather grids'
    assert set(w['weather_grid_id']) == set(z['weather_grid_id']), 'Weather/lookup grid mismatch'
    assert not w.duplicated(['weather_grid_id', 'time_utc']).any(), 'Duplicate grid-UTC hour'

    for c in WEATHER_NUMERIC:
        w[c] = pd.to_numeric(w[c], errors='coerce')
    assert w[WEATHER_NUMERIC].notna().all().all(), 'Missing or invalid weather measurement'
    assert (w[['precipitation','rain','snowfall','wind_speed_10m']] >= 0).all().all(), 'Negative precipitation/wind'
    for c in ['is_dst_ambiguous_hour','is_rainy','is_dry']:
        w[c] = _bool_values(w[c])
        assert w[c].notna().all(), f'Invalid boolean {c}'
    w['pickup_hour'] = pd.to_datetime(w['pickup_hour'], errors='coerce')
    w['time_utc'] = pd.to_datetime(w['time_utc'], utc=True, errors='coerce')
    w['precipitation_window_end_utc'] = pd.to_datetime(w['precipitation_window_end_utc'], utc=True, errors='coerce')
    assert w[['pickup_hour','time_utc','precipitation_window_end_utc']].notna().all().all()
    assert w['pickup_hour'].dt.minute.eq(0).all() and w['pickup_hour'].dt.second.eq(0).all()
    assert w['time_utc'].dt.minute.eq(0).all() and w['time_utc'].dt.second.eq(0).all()
    assert (w['time_utc'] + pd.Timedelta(hours=1)).eq(w['precipitation_window_end_utc']).all(), 'Precipitation hour misaligned'
    local_from_utc = w['time_utc'].dt.tz_convert(NYC_TZ).dt.tz_localize(None)
    assert local_from_utc.eq(w['pickup_hour']).all(), 'UTC -> America/New_York hour mismatch'
    assert w['is_rainy'].eq(w['rain'] > 0).all()
    assert w['is_dry'].eq(w['precipitation'] == 0).all()
    inferred = pd.Series('other_precipitation', index=w.index)
    inferred.loc[w['precipitation'] == 0] = 'dry'
    inferred.loc[w['rain'] > 0] = 'rain'
    assert w['weather_class'].eq(inferred).all(), 'Weather class is inconsistent'
    for grid, part in w.groupby('weather_grid_id', sort=False):
        ts = part['time_utc'].sort_values()
        assert ts.diff().iloc[1:].eq(pd.Timedelta(hours=1)).all(), f'Noncontinuous UTC sequence in {grid}'

    ambiguous = w['pickup_hour'].dt.tz_localize(
        NYC_TZ, ambiguous='NaT', nonexistent='shift_forward'
    ).isna()
    assert ambiguous.eq(w['is_dst_ambiguous_hour']).all(), 'Incorrect ambiguous-hour flags'
    ambiguous_hours = sorted(w.loc[ambiguous, 'pickup_hour'].dt.strftime('%Y-%m-%d %H:%M').unique())
    assert w.loc[~w['is_dst_ambiguous_hour']].duplicated(['weather_grid_id','pickup_hour']).sum() == 0, 'Local duplicate after DST exclusion'

    sha = hashlib.file_digest(open(weather_path,'rb'), 'sha256').hexdigest()
    published_sha = None
    if provenance_path is not None:
        provenance = json.loads(Path(provenance_path).read_text(encoding='utf-8-sig'))
        years = sorted(set(w['pickup_hour'].dt.year))
        if len(years) == 1:
            published_sha = provenance.get('years',{}).get(str(years[0]), {}).get('sha256')
        if published_sha and sha != published_sha:
            raise AssertionError('Weather file SHA-256 differs from provenance JSON')
    report = {
        'input': {'weather_filename': weather_path.name, 'lookup_filename': lookup_path.name,
                  'weather_sha256': sha, 'published_sha256_matches': bool(published_sha == sha) if published_sha else None},
        'weather': {
            'rows': len(w), 'grids': w['weather_grid_id'].nunique(),
            'utc_start': w['time_utc'].min().isoformat(), 'utc_end': w['time_utc'].max().isoformat(),
            'local_start': str(w['pickup_hour'].min()), 'local_end': str(w['pickup_hour'].max()),
            'missing_measurements': {col: int(w[col].isna().sum()) for col in WEATHER_NUMERIC},
            'duplicate_grid_utc': int(w.duplicated(['weather_grid_id','time_utc']).sum()),
            'duplicate_grid_local_before_dst_exclusion': int(w.duplicated(['weather_grid_id','pickup_hour']).sum()),
            'dst_ambiguous_grid_rows_excluded': int(w['is_dst_ambiguous_hour'].sum()),
            'dst_hour_local': ambiguous_hours[0] if len(ambiguous_hours) == 1 else None,
            'dst_ambiguous_hours_local': ambiguous_hours,
            'classes_grid_hours': {str(k):int(v) for k,v in w['weather_class'].value_counts().items()},
            'grids_row_counts': {str(k):int(v) for k,v in w['weather_grid_id'].value_counts().items()},
            'units': {'temperature_2m':'C','precipitation':'mm','rain':'mm','snowfall':'cm','wind_speed_10m':'km/h'},
            'source': 'Open-Meteo Historical Weather API, ERA5 reanalysis (not direct zone observations)',
            'grid_resolution_degrees': 0.25},
        'zone_lookup': {'rows':len(z), 'unique_zone_ids': int(z.LocationID.nunique()),
            'zone_id_range':[int(z.LocationID.min()),int(z.LocationID.max())],
            'weather_grids':int(z.weather_grid_id.nunique()),
            'borough_counts':{str(k):int(v) for k,v in z['borough'].value_counts().items()},
            'zones_by_grid':{str(k):int(v) for k,v in z['weather_grid_id'].value_counts().items()},
            'duplicate_zone_ids':int(z['LocationID'].duplicated().sum())},
        'join_validation': {
            'status': 'PENDING: real Yellow/Green trip data not provided',
            'trip_row_count_before_after': None,'trip_weather_match_rate':None,
            'invalid_trip_zones':None,'invalid_trip_timestamps':None,
            'excluded_fall_back_trip_rows':None,
        },
        'fare_validation': {'status':'PENDING: real Yellow/Green trip data and data dictionaries not provided'},
    }
    return w, z, report


def build_zone_hour(w: pd.DataFrame, z: pd.DataFrame) -> tuple[pd.DataFrame,dict]:
    """Many zones per grid-hour; unique (zone_id, local pickup_hour). DST fall-back is removed."""
    safe = w.loc[~w['is_dst_ambiguous_hour']].copy()
    keep = ['weather_grid_id','pickup_hour','time_utc','temperature_2m','precipitation','rain',
            'snowfall','wind_speed_10m','is_rainy','is_dry','weather_class']
    out = z[NEEDED_ZONE].merge(safe[keep], on='weather_grid_id', how='left', validate='many_to_many')
    out = out.rename(columns={'LocationID': 'zone_id','zone': 'zone_name'})
    out = out.sort_values(['zone_id','pickup_hour'], kind='stable').reset_index(drop=True)
    assert not out[keep].isna().any().any(), 'Missing zone-weather mappings'
    assert len(out) == sum(w.loc[~w.is_dst_ambiguous_hour].groupby('weather_grid_id').size().mul(z.weather_grid_id.value_counts(), fill_value=0))
    assert not out.duplicated(['zone_id','pickup_hour']).any(), 'Trip join would duplicate rows'
    assert out.groupby('zone_id')['pickup_hour'].nunique().eq(out['pickup_hour'].nunique()).all(), 'Zone not fully covered'
    counts = {'zone_hour_rows':int(len(out)), 'unique_zone_hours':int(out[['zone_id','pickup_hour']].drop_duplicates().shape[0]),
              'local_hours_per_zone':int(out.groupby('zone_id').size().min()),
              'excluded_zone_hour_rows_due_to_fallback':int(sum(w.loc[w.is_dst_ambiguous_hour].groupby('weather_grid_id').size().mul(z.weather_grid_id.value_counts(), fill_value=0))),
              'zone_hour_missing_weather':int(out['temperature_2m'].isna().sum()),
              'zone_hour_duplicate_keys':int(out.duplicated(['zone_id','pickup_hour']).sum()),
              'weather_grid_count':int(out['weather_grid_id'].nunique()),
              'local_hour_start':str(out.pickup_hour.min()),'local_hour_end':str(out.pickup_hour.max())}
    return out, counts


def merge_trips_to_zone_weather(trips:pd.DataFrame, weather_zone_hour:pd.DataFrame,
                                pickup_col:str, zone_col:str='PULocationID') -> tuple[pd.DataFrame,dict]:
    """Attach weather to trips without multiplying trips; retains unmatched trips with NaNs.

    Taxi pickup timestamps are naive America/New_York local time. Ambiguous fall-back
    trips are marked and excluded from the joined subset, but returned as unmatched
    to preserve record count. Trips in the spring-forward nonexistent hour are marked.
    """
    if pickup_col not in trips or zone_col not in trips:
        raise ValueError('Missing taxi pickup timestamp / PULocationID')
    assert not weather_zone_hour.duplicated(['zone_id','pickup_hour']).any()
    x = trips.copy()
    x['_original_row_index'] = range(len(x))
    x['_pickup_hour'] = pd.to_datetime(x[pickup_col], errors='coerce').dt.floor('h')
    x['_zone_id'] = pd.to_numeric(x[zone_col], errors='coerce').astype('Int64')
    x['weather_dst_excluded'] = x['_pickup_hour'].eq(pd.Timestamp('2025-11-02 01:00'))
    # Generalize 2026 repeated hour if using a 2026 table, but 2025 is the submitted scope.
    if x['_pickup_hour'].dt.year.eq(2026).any():
        x['weather_dst_excluded'] |= x['_pickup_hour'].eq(pd.Timestamp('2026-11-01 01:00'))
    x['weather_invalid_zone'] = ~x['_zone_id'].isin(weather_zone_hour['zone_id'])
    x['weather_invalid_pickup_time'] = x['_pickup_hour'].isna()
    x['weather_spring_gap'] = x['_pickup_hour'].eq(pd.Timestamp('2025-03-09 02:00')) | x['_pickup_hour'].eq(pd.Timestamp('2026-03-08 02:00'))
    key = ['zone_id','pickup_hour']
    right = weather_zone_hour.rename(columns={'zone_id':'_zone_id','pickup_hour':'_pickup_hour'})
    right = right.drop(columns=['borough','zone_name'],errors='ignore')
    safe_left = x.loc[~x.weather_dst_excluded]
    joined = safe_left.merge(right,on=['_zone_id','_pickup_hour'],how='left',validate='many_to_one', indicator='_weather_merge',sort=False)
    excluded = x.loc[x.weather_dst_excluded].copy()
    for c in right.columns.difference(['_zone_id','_pickup_hour']):
        excluded[c] = pd.NA
    excluded['_weather_merge'] = 'left_only'
    joined = pd.concat([joined, excluded],ignore_index=True).sort_values('_original_row_index', kind='stable')
    assert len(joined) == len(trips), 'Weather join multiplied or removed trip rows'
    summary = {'trip_rows_before':int(len(trips)), 'trip_rows_after':int(len(joined)),
              'matched':int((joined['_weather_merge']=='both').sum()),
              'unmatched':int((joined['_weather_merge']!='both').sum()),
              'match_rate':float((joined['_weather_merge']=='both').mean()) if len(joined) else None,
              'dst_fall_back_excluded':int(joined['weather_dst_excluded'].sum()),
              'spring_nonexistent_hour':int(joined['weather_spring_gap'].sum()),
              'invalid_zone':int(joined['weather_invalid_zone'].sum()),
              'missing_timestamp':int(joined['weather_invalid_pickup_time'].sum())}
    return joined.drop(columns=['_original_row_index']),summary


def main() -> None:
    ap = argparse.ArgumentParser(description='Build DST-safe NYC taxi zone-hour weather data')
    ap.add_argument('--weather', required=True, help='ERA5 hourly weather CSV')
    ap.add_argument('--lookup', required=True, help='NYC Taxi Zone Weather Lookup CSV')
    ap.add_argument('--provenance', default=None, help='Optional source provenance JSON for SHA-256 verification')
    ap.add_argument('--outdir', default='output', help='Output directory')
    ap.add_argument('--format', choices=['auto','parquet','csv'], default='auto', help='Parquet preferred; CSV.gz fallback')
    args = ap.parse_args()
    outdir = Path(args.outdir);outdir.mkdir(parents=True,exist_ok=True)
    w,z,report = load_and_validate(args.weather, args.lookup,args.provenance)
    out,counts = build_zone_hour(w,z)
    report['zone_hour'] = counts
    report['created_utc'] = datetime.now(timezone.utc).isoformat()
    (outdir/'weather_quality_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    target = outdir/'weather_zone_hour.parquet'
    output_format = 'parquet'
    try:
        if args.format == 'csv':
            raise ImportError('CSV was explicitly selected')
        out.to_parquet(target, index=False, engine='pyarrow', compression='snappy')
    except ImportError as exc:
        if args.format == 'parquet':
            raise RuntimeError('pyarrow is needed for Parquet: python -m pip install pyarrow') from exc
        output_format='csv.gz'
        target=outdir/'weather_zone_hour.csv.gz'
        out.to_csv(target,index=False,compression={'method':'gzip','compresslevel':1})
        print('pyarrow unavailable or CSV selected; wrote .csv.gz instead. Install pyarrow then rerun for Parquet.')
    report['zone_hour']['output_file'] = target.name
    report['zone_hour']['output_format'] = output_format
    (outdir/'weather_quality_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'weather_grid_rows':report['weather']['rows'], 'zones':report['zone_lookup']['rows'],
            'join_safe_zone_hour_rows': len(out), 'dst_zone_hour_exclusions':counts['excluded_zone_hour_rows_due_to_fallback'],
            'output_file':str(target), 'trip_join':'pending taxi trip files'},ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
