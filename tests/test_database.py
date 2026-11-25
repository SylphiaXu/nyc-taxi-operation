"""Real PostgreSQL tests. Fixtures are synthetic and isolated in new temporary databases."""
import hashlib
import json
import os
from pathlib import Path
import uuid

import pandas as pd
from psycopg import sql
import pytest

from src.database.connection import connect
from src.database.loaders import (initialize,load_references,load_time_source,load_weather,load_city_summary,
                                  save_prepared_source,load_prepared_source,refresh_city_summary)
from src.database.queries import zone_summary,city_time_profile,warehouse_check,CoverageError
from src.etl.time import transform

pytestmark=pytest.mark.skipif(os.environ.get('RUN_POSTGRES_TESTS')!='1',reason='Set RUN_POSTGRES_TESTS=1 with a test-capable PostgreSQL connection')


@pytest.fixture
def db(monkeypatch):
    admin=connect(autocommit=True)
    name='taxi_test_'+uuid.uuid4().hex[:12]
    admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    monkeypatch.setenv('PGDATABASE',name)
    connection=None
    try:
        connection=connect(autocommit=True)
        initialize(connection);load_references(connection)
        yield connection
    finally:
        if connection:connection.close()
        admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
        admin.close()


def sample(tmp_path,service='green'):
    prefix='tpep' if service=='yellow' else 'lpep'
    source=f'{service}_tripdata_2025-01.parquet'
    raw=pd.DataFrame({
        prefix+'_pickup_datetime':pd.to_datetime(['2025-01-01 00:05','2025-01-01 00:10','2025-01-01 00:15','2025-01-01 00:20','2025-01-01 00:25','2025-02-01 00:00']),
        prefix+'_dropoff_datetime':pd.to_datetime(['2025-01-01 00:25','2025-01-01 00:10','2025-01-01 00:14','2025-01-01 07:20','2025-01-01 00:40','2025-02-01 00:20']),
        'PULocationID':[161,161,161,161,264,161],'DOLocationID':[162]*6,
        'trip_distance':[2.,0.,-1.,100.,1.,2.],
        'fare_amount':[20.,0.,-10.,700.,15.,20.],'total_amount':[25.,0.,-12.,710.,20.,25.],
    })
    frame=transform(raw,service,source,'2025-01',0)
    detail=tmp_path/f'trip_time_{source}';frame.to_parquet(detail,index=False)
    qa={'source_file':source,'source_rows':6,'output_rows':6,'source_sha256':hashlib.sha256(b'synthetic fixture').hexdigest(),
        'source_bytes':1234,'is_valid_pickup_time':5,'is_valid_duration':2}
    quality=tmp_path/f'qa_{source}.json';quality.write_text(json.dumps(qa))
    return detail,quality


def weather_sample(db,tmp_path):
    mapping=db.execute('SELECT * FROM taxi.zone_weather_map WHERE zone_id IN(161,162) ORDER BY zone_id').fetchall()
    rows=[]
    for item in mapping:
        for hour in [5,6]:
            rows.append(dict(zone_id=item['zone_id'],weather_grid_id=item['weather_grid_id'],
                time_utc=pd.Timestamp(f'2025-01-01 {hour:02d}:00',tz='UTC'),temperature_2m=0.,
                precipitation=1. if hour==5 else 0.,rain=1. if hour==5 else 0.,snowfall=0.,wind_speed_10m=10.,
                is_rainy=hour==5,is_dry=hour!=5,weather_class='rain' if hour==5 else 'dry'))
    path=tmp_path/'synthetic_weather.parquet';pd.DataFrame(rows).to_parquet(path,index=False)
    return path


def test_reference_and_source_reruns_are_idempotent(db,tmp_path):
    assert load_references(db)['calendar']['status']=='unchanged'
    detail,quality=sample(tmp_path)
    first=load_time_source(db,detail,quality);again=load_time_source(db,detail,quality)
    assert first['input_rows']==6 and first['valid_pickup_rows']==5
    assert again['status']=='unchanged'
    report=warehouse_check(db)
    assert report['sources']['source_files']==1 and report['zone_hour']['valid_pickup_rows']==5


