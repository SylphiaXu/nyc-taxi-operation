import argparse
import json
from pathlib import Path
from .connection import connect
from .loaders import (initialize,load_references,load_time_source,load_city_summary,load_weather,
                      load_prepared_source,load_normalized_weather,refresh_city_summary)
from .queries import warehouse_check,zone_summary,city_time_profile,available_data


def main():
    parser=argparse.ArgumentParser(description='A-owned PostgreSQL warehouse commands')
    parser.add_argument('--env-file',type=Path)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('init');sub.add_parser('load-references')
    sub.add_parser('refresh-city')
    prepared=sub.add_parser('load-prepared');prepared.add_argument('--directory',type=Path,required=True)
    prepared.add_argument('--replace-source',action='store_true')
    grid=sub.add_parser('load-grid-weather');grid.add_argument('--csv',type=Path,required=True)
    grid.add_argument('--metadata',type=Path,required=True);grid.add_argument('--replace',action='store_true')
    time=sub.add_parser('load-time');time.add_argument('--directory',type=Path,required=True)
    time.add_argument('--replace-source',action='store_true')
    city=sub.add_parser('load-city');city.add_argument('--csv',type=Path,required=True);city.add_argument('--quality',type=Path,required=True)
    city.add_argument('--replace',action='store_true')
    weather=sub.add_parser('load-weather');weather.add_argument('--parquet',type=Path,required=True);weather.add_argument('--replace',action='store_true')
    sub.add_parser('check');sub.add_parser('available')
    profile=sub.add_parser('time-profile');profile.add_argument('--year',type=int,default=2025);profile.add_argument('--output',type=Path)
    query=sub.add_parser('zone-summary');query.add_argument('--start',required=True);query.add_argument('--end',required=True)
    query.add_argument('--services',nargs='+');query.add_argument('--hours',type=int,nargs='+');query.add_argument('--weather',nargs='+')
    query.add_argument('--zones',type=int,nargs='+');query.add_argument('--output',type=Path)
    args=parser.parse_args()
    with connect(args.env_file,autocommit=True) as conn:
        if args.command=='init':initialize(conn);result={'status':'initialized','schema':'taxi'}
        elif args.command=='load-references':result=load_references(conn)
        elif args.command=='refresh-city':result=refresh_city_summary(conn,replace=True)
        elif args.command=='load-prepared':
            metadata=sorted(args.directory.glob('*_zone_hour.json'))
            if not metadata:raise ValueError('No source aggregate metadata files')
            results=[]
            for path in metadata:
                report=load_prepared_source(conn,path,replace=args.replace_source)
                print(json.dumps(report),flush=True);results.append(report)
            result={'completed_sources':len(results)}
        elif args.command=='load-grid-weather':result=load_normalized_weather(conn,args.csv,args.metadata,replace=args.replace)
        elif args.command=='load-time':
            reports=sorted(args.directory.glob('qa_*_tripdata_*.json'))
            if not reports:raise ValueError('No per-source QA reports in --directory')
            result=[]
            for quality in reports:
                source=json.loads(quality.read_text())['source_file']
                detail=args.directory/'data'/('trip_time_'+source)
                report=load_time_source(conn,detail,quality,replace=args.replace_source)
                print(json.dumps(report),flush=True);result.append(report)
            result={'completed_sources':len(result),'statuses':{name:sum(r['status']==name for r in result) for name in ['loaded','unchanged']}}
        elif args.command=='load-city':result=load_city_summary(conn,args.csv,args.quality,replace=args.replace)
        elif args.command=='load-weather':result=load_weather(conn,args.parquet,replace=args.replace)
        elif args.command=='check':result=warehouse_check(conn)
        elif args.command=='available':result=available_data(conn)
        else:
            if args.command=='time-profile':frame=city_time_profile(conn,year=args.year)
            else:frame=zone_summary(conn,start_date=args.start,end_date=args.end,services=args.services,hours=args.hours,
                                    zone_ids=args.zones,weather_classes=args.weather)
            if args.output:
                args.output.parent.mkdir(parents=True,exist_ok=True);frame.to_csv(args.output,index=False)
                result={'output':str(args.output),'rows':len(frame)}
            else:print(frame.to_string(index=False));return
        print(json.dumps(result,default=str,indent=2))


if __name__=='__main__':main()
