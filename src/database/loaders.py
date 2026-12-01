"""Validated, per-source transactional loads. No full trip files are copied into Git."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd
from psycopg import sql
from psycopg.types.json import Jsonb

ROOT=Path(__file__).resolve().parents[2]
POLICY='pickup-valid; duration-from-time-etl; finite-core-fare-0-to-500-v1'
FACT_COLUMNS=['source_file','zone_id','hour_start_utc','trip_count','duration_trip_count',
              'duration_minutes_sum','fare_trip_count','fare_amount_sum',
              'total_amount_trip_count','total_amount_sum']


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def copy_frame(conn,table,frame):
    if frame.empty:return
    statement=sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')").format(
        sql.Identifier(*table.split('.')),sql.SQL(',').join(map(sql.Identifier,frame.columns)))
    for start in range(0,len(frame),50000):
        csv=frame.iloc[start:start+50000].to_csv(index=False,header=False,na_rep='\\N',float_format='%.17g')
        with conn.cursor().copy(statement) as copier:copier.write(csv)


def audit(conn,operation,name,result):
    conn.execute('INSERT INTO taxi.load_audit(operation,object_name,result) VALUES (%s,%s,%s)',
                 (operation,name,Jsonb(result)))


def initialize(conn):
    with conn.transaction():
        conn.execute((ROOT/'sql/warehouse.sql').read_text(encoding='utf-8'))
        versions=[r['version'] for r in conn.execute('SELECT version FROM taxi.schema_version')]
        if versions!=[1]:raise ValueError('Unexpected warehouse schema version')


def load_references(conn,directory=None,weather_lookup=None):
    directory=Path(directory or ROOT/'data/reference')
    paths={'calendar':directory/'calendar.csv','zones':directory/'zones.csv',
           'weather_map':Path(weather_lookup or directory/'weather_zone_lookup.csv')}
    calendar=pd.read_csv(paths['calendar'],keep_default_na=False)
    if len(calendar)!=730 or not calendar.date_key.is_unique or not calendar.date.is_unique:
        raise ValueError('Expected the unique, reviewed 730-day project calendar')
    for column in calendar:
        if column.startswith('is_'):
            calendar[column]=calendar[column].astype(int).astype(bool)
    zones=pd.read_csv(paths['zones'],keep_default_na=False).rename(columns={
        'LocationID':'zone_id','Borough':'borough','Zone':'zone_name'})
    zones=zones[['zone_id','borough','zone_name','service_zone','location_status','is_nyc','has_geometry']]
    if not zones.zone_id.is_unique:raise ValueError('Duplicate zone reference keys')
    for column in ['is_nyc','has_geometry']:
        if zones[column].dtype!=bool:
            zones[column]=zones[column].astype(str).str.lower().map({'true':True,'false':False})
        if zones[column].isna().any():raise ValueError('Invalid boolean in zone reference')
    missing=pd.DataFrame([[-1,'Unknown','Missing pickup zone','Unknown','missing',False,False]],columns=zones.columns)
    zones=pd.concat([zones,missing],ignore_index=True)
    mapping=pd.read_csv(paths['weather_map'])[['LocationID','weather_grid_id']].rename(columns={'LocationID':'zone_id'})
    if not mapping.zone_id.is_unique or mapping.isna().any().any():raise ValueError('Invalid zone-weather mapping')
    frames={'calendar':('taxi.dim_calendar',calendar),'zones':('taxi.dim_zone',zones),
            'weather_map':('taxi.zone_weather_map',mapping)}
    result={}
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('taxi-reference-load'))")
        for name,(table,frame) in frames.items():
            digest=sha256(paths[name])
            previous=conn.execute('SELECT * FROM taxi.reference_version WHERE name=%s',(name,)).fetchone()
            if previous:
                if previous['sha256']!=digest:
                    raise ValueError(f'{name} reference changed; review and migrate explicitly before loading')
                result[name]={'status':'unchanged','rows':previous['row_count']}
                continue
            copy_frame(conn,table,frame)
            conn.execute('INSERT INTO taxi.reference_version(name,sha256,row_count) VALUES(%s,%s,%s)',
                         (name,digest,len(frame)))
            result[name]={'status':'loaded','rows':len(frame)}
        audit(conn,'references','canonical-project-references',result)
    return result


def _close_enough(left,right):
    return math.isclose(float(left or 0),float(right or 0),rel_tol=1e-12,abs_tol=0.0001)


def prepare_time_source(detail,quality):
    """Validate and aggregate one reviewed monthly time Parquet without requiring PostgreSQL."""
    detail,quality=Path(detail),Path(quality)
    qa=json.loads(quality.read_text(encoding='utf-8'))
    source=qa['source_file']
    match=re.fullmatch(r'(yellow|green)_tripdata_(202[56])-(0[1-9]|1[0-2])\.parquet',source)
    if not match:raise ValueError('Expected a reviewed Yellow/Green monthly source name')
    service,year,month=match.groups();year,month=int(year),int(month)
    digest=sha256(detail)
    first=datetime(year,month,1,tzinfo=ZoneInfo('America/New_York'))
    following=datetime(year+(month==12),month%12+1,1,tzinfo=ZoneInfo('America/New_York'))
    required={'source_file','source_row_number','pickup_date','pickup_hour_start_utc','PULocationID',
              'is_valid_pickup_time','is_valid_duration','trip_duration_minutes','fare_amount','total_amount'}
    with duckdb.connect() as engine:
        engine.execute("SET memory_limit='1GB'");engine.execute('SET threads=2')
        engine.read_parquet(str(detail)).create_view('incoming')
        if not required.issubset(engine.table('incoming').columns):raise ValueError('Input is not the reviewed cleaned time schema')
        stats=engine.execute('''SELECT count(*) n, count(DISTINCT source_file) files, min(source_file) source,
          count(DISTINCT source_row_number) ids,min(source_row_number) first_id,max(source_row_number) last_id,
          count(*) FILTER(WHERE is_valid_pickup_time) valid_pickup,
          count(*) FILTER(WHERE is_valid_duration) valid_duration,
          coalesce(fsum(trip_duration_minutes) FILTER(WHERE is_valid_duration),0) duration_sum,
          count(*) FILTER(WHERE is_valid_duration AND (NOT is_valid_pickup_time OR trip_duration_minutes IS NULL
            OR NOT isfinite(trip_duration_minutes) OR trip_duration_minutes<=0 OR trip_duration_minutes>360)) bad_duration,
          count(*) FILTER(WHERE is_valid_pickup_time AND (pickup_hour_start_utc IS NULL
            OR pickup_date IS NULL OR pickup_date<? OR pickup_date>=?)) bad_pickup
          FROM incoming''',[first.date(),following.date()]).fetchdf().iloc[0]
        if stats.files!=1 or stats.source!=source or stats.ids!=stats.n or stats.first_id!=0 or stats.last_id!=stats.n-1:
            raise ValueError('Source-row identity is missing, duplicated, truncated or inconsistent')
        if stats.bad_duration or stats.bad_pickup:raise ValueError('Accepted time flags contradict timestamps/durations')
        if stats.n!=qa['source_rows'] or stats.n!=qa['output_rows'] or stats.valid_pickup!=qa['is_valid_pickup_time'] or stats.valid_duration!=qa['is_valid_duration']:
            raise ValueError('Parquet rows/validity counts disagree with the supplied source QA')
        frame=engine.execute('''SELECT source_file,coalesce("PULocationID",-1)::INTEGER zone_id,
          pickup_hour_start_utc hour_start_utc,count(*)::BIGINT trip_count,
          count(trip_duration_minutes) FILTER(WHERE is_valid_duration)::BIGINT duration_trip_count,
          coalesce(fsum(trip_duration_minutes) FILTER(WHERE is_valid_duration),0) duration_minutes_sum,
          count(*) FILTER(WHERE isfinite(fare_amount) AND fare_amount>0 AND fare_amount<=500)::BIGINT fare_trip_count,
          coalesce(fsum(fare_amount) FILTER(WHERE isfinite(fare_amount) AND fare_amount>0 AND fare_amount<=500),0) fare_amount_sum,
          count(*) FILTER(WHERE isfinite(total_amount) AND total_amount>0 AND total_amount<=500)::BIGINT total_amount_trip_count,
          coalesce(fsum(total_amount) FILTER(WHERE isfinite(total_amount) AND total_amount>0 AND total_amount<=500),0) total_amount_sum
          FROM incoming WHERE is_valid_pickup_time GROUP BY ALL''').fetchdf()
    if int(frame.trip_count.sum())!=int(stats.valid_pickup) or int(frame.duration_trip_count.sum())!=int(stats.valid_duration):
        raise ValueError('Aggregated counts do not reconcile with the cleaned source')
    if not _close_enough(math.fsum(frame.duration_minutes_sum),stats.duration_sum):
        raise ValueError('Aggregated duration does not reconcile')
    record={'source_file':source,'status':'loaded','input_rows':int(stats.n),'fact_rows':len(frame),
            'valid_pickup_rows':int(stats.valid_pickup),'valid_duration_rows':int(stats.valid_duration)}
    quality_counts={key:int(value) for key,value in qa.items() if isinstance(value,int)}
    amounts=[math.fsum(frame[name]) for name in ['duration_minutes_sum','fare_amount_sum','total_amount_sum']]
    prepared={'qa':qa,'input_sha256':digest,'policy':POLICY,'record':record,
              'period_start_utc':first.isoformat(),'period_end_utc':following.isoformat(),
              'stats':{'n':int(stats.n),'valid_pickup':int(stats.valid_pickup),
                       'valid_duration':int(stats.valid_duration),'duration_sum':float(stats.duration_sum)}}
    return frame,prepared


def store_source_aggregate(conn,frame,prepared,*,replace=False):
    """Accept the same validated source contract from raw-time preparation or a saved bundle."""
    from types import SimpleNamespace
    qa=prepared['qa'];source=qa['source_file'];digest=prepared['input_sha256']
    if prepared['policy']!=POLICY:raise ValueError('Prepared aggregate uses an unknown metric policy')
    stats=SimpleNamespace(**prepared['stats'])
    if stats.n!=qa['source_rows'] or stats.n!=qa['output_rows'] or stats.valid_pickup!=qa['is_valid_pickup_time'] or stats.valid_duration!=qa['is_valid_duration']:
        raise ValueError('Prepared metadata disagrees with source QA')
    match=re.fullmatch(r'(yellow|green)_tripdata_(202[56])-(0[1-9]|1[0-2])\.parquet',source)
    if not match:raise ValueError('Invalid source identity')
    service=match[1]
    first=datetime.fromisoformat(prepared['period_start_utc'])
    following=datetime.fromisoformat(prepared['period_end_utc'])
    if first.tzinfo is None or following.tzinfo is None:raise ValueError('Coverage timestamps need timezone offsets')
    if set(frame.columns)!=set(FACT_COLUMNS) or frame.isna().any().any():raise ValueError('Invalid aggregate fields')
    if frame.source_file.nunique()!=1 or not frame.source_file.eq(source).all() or frame.duplicated(['source_file','zone_id','hour_start_utc']).any():
        raise ValueError('Invalid or duplicate aggregate keys')
    frame=frame[FACT_COLUMNS].copy()
    frame['hour_start_utc']=pd.to_datetime(frame.hour_start_utc,utc=True)
    if not frame.hour_start_utc.eq(frame.hour_start_utc.dt.floor('h')).all() or not frame.hour_start_utc.between(first,following,inclusive='left').all():
        raise ValueError('Aggregate hour is outside its source coverage')
    if int(frame.trip_count.sum())!=stats.valid_pickup or int(frame.duration_trip_count.sum())!=stats.valid_duration:
        raise ValueError('Prepared aggregate counts do not reconcile')
    amounts=[math.fsum(frame[name]) for name in ['duration_minutes_sum','fare_amount_sum','total_amount_sum']]
    if not _close_enough(amounts[0],stats.duration_sum):raise ValueError('Prepared duration totals do not reconcile')
    record={'source_file':source,'status':'loaded','input_rows':stats.n,'fact_rows':len(frame),
            'valid_pickup_rows':stats.valid_pickup,'valid_duration_rows':stats.valid_duration}
    quality_counts={key:int(value) for key,value in qa.items() if isinstance(value,int)}
    old=conn.execute('SELECT * FROM taxi.source_batch WHERE source_file=%s',(source,)).fetchone()
    if old and old['input_sha256']==digest:
        if old['metric_policy']!=POLICY:raise ValueError('Stored source uses a different metric policy')
        check=conn.execute('SELECT coalesce(sum(trip_count),0) n FROM taxi.fact_zone_hour WHERE source_file=%s',(source,)).fetchone()
        if int(check['n'])!=old['valid_pickup_rows']:raise ValueError('Stored fact rows no longer reconcile')
        return {'source_file':source,'status':'unchanged','input_rows':old['input_rows']}
    if old and not replace:raise ValueError('Source content changed; review it and use --replace-source explicitly')
    with conn.transaction():
        conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(source,))
        latest=conn.execute('SELECT input_sha256 FROM taxi.source_batch WHERE source_file=%s FOR UPDATE',(source,)).fetchone()
        if latest and (not old or latest['input_sha256']!=old['input_sha256']):
            raise ValueError('Source changed during load; retry after inspecting the latest version')
        conn.execute('CREATE TEMP TABLE incoming_zone_hour (LIKE taxi.fact_zone_hour INCLUDING CONSTRAINTS) ON COMMIT DROP')
        copy_frame(conn,'incoming_zone_hour',frame[FACT_COLUMNS])
        # Validation and staging happen before any existing source is replaced.
        if latest:conn.execute('DELETE FROM taxi.source_batch WHERE source_file=%s',(source,))
        conn.execute('''INSERT INTO taxi.source_batch(
          source_file,service_type,source_month,input_sha256,raw_source_sha256,raw_source_bytes,input_rows,
          valid_pickup_rows,valid_duration_rows,duration_minutes_sum,fare_trip_count,fare_amount_sum,
          total_amount_trip_count,total_amount_sum,period_start_utc,period_end_utc,quality_counts,metric_policy)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
          (source,service,first.date(),digest,qa['source_sha256'],qa['source_bytes'],int(stats.n),
           int(stats.valid_pickup),int(stats.valid_duration),amounts[0],int(frame.fare_trip_count.sum()),amounts[1],
           int(frame.total_amount_trip_count.sum()),amounts[2],first,following,Jsonb(quality_counts),POLICY))
        conn.execute('INSERT INTO taxi.fact_zone_hour SELECT * FROM incoming_zone_hour')
        check=conn.execute('''SELECT sum(trip_count) n,sum(duration_trip_count) d,
          sum(duration_minutes_sum) minutes FROM taxi.fact_zone_hour WHERE source_file=%s''',(source,)).fetchone()
        if int(check['n'])!=stats.valid_pickup or int(check['d'])!=stats.valid_duration or not _close_enough(check['minutes'],amounts[0]):
            raise ValueError('PostgreSQL facts do not reconcile; transaction rolled back')
        audit(conn,'source',source,record)
    return record


def load_time_source(conn,detail,quality,*,replace=False):
    frame,prepared=prepare_time_source(detail,quality)
    return store_source_aggregate(conn,frame,prepared,replace=replace)


def save_prepared_source(detail,quality,directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    frame,prepared=prepare_time_source(detail,quality)
    target=directory/(prepared['qa']['source_file'].replace('.parquet','_zone_hour.parquet'))
    frame.to_parquet(target,index=False,compression='zstd')
    prepared['aggregate_file']=target.name;prepared['aggregate_sha256']=sha256(target)
    target.with_suffix('.json').write_text(json.dumps(prepared,indent=2),encoding='utf-8')
    return prepared['record']


def load_prepared_source(conn,metadata,*,replace=False):
    metadata=Path(metadata)
    prepared=json.loads(metadata.read_text(encoding='utf-8'))
    path=(metadata.parent/prepared['aggregate_file']).resolve()
    if path.parent!=metadata.parent.resolve():raise ValueError('Prepared path must stay inside its source directory')
    if sha256(path)!=prepared['aggregate_sha256']:raise ValueError('Prepared aggregate checksum changed')
    return store_source_aggregate(conn,pd.read_parquet(path),prepared,replace=replace)


def load_city_summary(conn,path,quality,*,replace=False):
    path=Path(path);digest=sha256(path)
    qa=json.loads(Path(quality).read_text(encoding='utf-8'))
    current=conn.execute('SELECT * FROM taxi.city_summary_batch').fetchone()
    if current and current['sha256']==digest:return {'status':'unchanged','rows':current['summary_rows']}
    if current and not replace:raise ValueError('City snapshot changed; review and use --replace explicitly')
    columns=['service_type','hour_start_utc','date_key','pickup_hour','eligible_for_hourly_analysis',
             'trip_count','duration_trip_count','duration_minutes_sum']
    frame=pd.read_csv(path,encoding='utf-8-sig')[columns]
    frame['hour_start_utc']=pd.to_datetime(frame.hour_start_utc,utc=True)
    for key in ['trip_count','duration_trip_count']:frame[key]=frame[key].astype('Int64')
    if frame.duplicated(['service_type','hour_start_utc']).any():raise ValueError('Duplicate city summary hours')
    if int(frame.trip_count.sum())!=qa['is_valid_pickup_time'] or int(frame.duration_trip_count.sum())!=qa['is_valid_duration'] or len(frame)!=qa['hourly_rows']:
        raise ValueError('City summary does not match the supplied quality report')
    if frame.loc[~frame.eligible_for_hourly_analysis,['trip_count','duration_trip_count']].notna().any().any():
        raise ValueError('Excluded DST hours must remain NULL, not zero')
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('taxi-city-summary'))")
        conn.execute('DELETE FROM taxi.city_time_hour');conn.execute('DELETE FROM taxi.city_summary_batch')
        copy_frame(conn,'taxi.city_time_hour',frame)
        conn.execute('''INSERT INTO taxi.city_summary_batch(singleton,sha256,source_rows,raw_source_bytes,
          source_files,valid_pickup_rows,valid_duration_rows,summary_rows) VALUES(true,%s,%s,%s,%s,%s,%s,%s)''',
          (digest,qa['source_rows'],qa['source_bytes'],qa['files'],qa['is_valid_pickup_time'],qa['is_valid_duration'],len(frame)))
        result={'status':'loaded','rows':len(frame),'valid_pickup_rows':qa['is_valid_pickup_time']}
        audit(conn,'city-summary',path.name,result)
    return result


def load_weather(conn,path,*,replace=False):
    path=Path(path);digest=sha256(path);name=path.name
    old=conn.execute('SELECT * FROM taxi.weather_batch WHERE dataset_name=%s',(name,)).fetchone()
    if old and old['sha256']==digest:return {'status':'unchanged','grid_hours':old['grid_hour_rows']}
    if old and not replace:raise ValueError('Weather source changed; review and use --replace explicitly')
    measures=['temperature_2m','precipitation','rain','snowfall','wind_speed_10m','is_rainy','is_dry','weather_class']
    with duckdb.connect() as engine:
        engine.execute("SET memory_limit='1GB'");engine.execute('SET threads=2')
        engine.read_parquet(str(path)).create_view('weather_in')
        required={'zone_id','weather_grid_id','time_utc',*measures}
        if not required.issubset(engine.table('weather_in').columns):raise ValueError('Expected C-reviewed zone-hour weather schema')
        duplicates=engine.execute('SELECT count(*)-count(DISTINCT (zone_id,time_utc)) FROM weather_in').fetchone()[0]
        if duplicates:raise ValueError('Duplicate zone-hour weather keys')
        conflicts=engine.execute('''SELECT count(*) FROM (
          SELECT weather_grid_id,time_utc FROM weather_in GROUP BY ALL
          HAVING count(DISTINCT (temperature_2m,precipitation,rain,snowfall,wind_speed_10m,is_rainy,is_dry,weather_class))<>1)''').fetchone()[0]
        if conflicts:raise ValueError('Zones sharing a weather grid have conflicting measurements')
        mapping=engine.execute('SELECT DISTINCT zone_id,weather_grid_id FROM weather_in').fetchdf()
        reference=pd.DataFrame(conn.execute('SELECT * FROM taxi.zone_weather_map').fetchall())
        joined=mapping.merge(reference,on='zone_id',how='left',suffixes=('_input','_ref'),validate='many_to_one')
        if joined.weather_grid_id_ref.isna().any() or not joined.weather_grid_id_input.eq(joined.weather_grid_id_ref).all():
            raise ValueError('Weather grids disagree with the reviewed zone mapping')
        frame=engine.execute('''SELECT DISTINCT weather_grid_id,CAST(time_utc AS TIMESTAMPTZ) hour_start_utc,
          temperature_2m,precipitation,rain,snowfall,wind_speed_10m,is_rainy,is_dry,weather_class FROM weather_in''').fetchdf()
        source_rows=engine.execute('SELECT count(*) FROM weather_in').fetchone()[0]
    if frame.empty or frame.isna().any().any():raise ValueError('Missing weather keys or values')
    if not frame.hour_start_utc.eq(frame.hour_start_utc.dt.floor('h')).all():raise ValueError('Weather times must be whole UTC hours')
    for key in measures[:5]:
        if not frame[key].map(math.isfinite).all():raise ValueError('Nonfinite weather measurement')
    return _store_weather_frame(conn,frame,name=name,digest=digest,source_rows=source_rows,zones_count=len(mapping),replace=replace)

def _store_weather_frame(conn,frame,*,name,digest,source_rows,zones_count,replace=False):
    old=conn.execute('SELECT * FROM taxi.weather_batch WHERE dataset_name=%s',(name,)).fetchone()
    if old and old['sha256']==digest:return {'status':'unchanged','grid_hours':old['grid_hour_rows']}
    if old and not replace:raise ValueError('Weather source changed; review and use --replace explicitly')
    frame=frame.copy()
    frame.insert(2,'dataset_name',name)
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('taxi-weather-load'))")
        conn.execute('CREATE TEMP TABLE incoming_weather (LIKE taxi.weather_hour INCLUDING CONSTRAINTS) ON COMMIT DROP')
        copy_frame(conn,'incoming_weather',frame)
        overlap=conn.execute('''SELECT count(*) n FROM incoming_weather i JOIN taxi.weather_hour w
          USING(weather_grid_id,hour_start_utc) WHERE w.dataset_name<>%s''',(name,)).fetchone()['n']
        if overlap:raise ValueError('Weather overlaps another loaded dataset; review before replacing')
        if old:conn.execute('DELETE FROM taxi.weather_batch WHERE dataset_name=%s',(name,))
        conn.execute('''INSERT INTO taxi.weather_batch(dataset_name,sha256,source_rows,grid_hour_rows,min_hour_utc,max_hour_utc)
          VALUES(%s,%s,%s,%s,%s,%s)''',(name,digest,source_rows,len(frame),frame.hour_start_utc.min(),frame.hour_start_utc.max()))
        conn.execute('INSERT INTO taxi.weather_hour SELECT * FROM incoming_weather')
        result={'status':'loaded','source_zone_hours':source_rows,'grid_hours':len(frame),'zones':zones_count}
        audit(conn,'weather',name,result)
    return result


def load_normalized_weather(conn,path,metadata,*,replace=False):
    """Load the attributed, losslessly normalized weather snapshot used by CI and handoff bundles."""
    path=Path(path);meta=json.loads(Path(metadata).read_text(encoding='utf-8'))
    if sha256(path)!=meta['normalized_sha256']:raise ValueError('Normalized weather checksum changed')
    frame=pd.read_csv(path,parse_dates=['hour_start_utc'])
    frame['hour_start_utc']=pd.to_datetime(frame.hour_start_utc,utc=True)
    expected=['weather_grid_id','hour_start_utc','temperature_2m','precipitation','rain','snowfall',
              'wind_speed_10m','is_rainy','is_dry','weather_class']
    if list(frame.columns)!=expected or frame.isna().any().any() or len(frame)!=meta['grid_hour_rows']:
        raise ValueError('Normalized weather schema or row count changed')
    if frame.duplicated(['weather_grid_id','hour_start_utc']).any():raise ValueError('Duplicate grid-hour keys')
    if not frame.hour_start_utc.eq(frame.hour_start_utc.dt.floor('h')).all():raise ValueError('Not a whole UTC hour')
    for key in expected[2:7]:
        if not frame[key].map(math.isfinite).all():raise ValueError('Nonfinite weather value')
    for key in ['is_rainy','is_dry']:
        if frame[key].dtype!=bool:raise ValueError('Invalid weather boolean')
    grids={row['weather_grid_id'] for row in conn.execute('SELECT DISTINCT weather_grid_id FROM taxi.zone_weather_map')}
    if not set(frame.weather_grid_id).issubset(grids):raise ValueError('Weather grids not mapped to project zones')
    return _store_weather_frame(conn,frame,name=meta['dataset_name'],digest=meta['source_sha256'],
          source_rows=meta['source_zone_hour_rows'],zones_count=meta['zones'],replace=replace)


def refresh_city_summary(conn,*,replace=False):
    """Derive the full city-hour grid from loaded zone sources, with zero/DST exposure rules."""
    sources=conn.execute('SELECT source_file,input_sha256 FROM taxi.source_batch ORDER BY source_file').fetchall()
    if not sources:raise ValueError('No zone sources loaded')
    digest=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest()
    old=conn.execute('SELECT * FROM taxi.city_summary_batch').fetchone()
    if old and old['sha256']==digest:return {'status':'unchanged','rows':old['summary_rows']}
    if old and not replace:raise ValueError('City snapshot changed; use --replace explicitly')
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('taxi-city-summary'))")
        conn.execute('DELETE FROM taxi.city_time_hour');conn.execute('DELETE FROM taxi.city_summary_batch')
        conn.execute("""INSERT INTO taxi.city_time_hour
          WITH coverage AS (
            SELECT s.source_file,s.service_type,g.hour_start_utc,
              g.hour_start_utc AT TIME ZONE 'America/New_York' local_hour,
              count(*) OVER(PARTITION BY s.source_file,g.hour_start_utc AT TIME ZONE 'America/New_York') occurrences
            FROM taxi.source_batch s CROSS JOIN LATERAL generate_series(
              s.period_start_utc,s.period_end_utc-interval '1 hour',interval '1 hour')g(hour_start_utc)
          ), totals AS (
            SELECT source_file,hour_start_utc,sum(trip_count)::bigint n,
              sum(duration_trip_count)::bigint d,sum(duration_minutes_sum) minutes
            FROM taxi.fact_zone_hour GROUP BY source_file,hour_start_utc
          ) SELECT h.service_type,h.hour_start_utc,c.date_key,extract(hour FROM h.local_hour)::integer,
            h.occurrences=1,
            CASE WHEN h.occurrences=1 THEN coalesce(t.n,0) END,
            CASE WHEN h.occurrences=1 THEN coalesce(t.d,0) END,
            CASE WHEN h.occurrences=1 THEN coalesce(t.minutes,0) END
          FROM coverage h JOIN taxi.dim_calendar c ON c.date=h.local_hour::date
          LEFT JOIN totals t USING(source_file,hour_start_utc)""")
        counts=conn.execute("""SELECT sum(input_rows) n,sum(raw_source_bytes) bytes,count(*) files,
            sum(valid_pickup_rows) pickups,sum(valid_duration_rows) durations FROM taxi.source_batch""").fetchone()
        actual=conn.execute('SELECT count(*) rows,sum(trip_count) n,sum(duration_trip_count) d FROM taxi.city_time_hour').fetchone()
        if actual['n']!=counts['pickups'] or actual['d']!=counts['durations']:raise ValueError('City totals do not reconcile')
        conn.execute('INSERT INTO taxi.city_summary_batch VALUES(true,%s,%s,%s,%s,%s,%s,%s,now())',
            (digest,counts['n'],counts['bytes'],counts['files'],counts['pickups'],counts['durations'],actual['rows']))
        result={'status':'loaded','rows':actual['rows'],'valid_pickup_rows':int(actual['n'])}
        audit(conn,'refresh-city','loaded-zone-sources',result)
    return result
