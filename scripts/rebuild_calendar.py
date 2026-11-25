"""Rebuild the source calendar in temporary storage and normalize to the reviewed schema."""
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main():
    reviewed = pd.read_csv(ROOT/'data/reference/calendar.csv',keep_default_na=False)
    work = ROOT/'data/external'
    work.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=work) as temp:
        directory=Path(temp)/'NYC_Calendar_2025_2026'
        directory.mkdir()
        builder=directory/'build_calendar.py'
        shutil.copyfile(ROOT/'archive/calendar_source/build_calendar.py',builder)
        runpy.run_path(str(builder),run_name='__main__')
        table=pd.read_csv(directory/'calendar_daily_2025_2026.csv',keep_default_na=False)
        for col in ['federal_holiday_actual_name','federal_holiday_observed_name']:
            table[col]=table[col].replace('', 'No federal holiday')
        table['nycps_event_names']=table['nycps_event_names'].replace('', 'No scheduled event')
        table['day_type']='Weekday'
        table.loc[table.is_weekend.eq(1),'day_type']='Weekend'
        table.loc[table.is_federal_holiday_context.eq(1),'day_type']='Federal holiday'
        result=table[reviewed.columns]
        pd.testing.assert_frame_equal(reviewed,result)
        target=ROOT/'data/processed/calendar'
        target.mkdir(parents=True,exist_ok=True)
        result.to_csv(target/'calendar.csv',index=False,encoding='utf-8-sig')
    print('PASS: reconstructed all 730 rows and 32 columns of the reviewed calendar')


if __name__=='__main__':
    main()
