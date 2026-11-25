"""Build the 2025-2026 NYC calendar dimension from reviewed official dates.
Run: python build_calendar.py
Dependencies: pandas, openpyxl, tzdata (on Windows).
The source seed files are shipped beside this script for audit and reproducibility.
"""
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import json, hashlib, zipfile
import pandas as pd
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent
OUT = ROOT if ROOT.name == 'NYC_Calendar_2025_2026' else ROOT / 'NYC_Calendar_2025_2026'
OUT.mkdir(exist_ok=True)
NY = ZoneInfo('America/New_York')
CHECKED = '2026-11-23'
SOURCES = {
 'OPM': 'https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/',
 'NYCPS_2024_25': 'https://pwsblobprd.schools.nyc/prd-pws/docs/default-source/default-document-library/school-year-2024-25-calendar-updated.pdf',
 'NYCPS_2025_26': 'https://www.schools.nyc.gov/calendar/2025-2026-school-year-calendar',
 'NYCPS_2026_27': 'https://www.schools.nyc.gov/calendar/2026-2027-school-year-calendar',
 'NIST_DST': 'https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst',
}

def nth_weekday(y, m, dow, n):
    d = date(y, m, 1)
    return d + timedelta(days=(dow-d.weekday()) % 7 + 7*(n-1))

def last_weekday(y, m, dow):
    d = date(y, m+1, 1)-timedelta(days=1)
    return d-timedelta(days=(d.weekday()-dow) % 7)

def federal_dates(y):
    return [
      ('new_year', "New Year's Day", date(y,1,1)),
      ('mlk', 'Martin Luther King Jr. Day', nth_weekday(y,1,0,3)),
      ('washington', "Washington's Birthday", nth_weekday(y,2,0,3)),
      ('memorial', 'Memorial Day', last_weekday(y,5,0)),
      ('juneteenth', 'Juneteenth', date(y,6,19)),
      ('independence', 'Independence Day', date(y,7,4)),
      ('labor', 'Labor Day', nth_weekday(y,9,0,1)),
      ('columbus', 'Columbus Day', nth_weekday(y,10,0,2)),
      ('veterans', 'Veterans Day', date(y,11,11)),
      ('thanksgiving', 'Thanksgiving Day', nth_weekday(y,11,3,4)),
      ('christmas', 'Christmas Day', date(y,12,25)),
    ]

federal=[]
for y in range(2024,2028):  # adjacent years make holiday-eve/next-day flags correct at boundaries
    for code,name,d in federal_dates(y):
        obs = d + timedelta(days=-1 if d.weekday()==5 else 1 if d.weekday()==6 else 0)
        federal.append(dict(holiday_year=y,holiday_code=code,holiday_name=name,
                           actual_date=d.isoformat(),observed_date=obs.isoformat(),
                           observed_shift_days=(obs-d).days,source_id='OPM',source_url=SOURCES['OPM']))
fed = pd.DataFrame(federal)
# OPM observed schedule checked independently against the retrieved official tables.
verified_observed={
 2025:['2025-01-01','2025-01-20','2025-02-17','2025-05-26','2025-06-19','2025-07-04','2025-09-01','2025-10-13','2025-11-11','2025-11-27','2025-12-25'],
 2026:['2026-01-01','2026-01-19','2026-02-16','2026-05-25','2026-06-19','2026-07-03','2026-09-07','2026-10-12','2026-11-11','2026-11-26','2026-12-25']}
for y,expected in verified_observed.items():
    assert fed.loc[fed.holiday_year.eq(y),'observed_date'].tolist()==expected

