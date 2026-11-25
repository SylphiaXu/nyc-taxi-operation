"""Reproducible batch time ETL for the team's verified Yellow/Green Parquet sources.
Usage: python process_trip_times.py --raw-dir ../tlc_2025_2026 --calendar ../nyc_calendar/calendar.csv
Dependencies: pandas, numpy, pyarrow, duckdb, tzdata.
"""
from pathlib import Path
import sys
import argparse, hashlib, json, time, shutil
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import duckdb

REPO_ROOT=Path(__file__).resolve().parents[2]
VERSION='time-etl-1.1-repository'
FLAGS=['pickup_missing','dropoff_missing','pickup_outside_project_range','dropoff_outside_plausible_range',
 'pickup_outside_source_month','pickup_dst_ambiguous','dropoff_dst_ambiguous',
 'pickup_dst_nonexistent','dropoff_dst_nonexistent','duration_nonpositive','duration_over_360min',
 'calendar_matched','is_valid_pickup_time','is_valid_duration']
CONTEXT=['PULocationID','DOLocationID','trip_distance','fare_amount','total_amount']

def localize(s, low, high):
    """Never infer which fold an offset-free fall-back timestamp belongs to."""
    missing=s.isna()
    outside=s.notna() & ~s.between(pd.Timestamp(low),pd.Timestamp(high),inclusive='left')
    safe=s.mask(outside)
    utc=safe.dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
    dst_bad=safe.notna() & utc.isna()
    return utc,missing,outside,dst_bad & safe.dt.month.eq(11),dst_bad & safe.dt.month.eq(3)

def transform(df, service, source_file, source_month, first_row):
    prefix='tpep' if service=='yellow' else 'lpep'
    p=pd.to_datetime(df[prefix+'_pickup_datetime'],errors='coerce')
    d=pd.to_datetime(df[prefix+'_dropoff_datetime'],errors='coerce')
    pu,pm,po,pa_,pn=localize(p,'2025-01-01','2027-01-01')
    # A drop-off may legitimately be in the following calendar year.
    du,dm,do,da,dn=localize(d,'2024-01-01','2028-01-01')
    m=pd.Timestamp(source_month+'-01'); mend=m+pd.offsets.MonthBegin(1)
    outside_month=p.notna() & ~p.between(m,mend,inclusive='left')
    elapsed=(du-pu).dt.total_seconds()/60.0
    nonpositive=elapsed.notna() & elapsed.le(0)
    too_long=elapsed.notna() & elapsed.gt(360)
    valid_pickup=~(pm|po|pa_|pn|outside_month)
    valid_duration=valid_pickup & ~(dm|do|da|dn) & elapsed.gt(0) & elapsed.le(360)
    out=pd.DataFrame(index=df.index)
    out['source_file']=source_file
    out['source_row_number']=np.arange(first_row,first_row+len(df),dtype=np.uint32)
    out['service_type']=service
    out['source_month']=source_month
    out['pickup_datetime']=p
    out['dropoff_datetime']=d
    out['pickup_datetime_utc']=pu
    out['dropoff_datetime_utc']=du
    out['pickup_date']=p.dt.normalize()
    out['dropoff_date']=d.dt.normalize()
    out['pickup_date_key']=(p.dt.year*10000+p.dt.month*100+p.dt.day).astype('Int32')
    out['pickup_hour']=p.dt.hour.astype('Int8')
    out['dropoff_hour']=d.dt.hour.astype('Int8')
    out['pickup_hour_start_utc']=pu.dt.floor('h')
    out['duration_minutes_elapsed']=elapsed
    out['trip_duration_minutes']=elapsed.where(valid_duration)
    flag_values=[pm,dm,po,do,outside_month,pa_,da,pn,dn,nonpositive,too_long,
                 ~pm & ~po,valid_pickup,valid_duration]
    for name,value in zip(FLAGS,flag_values): out[name]=value.fillna(False).astype(bool)
    for c in CONTEXT:
        if c in df:
            out[c]=pd.to_numeric(df[c],errors='coerce')
        else: out[c]=np.nan
    for c in ['PULocationID','DOLocationID']: out[c]=out[c].astype('Int32')
    return out

def to_arrow(frame):
    t=pa.Table.from_pandas(frame,preserve_index=False)
    for name in ['pickup_date','dropoff_date']:
        i=t.schema.get_field_index(name);t=t.set_column(i,name,t[name].cast(pa.date32()))
    for name in ['pickup_datetime','dropoff_datetime']:
        i=t.schema.get_field_index(name);t=t.set_column(i,name,t[name].cast(pa.timestamp('us')))
    for name in ['pickup_datetime_utc','dropoff_datetime_utc','pickup_hour_start_utc']:
        i=t.schema.get_field_index(name);t=t.set_column(i,name,t[name].cast(pa.timestamp('us',tz='UTC')))
    for name in ['trip_distance','fare_amount','total_amount','duration_minutes_elapsed','trip_duration_minutes']:
        i=t.schema.get_field_index(name);t=t.set_column(i,name,t[name].cast(pa.float64()))
    return t

