"""Download a deduplicated ERA5 weather supplement for NYC TLC zones.

Run with Python 3.10+ (stdlib only; Windows may require `pip install tzdata`).
The dates match the team's taxi inputs: 2025 full year + Jan-Sep 2026.
No credentials are required. Source terms: educational/noncommercial API use.
"""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.parse import urlencode
import csv,json,math,subprocess,hashlib,zipfile,struct

ROOT=Path(__file__).resolve().parents[1]/'data/external/weather'
RAW=ROOT/'raw';OUT=ROOT/'processed';DOC=ROOT/'docs'
for p in [RAW,OUT,DOC]:p.mkdir(parents=True,exist_ok=True)
TZ=ZoneInfo('America/New_York');UTC=timezone.utc
BOROUGHS={'Manhattan','Brooklyn','Queens','Bronx','Staten Island'}
SOURCE_ZONES='https://data.cityofnewyork.us/resource/8meu-9t5y.geojson?$limit=300'
API='https://archive-api.open-meteo.com/v1/archive'
VARIABLES=['temperature_2m','precipitation','rain','snowfall','wind_speed_10m']
RETRIEVED=datetime.now(UTC).isoformat()

def download(url,path,timeout=55):
    result=subprocess.run(['curl.exe' if __import__('os').name=='nt' else 'curl','--fail','--silent','--show-error','--location','--retry','1','--retry-delay','1','--max-time',str(timeout),url,'-o',str(path)],capture_output=True,text=True)
    if result.returncode:raise RuntimeError(f'Download failed for {path.name}: {result.stderr[:400]}')
    return json.loads(path.read_text(encoding='utf-8'))

def ring_area_centroid(ring):
    # Translate near the origin to reduce cancellation in longitude/latitude arithmetic.
    ox,oy=ring[0];pts=[(x-ox,y-oy) for x,y,*_ in ring];cross=[];cx=cy=0
    for (x,y),(a,b) in zip(pts,pts[1:]+pts[:1]):
        c=x*b-a*y;cross.append(c);cx+=(x+a)*c;cy+=(y+b)*c
    twice=sum(cross)
    if abs(twice)<1e-15:return 0,ox,oy
    return abs(twice)/2,ox+cx/(3*twice),oy+cy/(3*twice)

def polygon_centroid(rings):
    a,cx,cy=ring_area_centroid(rings[0]);sx=a*cx;sy=a*cy
    for ring in rings[1:]:
        ha,hx,hy=ring_area_centroid(ring);a-=ha;sx-=ha*hx;sy-=ha*hy
    return a,sx/a,sy/a

def haversine(lat1,lon1,lat2,lon2):
    a,b=math.radians(lat1),math.radians(lat2);dl=math.radians(lon2-lon1)
    return 6371*2*math.asin(min(1,math.sqrt(math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(dl/2)**2)))

def write_csv(path,rows,fields=None):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=fields or list(rows[0]));writer.writeheader();writer.writerows(rows)