# Only scheduled whole-day, broad calendar changes are included. No claim of full daily attendance.
# kind: closed / no_attendance_all / no_attendance_partial / remote_all / first_day / last_day
school_seed=[
 ('2024-12-23','2025-01-01','Winter recess','closed','2024_25'),
 ('2025-01-20','2025-01-20','MLK Day','closed','2024_25'),
 ('2025-01-27','2025-01-27','High-school professional development','no_attendance_partial','2024_25'),
 ('2025-01-29','2025-01-29','Lunar New Year','closed','2024_25'),
 ('2025-02-17','2025-02-21','Midwinter recess','closed','2024_25'),
 ('2025-03-31','2025-03-31','Eid al-Fitr','closed','2024_25'),
 ('2025-04-14','2025-04-18','Spring recess','closed','2024_25'),
 ('2025-05-26','2025-05-26','Memorial Day','closed','2024_25'),
 ('2025-06-05','2025-06-05','Eid al-Adha / Anniversary Day','closed','2024_25'),
 ('2025-06-06','2025-06-06','Clerical day for specified schools','no_attendance_partial','2024_25'),
 ('2025-06-19','2025-06-19','Juneteenth','closed','2024_25'),
 ('2025-06-26','2025-06-26','Last day of school','last_day','2024_25'),
 ('2025-09-04','2025-09-04','First day of school','first_day','2025_26'),
 ('2025-09-23','2025-09-24','Rosh Hashanah','closed','2025_26'),
 ('2025-10-02','2025-10-02','Yom Kippur','closed','2025_26'),
 ('2025-10-13','2025-10-13','Italian Heritage / Indigenous Peoples Day','closed','2025_26'),
 ('2025-10-20','2025-10-20','Diwali','closed','2025_26'),
 ('2025-11-04','2025-11-04','Election Day','no_attendance_all','2025_26'),
 ('2025-11-11','2025-11-11','Veterans Day','closed','2025_26'),
 ('2025-11-27','2025-11-28','Thanksgiving recess','closed','2025_26'),
 ('2025-12-24','2026-01-02','Winter recess','closed','2025_26'),
 ('2026-01-19','2026-01-19','MLK Day','closed','2025_26'),
 ('2026-01-26','2026-01-26','High-school professional development','no_attendance_partial','2025_26'),
 ('2026-02-16','2026-02-20','Midwinter recess','closed','2025_26'),
 ('2026-03-20','2026-03-20','Eid al-Fitr','closed','2025_26'),
 ('2026-04-02','2026-04-10','Spring recess','closed','2025_26'),
 ('2026-05-25','2026-05-25','Memorial Day','closed','2025_26'),
 ('2026-05-27','2026-05-27','Eid al-Adha','closed','2025_26'),
 ('2026-06-04','2026-06-04','All-student professional development','no_attendance_all','2025_26'),
 ('2026-06-05','2026-06-05','Clerical day for specified schools','no_attendance_partial','2025_26'),
 ('2026-06-19','2026-06-19','Juneteenth','closed','2025_26'),
 ('2026-06-26','2026-06-26','Last day of school','last_day','2025_26'),
 ('2026-09-10','2026-09-10','First day of school','first_day','2026_27'),
 ('2026-09-21','2026-09-21','Yom Kippur','closed','2026_27'),
 ('2026-10-12','2026-10-12','Italian Heritage / Indigenous Peoples Day','closed','2026_27'),
 ('2026-11-03','2026-11-03','Election Day remote instruction','remote_all','2026_27'),
 ('2026-11-11','2026-11-11','Veterans Day','closed','2026_27'),
 ('2026-11-26','2026-11-27','Thanksgiving recess','closed','2026_27'),
 ('2026-12-24','2027-01-01','Winter recess','closed','2026_27'),
]
school = pd.DataFrame([dict(start_date=a,end_date=b,event_name=n,event_kind=k,
             school_year=y.replace('_','-'),source_id='NYCPS_'+y,source_url=SOURCES['NYCPS_'+y])
             for a,b,n,k,y in school_seed])
terms=[(date(2024,9,5),date(2025,6,26),'2024-25'),
       (date(2025,9,4),date(2026,6,26),'2025-26'),
       (date(2026,9,10),date(2027,6,28),'2026-27')]

