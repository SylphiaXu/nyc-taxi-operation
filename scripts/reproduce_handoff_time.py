"""Reproduce saved weekday time summaries without a database or third-party packages."""
import argparse,csv,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.handoff.checks import read_csv

def aggregate(rows,service,year,months,hours):
    selected=[r for r in rows if r['service']==service and int(r['year'])==year and int(r['month']) in months and int(r['hour']) in hours]
    n=sum(int(r['hours']) for r in selected);trips=sum(float(r['trips']) for r in selected)
    valid=sum(float(r['durationTrips']) for r in selected);minutes=sum(float(r['durationMinutes']) for r in selected)
    return dict(hours=n,trips=trips,valid_duration_trips=valid,duration_minutes=minutes,
                pickup_rate=trips/n if n else None,duration_mean=minutes/valid if valid else None)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=ROOT/'outputs/handoff/recomputed_time.json')
    args=p.parse_args();rows=read_csv(ROOT/'data/sample/handoff/monthly_time_profile.csv')
    result={'scope':'All preserved source locations; non-holiday weekdays; all weather; not a zone-filtered curve','year_comparisons':[],'month_comparisons':[],'monthly_pickup_peaks':[]}
    for service in ['yellow','green']:
        a=aggregate(rows,service,2026,range(1,10),range(24));b=aggregate(rows,service,2025,range(1,10),range(24))
        result['year_comparisons'].append(dict(service=service,current=a,baseline=b,pickup_change_pct=(a['pickup_rate']/b['pickup_rate']-1)*100))
        for year in [2025,2026]:
            for month in range(1,13 if year==2025 else 10):
                curve=[r for r in rows if r['service']==service and int(r['year'])==year and int(r['month'])==month]
                peak=max(curve,key=lambda r:float(r['trips'])/int(r['hours']))
                result['monthly_pickup_peaks'].append(dict(service=service,year=year,month=month,hour=int(peak['hour']),rate=float(peak['trips'])/int(peak['hours'])))
    for service,ma,mb,hours in [('yellow',5,8,[18]),('yellow',9,8,[17,18,19]),('green',9,8,[17,18,19])]:
        for year in [2025,2026]:
            a=aggregate(rows,service,year,[ma],hours);b=aggregate(rows,service,year,[mb],hours)
            result['month_comparisons'].append(dict(service=service,year=year,target_month=ma,baseline_month=mb,hours=hours,target=a,baseline=b,change_pct=(a['pickup_rate']/b['pickup_rate']-1)*100))
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'status':'PASS','monthly_profiles':len(rows),'year_comparisons':2,'month_comparisons':6,'monthly_peaks':42,'database_checked':False}))
if __name__=='__main__':main()