def test_prepared_bundle_preserves_counts_and_rejects_modified_bytes(db,tmp_path):
    detail,quality=sample(tmp_path)
    directory=tmp_path/'prepared'
    save_prepared_source(detail,quality,directory)
    metadata=next(directory.glob('*.json'))
    assert load_prepared_source(db,metadata)['valid_pickup_rows']==5
    assert load_prepared_source(db,metadata)['status']=='unchanged'
    aggregate=next(directory.glob('*.parquet'))
    with aggregate.open('ab') as stream:stream.write(b'changed')
    with pytest.raises(ValueError,match='checksum'):load_prepared_source(db,metadata)
    assert warehouse_check(db)['zone_hour']['valid_pickup_rows']==5


def test_city_refresh_preserves_zero_hour_exposure_and_reconciles_sources(db,tmp_path):
    load_time_source(db,*sample(tmp_path))
    assert refresh_city_summary(db)['rows']==744
    assert refresh_city_summary(db)['status']=='unchanged'
    total=db.execute('SELECT sum(trip_count) n,sum(duration_trip_count) d FROM taxi.city_time_hour').fetchone()
    assert total['n']==5 and total['d']==2
    profile=city_time_profile(db,year=2025)
    assert profile.trip_count.sum()==5 and profile.eligible_hours.sum()==744


def test_fall_dst_uses_real_elapsed_minutes_without_counting_ambiguous_zero_hours(db,tmp_path):
    source='green_tripdata_2025-11.parquet'
    raw=pd.DataFrame({'lpep_pickup_datetime':pd.to_datetime(['2025-11-02 00:30','2025-11-02 02:30','2025-11-02 01:30']),
        'lpep_dropoff_datetime':pd.to_datetime(['2025-11-02 02:30','2025-11-02 02:40','2025-11-02 01:40']),
        'PULocationID':[161]*3,'DOLocationID':[162]*3,'fare_amount':[20.]*3,'total_amount':[25.]*3})
    detail=tmp_path/('trip_time_'+source)
    frame=transform(raw,'green',source,'2025-11',0);frame.to_parquet(detail,index=False)
    qa=tmp_path/'qa_november.json'
    qa.write_text(json.dumps({'source_file':source,'source_rows':3,'output_rows':3,'source_sha256':'a'*64,
        'source_bytes':100,'is_valid_pickup_time':2,'is_valid_duration':2}))
    load_time_source(db,detail,qa)
    row=zone_summary(db,start_date='2025-11-02',end_date='2025-11-02',hours=[0,1,2],zone_ids=[161]).iloc[0]
    assert row.trip_count==2 and row.eligible_hours==2
    assert row.duration_minutes_sum==190
    refresh_city_summary(db)
    coverage=db.execute('SELECT count(*) n,count(*) FILTER(WHERE eligible_for_hourly_analysis) eligible FROM taxi.city_time_hour').fetchone()
    assert coverage['n']==721 and coverage['eligible']==719


def test_exposure_includes_zero_hours_and_keeps_separate_samples(db,tmp_path):
    load_time_source(db,*sample(tmp_path))
    row=zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',hours=[0,1],zone_ids=[161]).iloc[0]
    assert row.trip_count==4 and row.eligible_hours==2 and row.avg_trips_per_hour==2
    assert row.duration_trip_count==1 and row.avg_trip_duration_minutes==20
    assert row.fare_trip_count==1 and row.fare_amount_sum==20


def test_two_services_use_clock_hours_once(db,tmp_path):
    load_time_source(db,*sample(tmp_path,'green'))
    load_time_source(db,*sample(tmp_path,'yellow'))
    row=zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',hours=[0,1],zone_ids=[161]).iloc[0]
    assert row.trip_count==8 and row.eligible_hours==2 and row.avg_trips_per_hour==4