actual={date.fromisoformat(r['actual_date']):r['holiday_name'] for r in federal}
observed={date.fromisoformat(r['observed_date']):r['holiday_name'] for r in federal}
allholiday=set(actual)|set(observed)
rows=[]
for stamp in pd.date_range('2025-01-01','2026-12-31',freq='D'):
    d=stamp.date(); nxt=d+timedelta(days=1)
    start=datetime.combine(d,datetime.min.time(),NY)
    finish=datetime.combine(nxt,datetime.min.time(),NY)
    elapsed=int((finish.astimezone(timezone.utc)-start.astimezone(timezone.utc)).total_seconds()/3600)
    ev=school[(school.start_date<=d.isoformat()) & (school.end_date>=d.isoformat())]
    kinds=set(ev.event_kind)
    term=next((label for a,b,label in terms if a<=d<=b),'between_school_years')
    no_attendance=bool(kinds & {'closed','no_attendance_all'})
    if 'remote_all' in kinds: status='remote_instruction'
    elif 'closed' in kinds: status='scheduled_closure_or_recess'
    elif 'no_attendance_all' in kinds: status='no_attendance_all'
    elif d.weekday()>=5: status='weekend'
    elif term=='between_school_years': status='between_regular_school_years'
    elif 'no_attendance_partial' in kinds: status='partial_school_no_attendance'
    else: status='term_weekday_other'  # not a certified school-open flag
    iso=d.isocalendar()
    days_prev=min((d-x).days for x in allholiday if x<=d)
    days_next=min((x-d).days for x in allholiday if x>=d)
    rows.append(dict(date=d.isoformat(),date_key=int(d.strftime('%Y%m%d')),year=d.year,
      quarter=(d.month-1)//3+1,month=d.month,month_name=d.strftime('%B'),day_of_month=d.day,
      day_of_year=d.timetuple().tm_yday,iso_year=iso.year,iso_week=iso.week,
      weekday_number=d.isoweekday(),weekday_name=d.strftime('%A'),is_weekend=int(d.weekday()>=5),
      is_federal_holiday_actual=int(d in actual),federal_holiday_actual_name=actual.get(d,''),
      is_federal_holiday_observed=int(d in observed),federal_holiday_observed_name=observed.get(d,''),
      is_federal_holiday_context=int(d in allholiday),
      is_weekday_non_federal_observed=int(d.weekday()<5 and d not in observed),
      is_day_before_federal_holiday=int(nxt in allholiday),
      is_day_after_federal_holiday=int(d-timedelta(days=1) in allholiday),
      days_to_next_federal_holiday=days_next,days_since_previous_federal_holiday=days_prev,
      nycps_school_year=term,nycps_event_names=' | '.join(ev.event_name),
      is_nycps_scheduled_closed=int('closed' in kinds),
      is_nycps_no_attendance_all=int(no_attendance),
      is_nycps_no_attendance_partial=int('no_attendance_partial' in kinds),
      is_nycps_remote_instruction=int('remote_all' in kinds),
      is_nycps_between_regular_years=int(term=='between_school_years'),
      is_nycps_first_day=int('first_day' in kinds),is_nycps_last_day=int('last_day' in kinds),
      nycps_calendar_status=status,local_day_hours=elapsed,is_dst_transition_day=int(elapsed!=24),
      calendar_timezone='America/New_York'))
daily=pd.DataFrame(rows)

hours=[]
begin=datetime(2025,1,1,tzinfo=NY).astimezone(timezone.utc)
end=datetime(2027,1,1,tzinfo=NY).astimezone(timezone.utc)
utc=begin
while utc<end:
    local=utc.astimezone(NY)
    hours.append(dict(hour_start_utc=utc.strftime('%Y-%m-%dT%H:%M:%SZ'),
      hour_start_local=local.isoformat(timespec='seconds'),
      local_hour_label=local.strftime('%Y-%m-%d %H:00:00'),date=local.date().isoformat(),
      pickup_hour=local.hour,utc_offset_minutes=int(local.utcoffset().total_seconds()/60),
      is_dst=int(bool(local.dst())),dst_fold=local.fold))
    utc+=timedelta(hours=1)
