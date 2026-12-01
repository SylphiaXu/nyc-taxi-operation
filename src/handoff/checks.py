"""A-to-B acceptance checks. File checks use the standard library and never read .env."""
import csv
import hashlib
import json
import math
from pathlib import Path
from src.insights.catalog import load_catalog

ROOT=Path(__file__).resolve().parents[2]
INTEGER_COLUMNS=['requested_hours','weather_observed_hours','eligible_hours','trip_count','duration_trip_count','fare_trip_count','total_amount_trip_count']
FLOAT_COLUMNS=['duration_minutes_sum','fare_amount_sum','total_amount_trip_count','total_amount_sum','avg_trips_per_hour','avg_trip_duration_minutes','avg_base_fare','weather_coverage_fraction']

def read_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def _number(value):
    if value is None or value=='':return None
    n=float(value)
    return None if math.isnan(n) else n

def compare_zone_result(actual,expected,*,relative=1e-8,absolute=1e-6):
    """Order-independent comparison; reject missing/duplicate zones and changed metrics."""
    def index(rows):
        out={}
        for r in rows:
            k=int(r['zone_id'])
            if k in out:raise ValueError('Duplicate zone in query result')
            out[k]=r
        return out
    a,b=index(actual),index(expected)
    if set(a)!=set(b):raise ValueError('Query zone coverage differs from saved verified sample')
    for zone in b:
        for col in ['zone_name','borough']:
            if a[zone].get(col)!=b[zone].get(col):raise ValueError(f'Zone {zone}: {col} differs')
        for col in INTEGER_COLUMNS:
            av,bv=_number(a[zone].get(col)),_number(b[zone].get(col))
            if av!=bv:raise ValueError(f'Zone {zone}: {col} differs')
        for col in FLOAT_COLUMNS:
            av,bv=_number(a[zone].get(col)),_number(b[zone].get(col))
            if av is None and bv is None:continue
            if av is None or bv is None or not math.isclose(av,bv,rel_tol=relative,abs_tol=absolute):
                raise ValueError(f'Zone {zone}: {col} differs')
    return {'status':'PASS','zones':len(b)}

def validate_assets(root=ROOT):
    root=Path(root)
    paths=['data/manifests/b_handoff.json','data/sample/handoff/case_manifest.json',
           'data/reference/insight_catalog.json','data/sample/handoff/monthly_time_profile.csv',
           'reports/database/actual_zone_query.csv','reports/database/actual_time_profile.csv',
           'sql/warehouse.sql','docs/handoff/START_HERE_B_CN.md']
    for path in paths:
        if not (root/path).is_file():raise ValueError('Missing handoff file: '+path)
    manifest=json.loads((root/paths[0]).read_text(encoding='utf-8'))
    case=json.loads((root/paths[1]).read_text(encoding='utf-8'))
    catalog=load_catalog(root/'data/reference/insight_catalog.json')
    if len(catalog)!=manifest['insights']['count']:raise ValueError('Catalog count differs from handoff manifest')
    if any(c['published'] for c in catalog if c['category']=='天气候选'):raise ValueError('Weather candidates were enabled without review')
    sample=read_csv(root/case['expected_csv'])
    if len(sample)!=case['expected_rows']:raise ValueError('Unexpected verified sample row count')
    if len({r['zone_id'] for r in sample})!=len(sample):raise ValueError('Duplicate verified sample zone')
    hours=case['expected_clock_hours_per_zone']
    for r in sample:
        if int(r['eligible_hours'])!=hours:raise ValueError('Unexpected sample denominator')
        if not math.isclose(float(r['trip_count'])/hours,float(r['avg_trips_per_hour']),rel_tol=1e-10,abs_tol=1e-8):
            raise ValueError('Sample pickup rate does not reconcile')
    profiles=read_csv(root/'data/sample/handoff/monthly_time_profile.csv')
    if len(profiles)!=1008:raise ValueError('Expected 42 service-months x 24 local hours')
    keys={(r['service'],int(r['year']),int(r['month']),int(r['hour'])) for r in profiles}
    if len(keys)!=len(profiles):raise ValueError('Duplicate monthly profile key')
    for r in profiles:
        if int(r['hours'])<=0 or float(r['trips'])<0 or not 0<=float(r['durationTrips'])<=float(r['trips']):
            raise ValueError('Invalid monthly profile sample')
    return {'status':'PASS','mode':'offline_files','database_checked':False,
            'catalog_cards':len(catalog),'weather_candidates_unpublished':sum(not c['published'] for c in catalog),
            'verified_sample_zones':len(sample),'monthly_profile_rows':len(profiles),
            'bundle_download_url':manifest['data_bundle']['download_url'],
            'note':'PASS validates the handoff files. Use --database after configuring your own PostgreSQL.'}