def test_unsupported_months_are_not_reported_as_zero_demand(db,tmp_path):
    load_time_source(db,*sample(tmp_path))
    with pytest.raises(CoverageError):zone_summary(db,start_date='2026-01-01',end_date='2026-01-01')
    with pytest.raises(CoverageError):zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',services=['yellow'])


def test_bad_replacement_rolls_back_without_losing_old_source(db,tmp_path):
    detail,quality=sample(tmp_path);load_time_source(db,detail,quality)
    frame=pd.read_parquet(detail);frame.loc[1,'source_row_number']=0;frame.to_parquet(detail,index=False)
    with pytest.raises(ValueError,match='identity'):load_time_source(db,detail,quality,replace=True)
    assert warehouse_check(db)['zone_hour']['valid_pickup_rows']==5


def test_changed_source_requires_explicit_replacement(db,tmp_path):
    detail,quality=sample(tmp_path);load_time_source(db,detail,quality)
    frame=pd.read_parquet(detail);frame.loc[0,'fare_amount']=22.;frame.to_parquet(detail,index=False)
    with pytest.raises(ValueError,match='changed'):load_time_source(db,detail,quality)
    load_time_source(db,detail,quality,replace=True)
    row=zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',zone_ids=[161]).iloc[0]
    assert row.fare_amount_sum==22.


def test_weather_normalization_and_weather_hour_denominator(db,tmp_path):
    load_time_source(db,*sample(tmp_path))
    path=weather_sample(db,tmp_path)
    loaded=load_weather(db,path)
    assert loaded['grid_hours']<=loaded['source_zone_hours']
    assert load_weather(db,path)['status']=='unchanged'
    row=zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',hours=[0,1],zone_ids=[161],weather_classes=['rain']).iloc[0]
    assert row.trip_count==4 and row.eligible_hours==1 and row.weather_observed_hours==2
    assert row.avg_trips_per_hour==4


def test_duplicate_weather_keys_rejected(db,tmp_path):
    path=weather_sample(db,tmp_path);frame=pd.read_parquet(path)
    pd.concat([frame,frame.iloc[:1]]).to_parquet(path,index=False)
    with pytest.raises(ValueError,match='Duplicate'):load_weather(db,path)
    assert db.execute('SELECT count(*) n FROM taxi.weather_batch').fetchone()['n']==0


def test_parameter_values_cannot_become_sql(db,tmp_path):
    load_time_source(db,*sample(tmp_path))
    with pytest.raises(ValueError):zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',sort_by='trip_count; DROP SCHEMA taxi CASCADE')
    with pytest.raises(ValueError):zone_summary(db,start_date='2025-01-01',end_date='2025-01-01',zone_ids=['161 OR 1=1'])
    assert warehouse_check(db)['sources']['source_files']==1


def test_city_summary_uses_valid_duration_weights_and_excludes_ambiguous_hours(db,tmp_path):
    frame=pd.DataFrame(dict(service_type=['green']*3,hour_start_utc=pd.to_datetime(['2025-01-01 05:00','2025-01-02 05:00','2025-11-02 05:00'],utc=True),
        date_key=[20250101,20250102,20251102],pickup_hour=[0,0,1],eligible_for_hourly_analysis=[True,True,False],
        trip_count=[2,3,None],duration_trip_count=[1,1,None],duration_minutes_sum=[10.,30.,None]))
    path=tmp_path/'city.csv';frame.to_csv(path,index=False)
    qa=tmp_path/'city_quality.json';qa.write_text(json.dumps(dict(is_valid_pickup_time=5,is_valid_duration=2,hourly_rows=3,source_rows=6,source_bytes=1234,files=1)))
    load_city_summary(db,path,qa)
    assert load_city_summary(db,path,qa)['status']=='unchanged'
    profile=city_time_profile(db,year=2025)
    assert profile.trip_count.sum()==5 and profile.duration_trip_count.sum()==2
