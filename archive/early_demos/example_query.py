from pathlib import Path
import sys,json,csv
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'vendor'))
import pyarrow.parquet as pq
import pandas as pd
DATA=ROOT.parent/'tlc_2025_2026'; AUX=DATA/'auxiliary'
w=pd.read_csv(AUX/'Manhattan_Hourly_Weather_2025_ERA5.csv')
w['hour']=pd.to_datetime(w.pickup_hour)
eligible=w[(w.hour.dt.month==9)&(w.hour.dt.dayofweek<5)&(w.hour.dt.hour.isin([17,18,19]))&(w.rain>0)].copy()
hours=set(eligible.hour); denominator=len(hours)
zones=pd.read_csv(AUX/'taxi_zone_lookup.csv'); manhattan=set(zones[zones.Borough=='Manhattan'].LocationID)
clean=[];counts={}
for service,prefix in [('yellow','tpep'),('green','lpep')]:
    cols=[f'{prefix}_pickup_datetime',f'{prefix}_dropoff_datetime','PULocationID','fare_amount','trip_distance']
    df=pq.read_table(DATA/f'{service}_tripdata_2025-09.parquet',columns=cols).to_pandas()
    df=df.rename(columns={f'{prefix}_pickup_datetime':'pickup',f'{prefix}_dropoff_datetime':'dropoff'})
    df['hour']=df.pickup.dt.floor('h')
    df=df[df.hour.isin(hours)&df.PULocationID.isin(manhattan)].copy()
    before=len(df);df['minutes']=(df.dropoff-df.pickup).dt.total_seconds()/60
    df=df[(df.fare_amount>0)&(df.minutes>0)&(df.minutes<=180)&(df.trip_distance>0)].copy()
    counts[service]={'matched_rows':before,'accepted_rows':len(df),'excluded_rows':before-len(df)}
    df['service']=service;clean.append(df)
all_data=pd.concat(clean)
agg=all_data.groupby('PULocationID').agg(trips=('fare_amount','size'),base_fares=('fare_amount','sum'),mean_fare=('fare_amount','mean'),mean_duration=('minutes','mean')).reset_index().merge(zones[['LocationID','Zone']],left_on='PULocationID',right_on='LocationID')
agg['trips_per_hour']=agg.trips/denominator;agg['fares_per_hour']=agg.base_fares/denominator
agg=agg.sort_values('fares_per_hour',ascending=False)
out={'scope':'September 2025, weekdays, pickup 17:00–20:00, rain > 0 mm, Manhattan pickups, Yellow+Green','eligible_hours':denominator,'counts':counts,'top_zones':agg.head(5).to_dict('records'),'method':'Positive base fare and distance; duration >0 and <=180 minutes; unmodified source has no trip ID, so exact duplicates were not dropped automatically. Hour denominator includes all eligible rainy hours, including zero-trip zone hours. This worked example is descriptive, not a causal weather estimate or dispatch recommendation.'}
(ROOT/'worked_example.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(out,indent=2))