hourly=pd.DataFrame(hours)
hourly['is_ambiguous_local_hour']=hourly.local_hour_label.duplicated(keep=False).astype(int)
hourly=hourly.merge(daily[['date','weekday_number','weekday_name','month','year','is_weekend',
 'is_federal_holiday_actual','is_federal_holiday_observed','is_federal_holiday_context',
 'is_nycps_no_attendance_all','is_nycps_remote_instruction','local_day_hours']],on='date',validate='many_to_one')

descriptions={
 'date':'纽约当地日期；与上车当地日期关联。Daily join key: New York local date.',
 'date_key':'YYYYMMDD 整数日期键。',
 'weekday_number':'ISO 星期序号：周一1，周日7。',
 'iso_year':'ISO周年份；年初/年末可能不同于自然年。',
 'iso_week':'ISO周编号，与iso_year一起使用。',
 'is_weekend':'周六或周日为1；不等于节假日。',
 'is_federal_holiday_actual':'11个常规联邦节日的实际日历日期标记；不含一次性行政放假。',
 'is_federal_holiday_observed':'OPM常规联邦节日补休/实际观察日；并非全体纽约企业休假。',
 'is_federal_holiday_context':'实际节日当天或联邦观察日为1。',
 'is_weekday_non_federal_observed':'周一至周五且非联邦观察日；不代表所有机构实际工作日。',
 'is_day_before_federal_holiday':'次日是实际节日或观察日；可与节日标记同时为1。',
 'is_day_after_federal_holiday':'前一天是实际节日或观察日；可与节日标记同时为1。',
 'days_to_next_federal_holiday':'距下一个实际节日或观察日的自然日数；当天为0。',
 'days_since_previous_federal_holiday':'距上一个实际节日或观察日的自然日数；当天为0。',
 'nycps_school_year':'所在常规公校学年区间；暑期间隔标为between_school_years。',
 'nycps_event_names':'NYCPS官方校历中选取的全日休假/教学变动及开学结课事件；非全部活动。',
 'is_nycps_scheduled_closed':'处于官方学校关闭或recess区间；区间可包含周末。',
 'is_nycps_no_attendance_all':'官方全体学生不出勤/假期区间；不包含远程正常授课。',
 'is_nycps_no_attendance_partial':'部分类型学校全日不出勤；不涵盖家长会提前放学。',
 'is_nycps_remote_instruction':'明确安排全体远程教学；2026-11-03不是学校假日。',
 'is_nycps_between_regular_years':'前一学年结束到下一学年开始之间；不代表无暑校。',
 'nycps_calendar_status':'主要校历类别；term_weekday_other不保证全体正常到校。',
 'local_day_hours':'真实当地日长度，23/24/25；不能把所有日期都当成24小时。',
 'is_dst_transition_day':'夏令时切换导致当地日不等于24小时。',
 'hour_start_utc':'唯一真实小时键；UTC时间字符串，适合已正确转换的天气/行程。',
 'hour_start_local':'含UTC偏移的纽约当地时间，唯一。',
 'local_hour_label':'无偏移当地小时，秋季会重复；禁止直接无验证地关联全部小时表。',
 'pickup_hour':'纽约当地小时0至23；只提供时间特征，不预设高峰。',
 'utc_offset_minutes':'纽约当地相对UTC的分钟偏移，-300/-240。',
 'is_dst':'该真实小时是否处于夏令时。',
 'dst_fold':'重复小时第一次为0、第二次为1；不是从原始出租车时间自动识别。',
 'is_ambiguous_local_hour':'秋季重复的当地01时，两次都为1。',
 'calendar_timezone':'所有当地日期/小时特征采用America/New_York。',
 'federal_holiday_actual_name':'实际节日名称；非节日为空字符串。',
 'federal_holiday_observed_name':'OPM观察日节日名称；非观察日为空字符串。',
 'is_nycps_first_day':'常规学年开学日。','is_nycps_last_day':'常规学年最后一天。',
 'year':'自然年份。','quarter':'自然季度1至4。','month':'自然月份1至12。',
 'month_name':'英文月份名。','day_of_month':'月内日期1至31。',
 'day_of_year':'年内日期序号。','weekday_name':'英文星期名。',
}
dictionary=pd.DataFrame([dict(table=t,column=c,dtype=str(df[c].dtype),description=descriptions[c])
  for t,df in [('calendar_daily',daily),('calendar_hourly',hourly)] for c in df.columns])
