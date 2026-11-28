"""Scoped insight matching. Pure Python; no database/network or credential access."""
from copy import deepcopy
from datetime import date
from calendar import monthrange
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def select_hints(context,catalog,max_cards=2,allow_background=False):
    required={'service_type','zone_id','location_scope','year','months','weekdays','hours','nonholiday','weather_class'}
    if not isinstance(context,dict) or not required.issubset(context) or context.get('extra_filters'):return []
    if type(max_cards)!=int or max_cards<1:return []
    if type(context['year'])!=int or type(context['nonholiday'])!=bool:return []
    for key,low,high in [('months',1,12),('weekdays',1,7),('hours',0,23)]:
        v=context[key]
        if not isinstance(v,(list,tuple)) or not v or any(type(x)!=int or not low<=x<=high for x in v) or len(set(v))!=len(v):return []
    if context['service_type'] not in ('yellow','green'):return []
    if not context['months'] or not context['weekdays'] or not context['hours']:return []
    found=[]
    for card in catalog:
        if not card.get('published',False):continue
        t=card['trigger']
        if any(context[k]!=t[k] for k in ['service_type','zone_id','location_scope','year','nonholiday']):continue
        if context['weather_class'] not in t['weather_classes']:continue
        if t.get('required_views') and context.get('view') not in t['required_views']:continue
        if t.get('required_calendar_mode') and context.get('calendar_mode')!=t['required_calendar_mode']:continue
        if t.get('activation_hours') and not set(context['hours']).intersection(t['activation_hours']):continue
        if t.get('activation_months') and not set(context['months']).intersection(t['activation_months']):continue
        if t.get('valid_dates') and context.get('date') and context['date'] not in t['valid_dates']:continue
        partial=bool(context.get('date_specific',False) or context.get('date'))
        if context.get('date'):
            try:actual_date=date.fromisoformat(str(context['date']))
            except (ValueError,TypeError):continue
            if actual_date.year!=t['year'] or actual_date.month not in context['months'] or actual_date.isoweekday() not in context['weekdays']:continue
        start=context.get('start_date',context.get('date_start'))
        end=context.get('end_date',context.get('date_end'))
        if start is not None or end is not None:
            try:
                ds=date.fromisoformat(str(start));de=date.fromisoformat(str(end))
            except (ValueError,TypeError):continue
            if de<ds or ds.year!=t['year'] or de.year!=t['year']:continue
            first=date(t['year'],min(t['months']),1)
            last_month=max(t['months'])
            last=date(t['year'],last_month,monthrange(t['year'],last_month)[1])
            partial=partial or ds!=first or de!=last
        if t.get('exact_date'):
            if start is not None and (str(start)!=t['exact_date'] or str(end)!=t['exact_date']):continue
            if context.get('date')!=t['exact_date'] or set(context['hours'])!=set(t['hour_options'][0]):continue
            d=date.fromisoformat(t['exact_date'])
            if context['year']!=d.year or set(context['months'])!={d.month} or set(context['weekdays'])!={d.isoweekday()}:continue
            match='historical_case'
        elif (set(context['months'])==set(t['months'])
              and any(set(context['weekdays'])==set(d) for d in t['weekday_options'])
              and any(set(context['hours'])==set(h) for h in t['hour_options'])
              and not partial):
            match='exact'
        elif (allow_background and set(context['months']).issubset(t['months'])
              and any(set(context['weekdays']).issubset(d) for d in t['weekday_options'])
              and any(set(context['hours']).issubset(h) for h in t['hour_options'])):
            match='background'
        else:continue
        r=deepcopy(card);r['match_type']=match
        r['display_badge']=(('同口径的历史描述（范围见证据标签）' if match=='exact' else
                            '单次历史事件，不外推其他年份') if match!='background' else
                            f'较大范围历史背景：{card["scope_label"]}；不是当前筛选统计')
        found.append(r)
    found.sort(key=lambda c:({'exact':0,'historical_case':1,'background':2}[c['match_type']],-c.get('priority',0)))
    chosen=[];seen=set()
    for c in found:
        key=(c['family'],c['metric'])
        if key in seen:continue
        seen.add(key);chosen.append(c)
        if len(chosen)>=max_cards:break
    return chosen if max_cards>0 else []

def peak_tie_notice(rows,relative_gap_threshold=0.05,min_hours=14):
    import math
    valid=sorted((r for r in rows if isinstance(r.get('pickup_rate'),(float,int))
                  and math.isfinite(r['pickup_rate']) and r['pickup_rate']>=0 and r['hours']>=min_hours),
                  key=lambda r:r['pickup_rate'],reverse=True)
    if len(valid)<2 or valid[1]['pickup_rate']==0:return None
    gap=valid[0]['pickup_rate']/valid[1]['pickup_rate']-1
    if gap>=relative_gap_threshold:return None
    return {'id':'Q-NEAR-TIE','hours':[valid[0]['hour'],valid[1]['hour']],
            'gap_pct':gap*100,'text':f'前两名的平均接客记录只差 {gap*100:.1f}%；请查看相邻小时，勿把细小排名差理解为明确高峰变化。',
            'note':'5%是展示阈值，不是显著性检验。'}



def load_catalog(path=None):
    """Load a reviewed UTF-8 registry; future B/C cards may be added with the same schema."""
    path=Path(path) if path else ROOT/'data/reference/insight_catalog.json'
    cards=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(cards,list):raise ValueError('Catalog must be a list')
    ids=set()
    for c in cards:
        if not isinstance(c,dict):raise ValueError('Each catalog card must be an object')
        required={'id','family','metric','title_cn','text_cn','scope_label','trigger','published'}
        if not required.issubset(c):raise ValueError('Card is missing required fields')
        if c['id'] in ids:raise ValueError('Duplicate insight id')
        ids.add(c['id'])
        if type(c['published'])!=bool:raise ValueError('published must be boolean')
        t=c['trigger']
        if not {'service_type','zone_id','location_scope','year','months','weekday_options','hour_options','nonholiday','weather_classes'}.issubset(t):
            raise ValueError('Incomplete trigger')
        if t['service_type'] not in ('yellow','green') or type(t['year'])!=int or type(t['nonholiday'])!=bool:
            raise ValueError('Invalid trigger type')
        if t['location_scope'] not in ('source_all_pickups','nyc_only','single_zone'):raise ValueError('Unknown location scope')
        if t['zone_id'] is not None and type(t['zone_id'])!=int:raise ValueError('zone_id must be an integer or null')
        if t['zone_id'] is not None and t['location_scope']!='single_zone':raise ValueError('Named zone requires single_zone scope')
        if not t['weekday_options'] or not t['hour_options']:raise ValueError('Empty trigger options')
        for values,low,high in [(t['months'],1,12),*[(x,1,7) for x in t['weekday_options']],*[(x,0,23) for x in t['hour_options']]]:
            if not values or any(type(v)!=int or not low<=v<=high for v in values) or len(set(values))!=len(values):raise ValueError('Invalid trigger values')
        if not t['weather_classes'] or set(t['weather_classes'])-{'all','dry','rain','other_precipitation'}:raise ValueError('Unknown weather class')
    def inspect(value):
        if isinstance(value,str) and '\ufffd' in value:raise ValueError('Damaged Unicode replacement character in catalog')
        if isinstance(value,float) and not math.isfinite(value):raise ValueError('Non-finite catalog number')
        if isinstance(value,dict):
            for v in value.values():inspect(v)
        elif isinstance(value,list):
            for v in value:inspect(v)
    inspect(cards)
    return cards

