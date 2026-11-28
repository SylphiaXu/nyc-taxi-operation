"""Check B's delivery files, then optionally B's own PostgreSQL. Never print credentials."""
import argparse
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.handoff.checks import validate_assets,read_csv,compare_zone_result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',action='store_true',help='Also connect to the locally configured database')
    p.add_argument('--output',type=Path,default=ROOT/'outputs/handoff/B_acceptance.json')
    args=p.parse_args()
    result=validate_assets()
    if args.database:
        # Imported only for this explicit mode; the default path never reads .env.
        from src.database.connection import connect
        from src.database.queries import warehouse_check,available_data,zone_summary
        manifest=json.loads((ROOT/'data/manifests/b_handoff.json').read_text(encoding='utf-8'))
        case=json.loads((ROOT/'data/sample/handoff/case_manifest.json').read_text(encoding='utf-8'))
        expected=manifest['expected_warehouse']
        with connect(autocommit=True) as db:
            check=warehouse_check(db)
            for key in ['source_files','input_rows','raw_source_bytes','valid_pickup_rows','valid_duration_rows']:
                if int(check['sources'][key])!=expected[key]:
                    raise ValueError('Loaded source scope differs from the reviewed handoff: '+key)
            if int(check['zone_hour']['fact_rows'])!=expected['fact_rows']:raise ValueError('Unexpected fact row count')
            if int(check['weather']['grid_hours'])!=expected['weather_grid_hours']:raise ValueError('Unexpected weather scope')
            actual=zone_summary(db,**case['kwargs'])
            compared=compare_zone_result(actual.to_dict('records'),read_csv(ROOT/case['expected_csv']))
            availability=available_data(db)
        result.update(mode='local_database',database_checked=True,warehouse_status=check['status'],
                      sample_query=compared,weather_classes=availability['weather_classes'])
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    print('Saved '+str(args.output.relative_to(ROOT) if args.output.is_relative_to(ROOT) else args.output))

if __name__=='__main__':main()