sources=pd.DataFrame([dict(source_id=k,url=v,reviewed_on=CHECKED,
 scope='2025-2026 standard federal holidays' if k=='OPM' else 'NYC public-school scheduled calendar' if k.startswith('NYCPS') else 'DST rules; timezone calculations use IANA America/New_York')
 for k,v in SOURCES.items()])

# Meaningful checks: complete dates, join uniqueness, independent holidays and DST transitions.
assert len(daily)==730 and daily.date.is_unique and daily.date_key.is_unique
assert daily.groupby('year').size().to_dict()=={2025:365,2026:365}
assert daily.is_federal_holiday_actual.sum()==22 and daily.is_federal_holiday_observed.sum()==22
assert len(hourly)==17520 and hourly.hour_start_utc.is_unique and hourly.hour_start_local.is_unique
assert hourly.groupby('date').size().to_dict()==daily.set_index('date').local_day_hours.to_dict()
dst=daily[daily.local_day_hours.ne(24)][['date','local_day_hours']].to_dict('records')
assert dst==[{'date':'2025-03-09','local_day_hours':23},{'date':'2025-11-02','local_day_hours':25},
             {'date':'2026-03-08','local_day_hours':23},{'date':'2026-11-01','local_day_hours':25}]
assert hourly.is_ambiguous_local_hour.sum()==4
assert not hourly.local_hour_label.isin(['2025-03-09 02:00:00','2026-03-08 02:00:00']).any()
assert daily.set_index('date').loc['2026-07-03','is_federal_holiday_observed']==1
assert daily.set_index('date').loc['2026-07-04','is_federal_holiday_actual']==1
assert daily.set_index('date').loc['2026-11-03','is_nycps_remote_instruction']==1
assert daily.set_index('date').loc['2026-11-03','is_nycps_no_attendance_all']==0
assert daily.set_index('date').loc['2025-11-04','is_nycps_no_attendance_all']==1
assert daily.set_index('date').loc['2026-12-31','is_day_before_federal_holiday']==1

tables={'calendar_daily_2025_2026.csv':daily,'calendar_hourly_2025_2026.csv':hourly,
 'federal_holidays_2025_2026.csv':fed[fed.holiday_year.isin([2025,2026])],
 'nycps_calendar_events.csv':school,'data_dictionary.csv':dictionary,'sources.csv':sources}
for filename,df in tables.items(): df.to_csv(OUT/filename,index=False,encoding='utf-8-sig')
qa=dict(status='PASS',generated_on=CHECKED,date_range=['2025-01-01','2026-12-31'],
 daily_rows=len(daily),hourly_rows=len(hourly),federal_actual_dates=22,federal_observed_dates=22,
 calendar_missing_dates=0,duplicate_daily_keys=0,duplicate_utc_hour_keys=0,
 ambiguous_real_hours=4,dst_days=dst,school_event_intervals=len(school),
 checks=['Complete 730-day span','365 rows in each year','OPM 2025/2026 observed dates match independently reviewed schedule',
 'UTC/offset-local hour keys unique','Hourly counts match 23/24/25-hour local days',
 'Spring nonexistent hours absent','Fall repeated hours explicitly flagged','2026 Independence Day actual/observed separated',
 '2026 Election Day remote instruction not treated as holiday','2025 Election Day all-student absence retained',
 'Next-year holiday eve handled'],
 exclusions=['No taxi trip rows cleaned or joined in this delivery','No weather observations modified',
 'Not a complete NYC legal, religious, banking or private-school calendar',
 'No parent-teacher early dismissal, Regents attendance, emergency/weather closures or one-off federal executive closures',
 'Summer interval is not a claim that summer programs do not run'])
(OUT/'quality_report.json').write_text(json.dumps(qa,indent=2,ensure_ascii=False),encoding='utf-8')

