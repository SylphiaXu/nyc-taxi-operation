"""Reproduce PostgreSQL loading from checksummed public TLC sources.

Default: actual January 2025 Green (48,326 rows). --full: all 42 reviewed sources.
The isolated CI database is disposable; output reports and the dump contain no credentials.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pandas as pd
import pyarrow.parquet as pq
from src.database.connection import connect
from src.database.loaders import (initialize,load_references,prepare_time_source,store_source_aggregate,
                                  load_normalized_weather,refresh_city_summary,sha256)
from src.database.queries import warehouse_check,zone_summary,city_time_profile
from src.etl.time import transform,to_arrow,CONTEXT


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full',action='store_true')
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/database_verification')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    work=ROOT/'.local/real_verification';work.mkdir(parents=True,exist_ok=True)
    expected=pd.read_csv(ROOT/'reports/quality/time/by_source_file.csv')
    if not args.full:expected=expected[expected.source_file.eq('green_tripdata_2025-01.parquet')]
    reports=[];started=time.monotonic()
    with connect(autocommit=True) as connection:
        initialize(connection);load_references(connection)
        for row in expected.to_dict('records'):
            source=row['source_file'];url=f'https://d37ci6vzurychx.cloudfront.net/trip-data/{source}'
            raw=work/source
            if not raw.exists():
                temporary=raw.with_suffix('.download')
                with urlopen(url,timeout=120) as response,temporary.open('wb') as target:
                    while chunk:=response.read(1024*1024):target.write(chunk)
                temporary.replace(raw)
            if raw.stat().st_size!=int(row['source_bytes']) or sha256(raw)!=row['source_sha256']:
                raise ValueError(f'{source}: official source differs from the reviewed snapshot; no substitution was made')
            cleaned=work/('trip_time_'+source)
            prefix='tpep' if source.startswith('yellow') else 'lpep'
            first_row=0;writer=None
            try:
                parquet=pq.ParquetFile(raw)
                fields=[prefix+'_pickup_datetime',prefix+'_dropoff_datetime',*CONTEXT]
                fields=[field for field in fields if field in parquet.schema_arrow.names]
                for batch in parquet.iter_batches(batch_size=250000,columns=fields):
                    frame=transform(batch.to_pandas(),row['service_type'],source,row['source_month'],first_row)
                    table=to_arrow(frame)
                    if writer is None:writer=pq.ParquetWriter(cleaned,table.schema,compression='zstd')
                    writer.write_table(table);first_row+=len(frame)
            finally:
                if writer:writer.close()
            quality=work/(source+'.json')
            # The per-source QA is the reviewed record, not a fabricated count derived from this new output.
            quality.write_text(json.dumps(row),encoding='utf-8')
            aggregate,contract=prepare_time_source(cleaned,quality)
            report=store_source_aggregate(connection,aggregate,contract)
            rerun=store_source_aggregate(connection,aggregate,contract)
            if rerun['status']!='unchanged':raise ValueError('Rerun appended data')
            reports.append(report)
            print(json.dumps(report),flush=True)
            # Only files in this isolated verification work directory are removed.
            raw.unlink();cleaned.unlink();quality.unlink()
        refresh_city_summary(connection,replace=True)
        snapshot=ROOT/'data/reference/weather_grid_hours_2025.csv.gz'
        metadata=ROOT/'data/reference/weather_grid_hours_2025.json'
        if snapshot.exists():load_normalized_weather(connection,snapshot,metadata)
        check=warehouse_check(connection)
        if check['sources']['input_rows']!=int(expected.source_rows.sum()):raise ValueError('Full source count mismatch')
        if check['sources']['raw_source_bytes']!=int(expected.source_bytes.sum()):raise ValueError('Raw source bytes mismatch')
        result=zone_summary(connection,start_date='2025-01-01',end_date='2025-01-31',services=['green'],hours=[17,18,19])
        result.to_csv(args.output/'actual_zone_query.csv',index=False)
        profile=city_time_profile(connection,year=2025);profile.to_csv(args.output/'actual_time_profile.csv',index=False)
        statement=connection.execute('''EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON)
            SELECT sum(trip_count) FROM taxi.fact_zone_hour WHERE zone_id=161
            AND hour_start_utc>='2025-01-01 05:00+00' AND hour_start_utc<'2025-02-01 05:00+00' ''').fetchone()
        (args.output/'query_plan.json').write_text(json.dumps(statement,default=str,indent=2))
        report={'status':'PASS','scope':'full-42-sources' if args.full else 'actual-Green-Jan-2025-pilot',
                'postgres_version':connection.execute('SELECT version() version').fetchone()['version'],
                'warehouse':check,'sources_verified':reports,'source_hashes_checked':True,
                'rerun_verified_for_each_source':True,'wall_seconds':round(time.monotonic()-started,2),
                'weather_scope':'Audited 2025 snapshot only; no 2026 weather is claimed',
                'hosting_note':'Isolated verification database; restore the exported dump into the team database for continued use'}
        (args.output/'verification.json').write_text(json.dumps(report,default=str,indent=2),encoding='utf-8')
        print(json.dumps({'status':'PASS','source_files':len(reports),'input_rows':check['sources']['input_rows'],
                          'zone_hour_rows':check['zone_hour']['fact_rows'],'database_bytes':check['database_bytes']},default=str),flush=True)


if __name__=='__main__':main()
