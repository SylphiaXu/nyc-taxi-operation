"""Integration checks use synthetic records, never invented project findings."""
from pathlib import Path
import pandas as pd
import pyarrow.parquet as pq
import pytest

from src.etl.time import check_edge_cases
from src.etl.pipeline import enrich_batch, process_file, ROOT
from src.etl.fare_weather import run_fare_weather
from src.analysis.time_profiles import time_profile


@pytest.fixture
def inputs():
    raw = pd.DataFrame({
        'lpep_pickup_datetime':pd.to_datetime(['2025-01-01 00:05','2025-01-01 00:10','2025-01-01 00:15','2025-01-01 00:20','2025-01-01 00:25','2025-02-01 00:00']),
        'lpep_dropoff_datetime':pd.to_datetime(['2025-01-01 00:25','2025-01-01 00:10','2025-01-01 00:14','2025-01-01 07:20','2025-01-01 00:40','2025-02-01 00:20']),
        'PULocationID':[161,161,161,161,264,161], 'DOLocationID':[162]*6,
        'trip_distance':[2.,0.,-1.,100.,1.,2.],
        'fare_amount':[20.,0.,-10.,700.,15.,20.], 'total_amount':[25.,0.,-12.,710.,20.,25.],
    })
    weather = pd.DataFrame({
        'zone_id':[161], 'pickup_hour':pd.to_datetime(['2025-01-01 00:00']),
        'time_utc':pd.to_datetime(['2025-01-01 05:00'],utc=True),
        'weather_grid_id':['synthetic_grid'], 'temperature_2m':[0.], 'precipitation':[0.],
        'rain':[0.], 'snowfall':[0.], 'wind_speed_10m':[10.],
        'is_rainy':[False], 'is_dry':[True], 'weather_class':['dry'],
    })
    zones=pd.read_csv(ROOT/'data/reference/zones.csv',keep_default_na=False)
    calendar=set(pd.read_csv(ROOT/'data/reference/calendar.csv').date_key)
    return raw,weather,zones,calendar


def test_midnight_dst_and_duration_boundaries():
    check_edge_cases()


def test_row_identity_and_separate_masks(inputs):
    raw,weather,zones,calendar=inputs
    got=enrich_batch(raw,service='green',month='2025-01',source_file='green_tripdata_2025-01.parquet',first_row=10,zones=zones,weather=weather,calendar_keys=calendar)
    assert len(got)==len(raw)
    assert got.source_row_number.tolist()==list(range(10,16))
    assert got.is_valid_pickup_time.sum()==5
    assert got.is_valid_duration.sum()==2
    assert got.loc[0,'trip_duration_minutes']==20
    assert got.loc[[1,2,3],'trip_duration_minutes'].isna().all()
    assert got.weather_matched.sum()==4
    assert got.loc[4,'pu_location_status']=='unknown'
    assert got.loc[4,'weather_match_reason']=='invalid_pickup_zone_in_month'
    assert got.loc[5,'weather_match_reason']=='out_of_file_month'
    assert got.fare_amount_usable.tolist()==[True,False,False,False,True,True]


def test_duplicate_weather_keys_fail_before_join(inputs):
    raw,weather,_,_=inputs
    with pytest.raises(ValueError,match='Duplicate weather'):
        run_fare_weather(raw,pd.concat([weather,weather]),service='green',source_month='2025-01')


def test_batched_write_and_rerun_do_not_append(inputs,tmp_path):
    raw,weather,zones,calendar=inputs
    source=tmp_path/'green_tripdata_2025-01.parquet'
    raw.to_parquet(source,index=False)
    out=tmp_path/'processed'
    first=process_file(source,out,zones,weather,calendar,batch_size=2)
    second=process_file(source,out,zones,weather,calendar,batch_size=3)
    data=pd.read_parquet(out/'green_tripdata_2025-01_enriched.parquet')
    assert first['source_rows']==first['output_rows']==6
    assert second['counts']==first['counts']
    assert data.source_row_number.tolist()==list(range(6))
    assert not data.duplicated(['source_file','source_row_number']).any()


def test_2026_is_not_silently_accepted(inputs,tmp_path):
    _,weather,zones,calendar=inputs
    with pytest.raises(ValueError,match='2025'):
        process_file(tmp_path/'green_tripdata_2026-01.parquet',tmp_path,zones,weather,calendar)


def test_profile_uses_weighted_duration_and_zero_hours():
    rows=pd.DataFrame({
        'date':['2025-01-01']*3,'eligible_for_hourly_analysis':[True,True,False],
        'service_type':['green']*3,'day_type':['Weekday']*3,'pickup_hour':[0]*3,
        'hour_start_utc':['a','b','c'],'trip_count':[10,0,None],
        'duration_trip_count':[2,0,None],'duration_minutes_sum':[40,0,None],
    })
    out=time_profile(rows)
    assert out.iloc[0].avg_trips_per_hour==5
    assert out.iloc[0].avg_trip_duration_minutes==20


def test_calendar_and_zone_keys_are_unique():
    calendar=pd.read_csv(ROOT/'data/reference/calendar.csv')
    zones=pd.read_csv(ROOT/'data/reference/zones.csv')
    assert len(calendar)==730 and calendar.date_key.is_unique
    assert zones.LocationID.is_unique