def main():
    zones_path=ROOT/'taxi_zones_source.geojson'
    geo=json.loads(zones_path.read_text(encoding='utf-8')) if zones_path.exists() else download(SOURCE_ZONES,zones_path)
    # NYC's GeoJSON repeats IDs 56 and 103 for separate polygons. The official
    # TLC shapefile has the correct 57, 104, 105 IDs. Match by borough, zone,
    # and the source Shape_Area attribute; never join on the erroneous IDs.
    official=ROOT/'taxi_zones_official.zip'
    if not official.exists():
        url='https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip'
        subprocess.run(['curl.exe' if __import__('os').name=='nt' else 'curl','--fail','--silent','--show-error','--location',url,'-o',str(official)],check=True)
    with zipfile.ZipFile(official) as z:
        db=z.read(next(n for n in z.namelist() if n.endswith('.dbf')))
    nr=struct.unpack('<I',db[4:8])[0];header,record=struct.unpack('<HH',db[8:12])
    fields=[(db[i:i+11].split(b'\0')[0].decode(),db[i+16]) for i in range(32,header-1,32)]
    official_rows=[]
    for j in range(nr):
        pos=header+j*record+1;row={}
        for name,length in fields:
            row[name]=db[pos:pos+length].decode().strip();pos+=length
        official_rows.append(row)
    zones=[];id_corrections=[]
    for feature in geo['features']:
        p=feature['properties']
        if p['borough'] not in BOROUGHS:continue
        matches=[r for r in official_rows if r['borough']==p['borough'] and r['zone']==p['zone'] and abs(float(r['Shape_Area'])-float(p['shape_area']))<1e-12]
        assert len(matches)==1,(p,matches)
        location_id=int(matches[0]['LocationID'])
        if location_id!=int(p['locationid']):id_corrections.append({'geojson_id':int(p['locationid']),'correct_TLC_id':location_id,'zone':p['zone']})
        polys=feature['geometry']['coordinates'] if feature['geometry']['type']=='MultiPolygon' else [feature['geometry']['coordinates']]
        centres=[polygon_centroid(poly) for poly in polys]
        area=sum(a for a,x,y in centres);lon=sum(a*x for a,x,y in centres)/area;lat=sum(a*y for a,x,y in centres)/area
        # Choose a regular 0.25-degree ERA5 reference cell around this representative centroid.
        # The API then verifies the selected reference coordinates. These are NOT pickup coordinates.
        glat=round(lat*4)/4;glon=round(lon*4)/4;grid=f'era5_{glat:.2f}_{glon:.2f}'
        zones.append({'LocationID':location_id,'borough':p['borough'],'zone':p['zone'],'zone_reference_latitude':round(lat,6),'zone_reference_longitude':round(lon,6),'weather_grid_id':grid,'weather_grid_latitude':glat,'weather_grid_longitude':glon,'reference_distance_km':round(haversine(lat,lon,glat,glon),3),'assignment_method':'zone_centroid_to_regular_0.25deg_ERA5_reference_grid'})
    zones.sort(key=lambda r:r['LocationID'])
    assert len(zones)==262 and len({r['LocationID'] for r in zones})==262
    grids={r['weather_grid_id']:(r['weather_grid_latitude'],r['weather_grid_longitude']) for r in zones}
    print(f'Prepared {len(zones)} NYC zones across {len(grids)} shared ERA5 reference grids.',flush=True)
    jobs=[]
    for gid,(lat,lon) in sorted(grids.items()):
        for year,end in [(2025,'2026-01-01'),(2026,'2026-10-01')]:
            params={'latitude':lat,'longitude':lon,'start_date':f'{year}-01-01','end_date':end,'hourly':','.join(VARIABLES),'models':'era5','timezone':'GMT','timeformat':'unixtime','temperature_unit':'celsius','wind_speed_unit':'kmh','precipitation_unit':'mm','cell_selection':'nearest','elevation':'nan'}
            jobs.append((gid,year,API+'?'+urlencode(params),RAW/f'{gid}_{year}_raw.json'))
    responses={};provenance=[]
    def get(job):
        gid,year,url,path=job
        # Reuse only a complete local response from this exact request.
        data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else download(url,path)
        if data.get('error'):raise RuntimeError(data)
        return job,data
    with ThreadPoolExecutor(max_workers=3) as pool:
        for future in as_completed([pool.submit(get,job) for job in jobs]):
            (gid,year,url,path),data=future.result();lat,lon=grids[gid]
            assert abs(data['latitude']-lat)<1e-4 and abs(data['longitude']-lon)<1e-4,(gid,data['latitude'],data['longitude'])
            assert data['utc_offset_seconds']==0
            assert data['hourly_units']['temperature_2m']=='°C' and data['hourly_units']['precipitation']=='mm'
            assert data['hourly_units']['snowfall']=='cm' and data['hourly_units']['wind_speed_10m']=='km/h'
            responses[(gid,year)]=data
            provenance.append({'weather_grid_id':gid,'year':year,'source_url':url,'local_file':str(path.relative_to(ROOT)),'returned_latitude':data['latitude'],'returned_longitude':data['longitude'],'units':data['hourly_units'],'raw_rows':len(data['hourly']['time']),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
            print(f'Fetched {gid} / {year}.',flush=True)
    write_csv(OUT/'NYC_Taxi_Zone_Weather_Lookup.csv',zones)
    report={'retrieved_at_utc':RETRIEVED,'source':'Open-Meteo Historical Weather API, ERA5','model_resolution':'0.25 degrees (~25 km)','source_zone_url':SOURCE_ZONES,'borough_zone_counts':dict(Counter(r['borough'] for r in zones)),'zone_count':len(zones),'weather_grid_count':len(grids),'grid_to_zone_counts':dict(Counter(r['weather_grid_id'] for r in zones)),'grid_to_boroughs':{gid:sorted({z['borough'] for z in zones if z['weather_grid_id']==gid}) for gid in grids},'years':{},'requests':sorted(provenance,key=lambda x:(x['year'],x['weather_grid_id']))}
    report['zone_id_corrections']=id_corrections
    report['official_TLC_zone_source']='https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip'
    report['official_TLC_zone_sha256']=hashlib.sha256(official.read_bytes()).hexdigest()
    for year,end in [(2025,datetime(2026,1,1,tzinfo=TZ)),(2026,datetime(2026,10,1,tzinfo=TZ))]:
        start=datetime(year,1,1,tzinfo=TZ);us=int(start.timestamp());ue=int(end.timestamp());expected=int((ue-us)/3600)
        rows=[]
        for gid in sorted(grids):
            h=responses[(gid,year)]['hourly'];times=h['time'];positions={t:i for i,t in enumerate(times)}
            assert len(positions)==len(times)
            for stamp in range(us,ue,3600):
                i=positions[stamp];j=positions[stamp+3600];local=datetime.fromtimestamp(stamp,UTC).astimezone(TZ)
                # Instantaneous temperature/wind at pickup-hour start; precipitation for that hour
                # is the API's preceding-hour accumulation at the NEXT timestamp.
                values={'temperature_2m':h['temperature_2m'][i],'precipitation':h['precipitation'][j],'rain':h['rain'][j],'snowfall':h['snowfall'][j],'wind_speed_10m':h['wind_speed_10m'][i]}
                assert all(v is not None and math.isfinite(v) for v in values.values()),(gid,stamp,values)
                assert all(values[k]>=0 for k in ['precipitation','rain','snowfall','wind_speed_10m'])
                assert values['rain']<=values['precipitation']+0.11
                repeated=local.replace(fold=0).utcoffset()!=local.replace(fold=1).utcoffset()
                rows.append({'weather_grid_id':gid,'pickup_hour':local.strftime('%Y-%m-%d %H:%M:%S'),'time_utc':datetime.fromtimestamp(stamp,UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),'utc_offset_hours':int(local.utcoffset().total_seconds()/3600),'local_hour_fold':local.fold,'is_dst_ambiguous_hour':repeated,**values,'precipitation_window_end_utc':datetime.fromtimestamp(stamp+3600,UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),'is_rainy':values['rain']>0,'is_dry':values['precipitation']==0,'weather_class':'rain' if values['rain']>0 else ('dry' if values['precipitation']==0 else 'other_precipitation')})
        assert len(rows)==expected*len(grids)
        assert len({(r['weather_grid_id'],r['time_utc']) for r in rows})==len(rows)
        for gid in grids:
            rs=[r for r in rows if r['weather_grid_id']==gid]
            assert len(rs)==expected
            assert all(datetime.fromisoformat(b['time_utc'].replace('Z','+00:00'))-datetime.fromisoformat(a['time_utc'].replace('Z','+00:00'))==timedelta(hours=1) for a,b in zip(rs,rs[1:]))
        path=OUT/f'NYC_Hourly_Weather_{year}_ERA5.csv';write_csv(path,rows)
        report['years'][str(year)]={'local_start_inclusive':start.isoformat(),'local_end_exclusive':end.isoformat(),'expected_hours_per_grid':expected,'rows':len(rows),'missing_required_values':0,'duplicate_grid_utc_keys':0,'utc_gaps':0,'dst_ambiguous_rows':sum(r['is_dst_ambiguous_hour'] for r in rows),'local_join_safe_rows':sum(not r['is_dst_ambiguous_hour'] for r in rows),'file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        print(f'Built {path.name}: {len(rows):,} rows; {expected:,} hours/grid. Checks passed.',flush=True)
    (DOC/'PROVENANCE_AND_VALIDATION.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (DOC/'FIELD_DICTIONARY.json').write_text(json.dumps({'grain':'one row per weather_grid_id × UTC pickup-hour start','timezone':'America/New_York for pickup_hour; authoritative time_utc is UTC','temperature_2m':'degrees C; instantaneous at pickup-hour start','precipitation':'mm; total over the pickup hour, retrieved from next API timestamp','rain':'mm liquid precipitation over pickup hour','snowfall':'cm snowfall over pickup hour, not water-equivalent mm','wind_speed_10m':'km/h; instantaneous at pickup-hour start','is_rainy':'rain > 0 mm','is_dry':'precipitation = 0 mm','is_dst_ambiguous_hour':'both occurrences of repeated local fall-back hour are true; do not join naively on local timestamps','local_hour_fold':'0 first occurrence, 1 second occurrence of repeated local hour','LocationID':'official TLC pickup zone ID; lookup excludes EWR/unknown zones','weather_grid_id':'shared reference grid, not a weather station or exact pickup location'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'zones':len(zones),'grids':len(grids),'years':report['years']},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