readme='''# NYC 时间分析日历 / Calendar dimension

覆盖纽约当地日期 2025-01-01 至 2026-12-31。每日730行；真实小时17,520行。
这是整理后的日历维表，不是已清洗完成的出租车行程数据。

## 先使用什么
- calendar_daily_2025_2026.csv：日历主表，按上车的纽约当地日期关联。
- NYC_Calendar_2025_2026.xlsx：便于人工查看，包括日表、小时表、节日、校历事件、字段说明、来源和QA。
- calendar_hourly_2025_2026.csv：需要时区/夏令时处理时使用，唯一键hour_start_utc。
- build_calendar.py：重建全部文件的可运行代码。pip install pandas openpyxl tzdata 后运行。
- join_calendar_example.py：把日历关联到已经统一时间字段的行程表；不修改原始行程文件。

## 字段与使用口径
1. 联邦节日“实际当天”和OPM观察日/补休日分列。例如2026-07-04为独立日实际日期，07-03为观察日。
2. 联邦日历仅代表11个常规节日，不等于所有纽约企业、州/市政府、银行的完整休假安排。不含一次性行政放假。2025 Inauguration Day主要限华盛顿地区，未作为纽约额外节日。
3. NYCPS公校校历独立保留，不能将公校停课当成所有人休假。2026-11-03明确为远程教学，不标成假期；2025-11-04为全体学生不出勤。
4. 校历选取明确全日变动和常规学年边界；不涵盖家长会提前放学、Regents考试导致的个别出勤安排或临时天气事件。term_weekday_other不等于认证正常到校日。
5. 暑期间隔仅由前后常规学年边界推导，不排除暑校或Summer Rising。
6. 周末、实际节日、观察日、学校假期是可重叠标签，不能假设互斥。节日前后标记以联邦实际日期和观察日的并集生成。
7. 未强制定义“高峰”“长周末”或“普通工作日”；应由研究口径决定。is_weekday_non_federal_observed只表示周一到周五且不是常规联邦观察日。

## 如何关联
对已有统一后的pickup_datetime，先确认是纽约当地时间。提取YYYY-MM-DD，与日表date做many-to-one左关联。示例脚本保留原行数并验证日期匹配；不在日历范围的记录单独标记。
日表date唯一，所以不会因为夏令时重复小时把行程放大。不要用UTC日期直接代替纽约当地日期。

小时表包含真实UTC小时和带偏移当地小时。秋季01时重复两次，local_hour_label不是唯一键。
如果出租车原始时间没有偏移，不能从这张表凭空推断属于第一次还是第二次01时；不要直接按无偏移当地小时关联小时表。
应与天气负责人约定：可靠恢复UTC，或将无法区分的重复小时隔离并报告；春季不存在的02时也应标记。日历本身不替你解决原始上下车时间的歧义。
时长如跨夏令时边界，应基于已正确恢复的真实时间计算；本次日历交付不计算任何真实行程时长。

## 可立即研究的问题
- 工作日/周末的行程量高峰与车费贡献高峰是否错位？
- 节日前一天晚上、节日当天和节后一天的活动时段是否改变？
- 公校假期与非假期，在相同星期、月份和区域下的行程模式是否不同？
按相同服务、区域和可比时段比较，展示有效天数/小时数。日历完整不代表出租车源数据覆盖完整；只分析实际有源文件的日期，验证零行程与缺失数据的区别。

## 核对与来源
详见sources.csv、data_dictionary.csv、quality_report.json。官方来源核对日期：2026-11-23。
OPM联邦节日；NYC Public Schools 2024-25、2025-26、2026-27校历；NIST夏令时规则。
已验证730天连续、主键唯一、22个实际节日/22个观察日、四个23/25小时日期，以及2026补休日和远程教学例外。
数据为官方日期事实的标准化整理，保留原来源链接；分析标签和时间特征为项目衍生字段。未来官方校历变动需重新核对。
'''
(OUT/'README_使用说明.md').write_text(readme,encoding='utf-8')

