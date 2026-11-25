#!/usr/bin/env python3
"""Join a real monthly TLC Yellow/Green trip Parquet with the prepared weather table.

Runs only when actual taxi trip files have been supplied. Guarantees no trip
multiplication and writes an auditable join report.

Usage:
  python join_weather.py --input yellow_tripdata_2025-01.parquet --service yellow \
    --weather weather_zone_hour.parquet --outdir joined_output
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import pandas as pd
from prepare_weather import merge_trips_to_zone_weather


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',required=True,help='A single monthly Yellow or Green parquet')
    p.add_argument('--service',required=True,choices=['yellow','green'])
    p.add_argument('--weather',required=True,help='weather_zone_hour.parquet')
    p.add_argument('--outdir',default='joined_output')
    args=p.parse_args()
    outdir=Path(args.outdir);outdir.mkdir(parents=True,exist_ok=True)
    trip_file=Path(args.input)
    pickup_col={'yellow':'tpep_pickup_datetime','green':'lpep_pickup_datetime'}[args.service]
    trips=pd.read_parquet(trip_file,engine='pyarrow')
    needed_cols=['zone_id','pickup_hour','weather_grid_id','time_utc','temperature_2m',
                 'precipitation','rain','snowfall','wind_speed_10m','is_rainy','is_dry','weather_class']
    w=pd.read_parquet(args.weather,columns=needed_cols,engine='pyarrow')
    joined,stats=merge_trips_to_zone_weather(trips,w,pickup_col)
    joined['service_type']=args.service
    target=outdir/(trip_file.stem+'_weather_joined.parquet')
    joined.to_parquet(target,engine='pyarrow',index=False)
    stats.update({'source_trip_file':trip_file.name,'service_type':args.service,
                 'join_keys':['PULocationID = zone_id','local pickup hour = pickup_hour'],
                 'interpretation':'Unmatched weather is left missing; repeated fall-back hours are excluded from weather comparison.'})
    qa=outdir/(trip_file.stem+'_weather_join_report.json')
    qa.write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'output_file':str(target),'report_file':str(qa),**stats},ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