def check_edge_cases():
    # Independent expected elapsed minutes across midnight and both DST transitions.
    pickups=['2025-01-01 23:50:00','2025-03-09 01:50:00','2025-11-02 00:50:00',
      '2025-11-02 01:10:00','2025-03-09 02:10:00','2025-01-01 10:00:00',
      '2025-01-01 10:00:00','2025-01-01 00:00:00']
    drops=['2025-01-02 00:10:00','2025-03-09 03:10:00','2025-11-02 02:10:00',
      '2025-11-02 02:10:00','2025-03-09 03:10:00','2025-01-01 09:59:00',
      '2025-01-01 10:00:00','2025-01-01 07:00:00']
    expected=[20,20,140,None,None,None,None,None]
    for i,(p,d,want) in enumerate(zip(pickups,drops,expected)):
        frame=pd.DataFrame({'tpep_pickup_datetime':pd.to_datetime([p]),'tpep_dropoff_datetime':pd.to_datetime([d])})
        row=transform(frame,'yellow','test',p[:7],0).iloc[0]
        got=row.trip_duration_minutes
        assert pd.isna(got) if want is None else got==want,(i,got,want)
    # Valid pickup / invalid drop-off still belongs in pickup counts.
    frame=pd.DataFrame({'tpep_pickup_datetime':pd.to_datetime(['2025-01-01 10:00:00']),
                        'tpep_dropoff_datetime':pd.to_datetime([None])})
    row=transform(frame,'yellow','test','2025-01',0).iloc[0]
    assert row.is_valid_pickup_time and not row.is_valid_duration

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--raw-dir',type=Path,default=REPO_ROOT/'data/raw/tlc')
    ap.add_argument('--calendar',type=Path,default=REPO_ROOT/'data/reference/calendar.csv')
    ap.add_argument('--out-dir',type=Path,default=REPO_ROOT/'data/processed/time')
    ap.add_argument('--manifest',type=Path,default=REPO_ROOT/'data/manifests/tlc_sources.csv')
    ap.add_argument('--limit',type=int,default=0)
    ap.add_argument('--resume',action='store_true')
    ap.add_argument('--worker',action='store_true',help='Only process selected files; coordinator verifies all outputs later')
    ap.add_argument('--service',choices=['yellow','green'])
    ap.add_argument('--month-start')
    ap.add_argument('--month-end')
    args=ap.parse_args();start=time.monotonic()
    check_edge_cases()
    out=args.out_dir;data=out/'data';exc=out/'exceptions'
    data.mkdir(parents=True,exist_ok=True);exc.mkdir(exist_ok=True)
    manifest=pd.read_csv(args.manifest)
    manifest=manifest[manifest.filename.str.match(r'^(yellow|green)_tripdata_202[56]-\d\d\.parquet$')].sort_values('filename')
    if args.service: manifest=manifest[manifest.filename.str.startswith(args.service+'_')]
    month_labels=manifest.filename.str.extract(r'(\d{4}-\d{2})')[0]
    keep=pd.Series(True,index=manifest.index)
    if args.month_start: keep &= month_labels>=args.month_start
    if args.month_end: keep &= month_labels<=args.month_end
    manifest=manifest[keep]
    if args.limit: manifest=manifest.head(args.limit)
    cal=pd.read_csv(args.calendar,keep_default_na=False)
    assert len(cal)==730 and cal.date_key.is_unique
    calhash=hashlib.sha256(args.calendar.read_bytes()).hexdigest()
    reports=[]
    for no,rec in enumerate(manifest.to_dict('records'),1):
        src=args.raw_dir/rec['filename']
        if not src.exists():
            candidates=list(args.raw_dir.rglob(rec['filename']))
            if len(candidates)!=1:
                raise ValueError(f"Expected exactly one source file named {rec['filename']}; found {len(candidates)} under {args.raw_dir}")
            src=candidates[0]
        assert src.stat().st_size==rec['bytes'],src
        filename=src.name;service=filename.split('_')[0];month=filename[-15:-8]
        destination=data/('trip_time_'+filename)
        exceptions=exc/('exceptions_'+filename)
        reportpath=out/('qa_'+filename.replace('.parquet','.json'))
        if args.resume and destination.exists() and exceptions.exists() and reportpath.exists():
            report=json.loads(reportpath.read_text())
            if report.get('etl_version')==VERSION and report.get('source_bytes')==src.stat().st_size and report.get('calendar_sha256')==calhash:
                reports.append(report);print(f'REUSE {no}/{len(manifest)} {filename}',flush=True);continue
        tick=time.monotonic();pf=pq.ParquetFile(src)
        prefix='tpep' if service=='yellow' else 'lpep'
        columns=[prefix+'_pickup_datetime',prefix+'_dropoff_datetime']+CONTEXT
        columns=[c for c in columns if c in pf.schema_arrow.names]
        counts={c:0 for c in FLAGS};rownum=0;flagged=0
        writer=ewriter=None
        for batch in pf.iter_batches(batch_size=250000,columns=columns,use_threads=True):
            frame=batch.to_pandas(); frame=transform(frame,service,filename,month,rownum)
            table=to_arrow(frame)
            if writer is None:
                writer=pq.ParquetWriter(destination,table.schema,compression='zstd',compression_level=3,
                    use_dictionary=True,write_statistics=True)
                ewriter=pq.ParquetWriter(exceptions,table.schema,compression='zstd',compression_level=3,
                    use_dictionary=True,write_statistics=True)
            writer.write_table(table,row_group_size=250000)
            bad=~frame.is_valid_pickup_time | ~frame.is_valid_duration
            if bad.any(): ewriter.write_table(table.filter(pa.array(bad)),row_group_size=250000)
            flagged+=int(bad.sum())
            for c in FLAGS: counts[c]+=int(frame[c].sum())
            rownum+=len(frame)
        writer.close();ewriter.close()
        assert rownum==pf.metadata.num_rows
        assert pq.ParquetFile(destination).metadata.num_rows==rownum
        assert pq.ParquetFile(exceptions).metadata.num_rows==flagged
        report=dict(etl_version=VERSION,source_file=filename,service_type=service,source_month=month,
            source_bytes=src.stat().st_size,source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
            source_url=rec['source_url'],drive_source_file_id=rec['drive_file_id'],
            calendar_sha256=calhash,source_rows=rownum,output_rows=rownum,exception_rows=flagged,
            output_bytes=destination.stat().st_size,runtime_seconds=round(time.monotonic()-tick,2),**counts)
        reportpath.write_text(json.dumps(report,indent=2),encoding='utf-8')
        reports.append(report)
        print(f'DONE {no}/{len(manifest)} {filename}: {rownum:,} rows; valid pickup {counts["is_valid_pickup_time"]:,}; valid duration {counts["is_valid_duration"]:,}; {destination.stat().st_size/1024**2:.1f} MiB; {report["runtime_seconds"]}s',flush=True)
    if args.worker:
        print('Worker completed its disjoint file range.',flush=True);return
    reportdf=pd.DataFrame(reports)
    reportdf.to_csv(out/'time_quality_by_file.csv',index=False,encoding='utf-8-sig')
    if args.limit:
        print('Pilot complete; full-run summary not generated.',flush=True);return
    assert len(reports)==len(manifest) and len(reports)>0
    shutil.copyfile(args.calendar,out/'calendar.csv')
    con=duckdb.connect()
    con.execute("SET memory_limit='1GB'");con.execute('SET threads=2')
    glob=str(data/'*.parquet').replace('\\','/')
    # Check each source independently so DISTINCT state stays bounded on small machines.
    stat_parts=[]
    for detail in sorted(data.glob('*.parquet')):
        stat_parts.append(con.execute('''SELECT source_file, count(*) AS n, count(DISTINCT source_row_number) AS ids,
           min(source_row_number) AS first_row, max(source_row_number) AS last_row,
           count(*) FILTER (WHERE is_valid_duration AND (trip_duration_minutes<=0 OR trip_duration_minutes>360 OR trip_duration_minutes IS NULL)) AS invalid_accepted
           FROM read_parquet(?) GROUP BY source_file''',[str(detail)]).df())
    stats=pd.concat(stat_parts,ignore_index=True)
    assert (stats.n==stats.ids).all() and stats.first_row.eq(0).all() and (stats.last_row==stats.n-1).all()
    assert stats.invalid_accepted.sum()==0
    # Exact within-hour medians are bounded by one source month, not held for 83M rows at once.
    actual_parts=[]
    for detail in sorted(data.glob('*.parquet')):
        actual_parts.append(con.execute('''SELECT service_type,pickup_date AS date,pickup_hour,pickup_hour_start_utc AS hour_start_utc,
           count(*) AS trip_count,
           count(trip_duration_minutes) AS duration_trip_count,
           sum(trip_duration_minutes) AS duration_minutes_sum,
           avg(trip_duration_minutes) AS avg_trip_duration_minutes,
           median(trip_duration_minutes) AS median_trip_duration_minutes
           FROM read_parquet(?) WHERE is_valid_pickup_time GROUP BY ALL''',[str(detail)]).df())
    actual=pd.concat(actual_parts,ignore_index=True)
    # Real-hour grid: no invented 02:00 on spring transition; both fall 01:00 hours excluded.
    hrs=pd.read_csv(args.calendar.parent/'NYC_Calendar_2025_2026/calendar_hourly_2025_2026.csv') if (args.calendar.parent/'NYC_Calendar_2025_2026/calendar_hourly_2025_2026.csv').exists() else None
    if hrs is None:
        utc=pd.date_range('2025-01-01 00:00','2027-01-01 00:00',freq='h',tz='America/New_York',inclusive='left').tz_convert('UTC')
        local=utc.tz_convert('America/New_York')
        hrs=pd.DataFrame({'hour_start_utc':utc,'date':local.strftime('%Y-%m-%d'),'pickup_hour':local.hour,
                          'local_hour_label':local.strftime('%Y-%m-%d %H:00:00')})
        hrs['is_ambiguous_local_hour']=hrs.local_hour_label.duplicated(keep=False)
    hrs['hour_start_utc']=pd.to_datetime(hrs.hour_start_utc,utc=True)
    grids=[]
    for service in ['yellow','green']:
        months=set(reportdf.loc[reportdf.service_type.eq(service),'source_month'])
        grid=hrs[hrs.date.str[:7].isin(months)][['date','pickup_hour','hour_start_utc','is_ambiguous_local_hour']].copy()
        grid['service_type']=service;grid['eligible_for_hourly_analysis']=~grid.is_ambiguous_local_hour.astype(bool)
        grids.append(grid)
    grid=pd.concat(grids,ignore_index=True)
    actual['date']=pd.to_datetime(actual.date).dt.strftime('%Y-%m-%d')
    actual['hour_start_utc']=pd.to_datetime(actual.hour_start_utc,utc=True)
    summary=grid.merge(actual,on=['service_type','date','pickup_hour','hour_start_utc'],how='left',validate='one_to_one')
    for c in ['trip_count','duration_trip_count','duration_minutes_sum']:
        summary.loc[summary.eligible_for_hourly_analysis,c]=summary.loc[summary.eligible_for_hourly_analysis,c].fillna(0)
    summary=summary.merge(cal,on='date',how='left',validate='many_to_one')
    summary['has_source_file']=True
    summary=summary.sort_values(['service_type','hour_start_utc']).reset_index(drop=True)
    assert summary[['service_type','hour_start_utc']].duplicated().sum()==0
    assert int(summary.trip_count.sum())==int(reportdf.is_valid_pickup_time.sum())
    assert int(summary.duration_trip_count.sum())==int(reportdf.is_valid_duration.sum())
    assert summary.loc[~summary.eligible_for_hourly_analysis,'trip_count'].isna().all()
    summary.to_csv(out/'time_hourly_summary.csv',index=False,encoding='utf-8-sig')
    summary.to_parquet(out/'time_hourly_summary.parquet',index=False,compression='zstd')
    excglob=str(exc/'*.parquet').replace('\\','/')
    con.execute("COPY (SELECT * FROM read_parquet(?)) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",[excglob,str(out/'time_exceptions.parquet')])
    totals={c:int(reportdf[c].sum()) for c in ['source_rows','output_rows','exception_rows']+FLAGS}
    qa=dict(status='PASS',etl_version=VERSION,files=len(reports),source_bytes=int(reportdf.source_bytes.sum()),
       source_month_min=reportdf.source_month.min(),source_month_max=reportdf.source_month.max(),
       all_rows_retained=True,unique_key=['source_file','source_row_number'],
       duration_rule='UTC elapsed >0 and <=360 minutes; longer records retained but flagged, not a TLC legal limit',
       dst_rule='Ambiguous/nonexistent endpoint hours not guessed; null UTC/duration and explicit flags',
       hourly_rows=len(summary),hourly_excluded_real_hours=int((~summary.eligible_for_hourly_analysis).sum()),
       calendar_rows=len(cal),coordinator_wall_seconds=round(time.monotonic()-start,2),
       timing_note='With --resume, coordinator time excludes earlier completed month jobs; see per-file runtime_seconds.',**totals)
    (out/'quality_report.json').write_text(json.dumps(qa,indent=2),encoding='utf-8')
    print('FULL RUN VERIFIED '+json.dumps(qa),flush=True)

if __name__=='__main__': main()
