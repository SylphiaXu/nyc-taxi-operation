"""Prepare a compact, checksummed warehouse handoff from reviewed time outputs.

No database connection or credentials are needed. Raw trip files stay in Drive.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import duckdb
import pandas as pd
from src.database.loaders import save_prepared_source,sha256,POLICY


def export_weather_snapshot(source,directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    with duckdb.connect() as engine:
        engine.execute("SET memory_limit='1GB'")
        engine.read_parquet(str(source)).create_view('w')
        rows,keys=engine.execute('SELECT count(*),count(DISTINCT(zone_id,time_utc)) FROM w').fetchone()
        if rows!=keys:raise ValueError('Duplicate source zone-hour weather keys')
        conflicts=engine.execute('''SELECT count(*) FROM (SELECT weather_grid_id,time_utc FROM w GROUP BY ALL
          HAVING count(DISTINCT(temperature_2m,precipitation,rain,snowfall,wind_speed_10m,is_rainy,is_dry,weather_class))<>1)''').fetchone()[0]
        if conflicts:raise ValueError('Shared grids have conflicting source weather measurements')
        frame=engine.execute('''SELECT DISTINCT weather_grid_id,CAST(time_utc AS TIMESTAMPTZ) hour_start_utc,
          temperature_2m,precipitation,rain,snowfall,wind_speed_10m,is_rainy,is_dry,weather_class
          FROM w ORDER BY weather_grid_id,hour_start_utc''').fetchdf()
        zones=engine.execute('SELECT count(DISTINCT zone_id) FROM w').fetchone()[0]
        mapping=engine.execute('SELECT DISTINCT zone_id,weather_grid_id FROM w').fetchdf()
    reference=pd.read_csv(ROOT/'data/reference/weather_zone_lookup.csv')[['LocationID','weather_grid_id']].rename(columns={'LocationID':'zone_id'})
    matched=mapping.merge(reference,on='zone_id',how='left',suffixes=('_actual','_reference'),validate='one_to_one')
    if not matched.weather_grid_id_actual.eq(matched.weather_grid_id_reference).all():raise ValueError('Source weather mapping changed')
    if frame.isna().any().any():raise ValueError('Missing weather snapshot data')
    target=directory/'weather_grid_hours_2025.csv.gz'
    frame.to_csv(target,index=False,compression={'method':'gzip','mtime':0})
    metadata={'dataset_name':Path(source).name,'source_sha256':sha256(source),
      'normalized_sha256':sha256(target),'source_zone_hour_rows':rows,'grid_hour_rows':len(frame),
      'zones':zones,'grids':frame.weather_grid_id.nunique(),
      'min_hour_utc':frame.hour_start_utc.min().isoformat(),'max_hour_utc':frame.hour_start_utc.max().isoformat(),
      'normalization':'Lossless unique weather_grid_id + UTC hour; identical repeated zone measurements checked',
      'provider':'Open-Meteo Historical Weather API / Copernicus ERA5',
      'attribution_url':'https://open-meteo.com/en/docs/historical-weather-api',
      'terms_url':'https://open-meteo.com/en/terms','data_license':'CC BY 4.0',
      'project_source_provenance':'docs/data_sources/weather_provenance.json',
      'coverage_note':'C-reviewed 2025 zone-hour data; both ambiguous local fall-back hours excluded; no 2026 weather included'}
    meta=target.with_suffix('').with_suffix('.json')
    meta.write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    return target,meta


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--time-directory',type=Path,required=True)
    parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--weather',type=Path)
    parser.add_argument('--zip',type=Path)
    parser.add_argument('--publish-weather-snapshot',action='store_true')
    args=parser.parse_args();args.out_dir.mkdir(parents=True,exist_ok=True)
    reports=sorted(args.time_directory.glob('qa_*_tripdata_*.json'))
    if not reports:raise ValueError('No reviewed per-source QA files')
    for quality in reports:
        qa=json.loads(quality.read_text())
        detail=args.time_directory/'data'/('trip_time_'+qa['source_file'])
        result=save_prepared_source(detail,quality,args.out_dir/'sources')
        print(json.dumps(result),flush=True)
    references=args.out_dir/'reference';references.mkdir(exist_ok=True)
    for name in ['calendar.csv','zones.csv','weather_zone_lookup.csv']:
        shutil.copy2(ROOT/'data/reference'/name,references/name)
    if args.weather:
        files=export_weather_snapshot(args.weather,references)
        if args.publish_weather_snapshot:
            for source in files:shutil.copy2(source,ROOT/'data/reference'/source.name)
    metadata=[json.loads(path.read_text()) for path in (args.out_dir/'sources').glob('*.json')]
    manifest={'metric_policy':POLICY,'source_files':len(metadata),
              'input_rows':sum(m['stats']['n'] for m in metadata),
              'raw_source_bytes':sum(m['qa']['source_bytes'] for m in metadata),
              'valid_pickup_rows':sum(m['stats']['valid_pickup'] for m in metadata),
              'valid_duration_rows':sum(m['stats']['valid_duration'] for m in metadata),
              'artifacts':{str(path.relative_to(args.out_dir)).replace('\\','/'):{'bytes':path.stat().st_size,'sha256':sha256(path)}
                           for path in sorted(args.out_dir.rglob('*')) if path.is_file() and path.name!='manifest.json'},
              'detail_note':'Only derived zone-hour tables are included; original and cleaned trip-level records stay in Drive',
              'weather_note':'Weather snapshot covers audited 2025 only; zone/time sources extend through Sep 2026'}
    (args.out_dir/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    if args.zip:
        args.zip.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(args.zip,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
            for path in sorted(args.out_dir.rglob('*')):
                if path.is_file():archive.write(path,path.relative_to(args.out_dir))
        print(json.dumps({'zip_bytes':args.zip.stat().st_size,'source_files':len(metadata),'input_rows':manifest['input_rows']}),flush=True)


if __name__=='__main__':main()