join_code='''"""Attach the daily calendar to a standardized trip DataFrame. No trip cleaning claimed."""
from pathlib import Path
import pandas as pd

def attach_calendar(trips, pickup_column="pickup_datetime", calendar_path=None):
    calendar_path = calendar_path or Path(__file__).parent / "calendar_daily_2025_2026.csv"
    cal = pd.read_csv(calendar_path, dtype={"date": "string"}, keep_default_na=False)
    result = trips.copy()
    stamp = pd.to_datetime(result[pickup_column], errors="coerce")
    # Naive values MUST already represent New York local time.
    # For timezone-aware data, convert to New York before extracting the date.
    if stamp.dt.tz is not None:
        stamp = stamp.dt.tz_convert("America/New_York")
    result["date"] = stamp.dt.strftime("%Y-%m-%d").astype("string")
    if set(cal.columns) & (set(result.columns)-{"date"}):
        raise ValueError("Calendar columns already exist. Remove or rename them explicitly before joining.")
    count = len(result)
    result = result.merge(cal, on="date", how="left", validate="many_to_one", indicator="calendar_match")
    assert len(result) == count
    result["calendar_date_matched"] = result.pop("calendar_match").eq("both").astype("int8")
    return result
'''
(OUT/'join_calendar_example.py').write_text(join_code,encoding='utf-8')

workbook=OUT/'NYC_Calendar_2025_2026.xlsx'
guide=pd.DataFrame([
 ('范围','2025-01-01 至 2026-12-31；纽约当地日期'),('用途','按上车当地日期连接calendar_daily'),
 ('完成状态','已完成日历维表整理与验证；未处理出租车行程'),
 ('重要区别','实际节日 ≠ 联邦观察日 ≠ NYC公校假期'),
 ('小时表','hour_start_utc唯一；local_hour_label秋季重复，不能直接关联'),
 ('来源','见sources；核对于2026-11-23'),('详细说明','完整说明、代码和QA见压缩包README')],columns=['项目','说明'])
with pd.ExcelWriter(workbook,engine='openpyxl') as writer:
    for name,df in [('START_HERE',guide),('calendar_daily',daily),('federal_holidays',tables['federal_holidays_2025_2026.csv']),
      ('nycps_events',school),('calendar_hourly',hourly),('dictionary',dictionary),('sources',sources),
      ('QA',pd.DataFrame([(k,json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v) for k,v in qa.items()],columns=['check','result']))]:
        df.to_excel(writer,sheet_name=name,index=False)
    for ws in writer.book.worksheets:
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]:
            cell.fill=PatternFill('solid',fgColor='143C50');cell.font=Font(color='FFFFFF',bold=True)
            cell.alignment=Alignment(vertical='center',wrap_text=True)
        ws.row_dimensions[1].height=32
        for col in ws.columns:
            sample=[len(str(c.value or '')) for c in list(col)[:100]]
            ws.column_dimensions[get_column_letter(col[0].column)].width=min(65,max(15,max(sample)+2))
        if ws.title in ('dictionary','START_HERE','QA'):
            for row in ws.iter_rows(min_row=2):
                for c in row: c.alignment=Alignment(vertical='top',wrap_text=True)
                ws.row_dimensions[row[0].row].height=40

# Keep rebuilding code beside its generated data inside the delivery package.
(OUT/'build_calendar.py').write_text(Path(__file__).read_text(encoding='utf-8'),encoding='utf-8')
(OUT/'requirements.txt').write_text('pandas>=2.2\nopenpyxl>=3.1\ntzdata\n',encoding='utf-8')
manifest={p.name:{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
          for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='manifest.json'}
(OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
package=OUT.parent/'NYC_Calendar_2025_2026_Cleaned.zip'
with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(OUT.iterdir()):
        if p.is_file(): z.write(p,arcname=OUT.name+'/'+p.name)
print(json.dumps({'daily_rows':len(daily),'hourly_rows':len(hourly),'qa':'PASS',
 'package':str(package),'package_bytes':package.stat().st_size,'files':len(manifest)+1},indent=2))
