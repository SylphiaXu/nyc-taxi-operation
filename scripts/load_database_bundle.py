"""Verify a prepared handoff, then load it transactionally by source.

Extract the ZIP yourself first. This script does not execute files from the bundle.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pandas as pd
from src.database.connection import connect
from src.database.loaders import (POLICY,sha256,initialize,load_references,
    load_prepared_source,refresh_city_summary,load_normalized_weather)
from src.database.queries import warehouse_check


def validate_bundle(directory):
    directory=Path(directory).resolve()
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if manifest['metric_policy']!=POLICY:raise ValueError('Unknown metric policy')
    artifacts=manifest['artifacts']
    for relative,expected in artifacts.items():
        path=(directory/relative).resolve()
        if not path.is_relative_to(directory):raise ValueError('Bundle path leaves the selected directory')
        if path.stat().st_size!=expected['bytes'] or sha256(path)!=expected['sha256']:
            raise ValueError(f'Bundle bytes changed: {relative}')
    sources=sorted((directory/'sources').glob('*_zone_hour.json'))
    if len(sources)!=manifest['source_files']:raise ValueError('Unexpected source count')
    for path in sources:
        if path.relative_to(directory).as_posix() not in artifacts:raise ValueError('Unlisted source metadata')
        meta=json.loads(path.read_text(encoding='utf-8'))
        aggregate=(path.parent/meta['aggregate_file']).resolve()
        if not aggregate.is_relative_to(directory) or aggregate.relative_to(directory).as_posix() not in artifacts:
            raise ValueError('Unlisted source aggregate')
    # Line endings differ on Windows: compare reference values, not their file hashes.
    for name in ['calendar.csv','zones.csv','weather_zone_lookup.csv']:
        pd.testing.assert_frame_equal(pd.read_csv(directory/'reference'/name),pd.read_csv(ROOT/'data/reference'/name))
    return manifest,sources


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--env-file',type=Path)
    parser.add_argument('--validate-only',action='store_true')
    args=parser.parse_args()
    manifest,sources=validate_bundle(args.directory)
    print(f"Bundle verified: {len(sources)} sources; {manifest['input_rows']:,} input records",flush=True)
    if args.validate_only:return
    with connect(args.env_file,autocommit=True) as db:
        initialize(db);load_references(db)
        for index,path in enumerate(sources,1):
            result=load_prepared_source(db,path)
            print(f"{index}/{len(sources)} {result['source_file']}: {result['status']}",flush=True)
        refresh_city_summary(db,replace=True)
        weather=args.directory/'reference/weather_grid_hours_2025.csv.gz'
        if weather.exists():load_normalized_weather(db,weather,weather.with_suffix('').with_suffix('.json'))
        check=warehouse_check(db)
        for key in ['input_rows','raw_source_bytes','valid_pickup_rows','valid_duration_rows']:
            if int(check['sources'][key])!=manifest[key]:
                raise ValueError(f'{key}: database scope differs from selected bundle; inspect available sources')
        output=ROOT/'outputs/database_check.json';output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(check,default=str,indent=2),encoding='utf-8')
        print(json.dumps(check,default=str,indent=2))
        print('Database loaded and reconciled. Saved outputs/database_check.json',flush=True)


if __name__=='__main__':main()
