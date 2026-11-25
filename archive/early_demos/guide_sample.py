from pathlib import Path
import sys,json
ROOT=Path(__file__).parent;sys.path.insert(0,str(ROOT/'vendor'))
import pyarrow.parquet as pq
import pandas as pd
D=ROOT.parent/'tlc_2025_2026';A=D/'auxiliary'
z=pd.read_csv(A/'taxi_zone_lookup.csv');m=set(z[z.Borough=='Manhattan'].LocationID)
w=pd.read_csv(A/'Manhattan_Hourly_Weather_2025_ERA5.csv');w['h']=pd.to_datetime(w.pickup_hour)
h=set(w[(w.h.dt.month==9)&(w.h.dt.dayofweek<5)&(w.h.dt.hour.isin([17,18,19]))].h)
df=pq.read_table(D/'yellow_tripdata_2025-09.parquet',columns=['tpep_pickup_datetime','tpep_dropoff_datetime','PULocationID','DOLocationID','fare_amount','trip_distance']).to_pandas()
df['hour']=df.tpep_pickup_datetime.dt.floor('h');df['minutes']=(df.tpep_dropoff_datetime-df.tpep_pickup_datetime).dt.total_seconds()/60
df=df[df.hour.isin(h)&df.PULocationID.isin(m)]
before=len(df)
df=df[(df.fare_amount>0)&(df.trip_distance>0)&(df.minutes>0)&(df.minutes<=180)]
out={'scope':'Yellow Taxi, September 2025, weekdays, 17:00–20:00, all weather, Manhattan pickups','matched_hours':len(h),'retained_trips':len(df),'excluded_trips':before-len(df),'zones':[]}
for zid in [161,237]:
    s=df[df.PULocationID==zid];valid=s[s.DOLocationID.isin(set(z.LocationID)-{264,265})]
    dest=s.DOLocationID.value_counts().head(3)
    names=dict(zip(z.LocationID,z.Zone))
    counts=s.groupby(s.hour.dt.hour).size()
    out['zones'].append({'id':zid,'zone':names[zid],'trips':len(s),'trips_per_hour':len(s)/len(h),'median_fare':float(s.fare_amount.median()),'mean_minutes':float(s.minutes.mean()),'outside_manhattan_pct':100*(~valid.DOLocationID.isin(m)).mean(),'valid_destination_trips':len(valid),'busiest_hour':int(counts.idxmax()),'top_destinations':[{'zone':names.get(int(i),str(i)),'trips':int(n)} for i,n in dest.items()]})
(ROOT/'guide_sample.json').write_text(json.dumps(out,indent=2),encoding='utf-8');print(json.dumps(out,indent=2))
