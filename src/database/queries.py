"""Small parameterized query interface for B/C. The return values are pandas tables."""
from datetime import date, datetime
import pandas as pd
from psycopg import sql


class CoverageError(ValueError):
    """The requested source/service period has not been loaded."""


def _date(value):
    if isinstance(value,datetime):return value.date()
    return value if isinstance(value,date) else date.fromisoformat(str(value))


def _frame(cursor):
    rows=cursor.fetchall()
    frame=pd.DataFrame(rows,columns=[column.name for column in cursor.description])
    for column in frame:
        if column.endswith(('_count','_hours','_sum')) or column.startswith('avg_'):
            frame[column]=pd.to_numeric(frame[column])
    return frame


def available_data(conn):
    sources=conn.execute('''SELECT service_type,source_month,input_rows,valid_pickup_rows,
        raw_source_bytes,source_file FROM taxi.source_batch ORDER BY source_month,service_type''').fetchall()
    weather=conn.execute('''SELECT min(hour_start_utc) min_hour_utc,max(hour_start_utc) max_hour_utc,
        count(*) grid_hour_rows,count(DISTINCT weather_grid_id) grids FROM taxi.weather_hour''').fetchone()
    classes=[row['weather_class'] for row in conn.execute('SELECT DISTINCT weather_class FROM taxi.weather_hour ORDER BY 1')]
    city=conn.execute('SELECT * FROM taxi.city_summary_batch').fetchone()
    return {'zone_sources':sources,'weather':weather,'weather_classes':classes,'city_time_snapshot':city}


def _coverage(conn,start,end,services):
    rows=conn.execute('''SELECT service_type,source_month FROM taxi.source_batch
        WHERE source_month BETWEEN date_trunc('month',%s::date)::date AND date_trunc('month',%s::date)::date''',
        (start,end)).fetchall()
    pairs={(r['service_type'],r['source_month'].strftime('%Y-%m')) for r in rows}
    services=list(services) if services is not None else sorted({service for service,_ in pairs})
    if not services or set(services)-{'yellow','green'} or len(set(services))!=len(services):
        raise CoverageError('Choose distinct loaded Yellow/Green services; no source is loaded for this window')
    months=[str(p) for p in pd.period_range(start,end,freq='M')]
    missing=[f'{service}/{month}' for service in services for month in months if (service,month) not in pairs]
    if missing:raise CoverageError('Source months not loaded: '+', '.join(missing))
    return services


# All rollups use the same date, DST and location rules.
ZONE_HOUR_GRID = '''WITH coverage AS (
      SELECT s.source_file,s.service_type,g.hour_start_utc,
        g.hour_start_utc AT TIME ZONE 'America/New_York' local_hour,
        count(*) OVER(PARTITION BY s.source_file,g.hour_start_utc AT TIME ZONE 'America/New_York') local_occurrences
      FROM taxi.source_batch s
      CROSS JOIN LATERAL generate_series(s.period_start_utc,s.period_end_utc-interval '1 hour',interval '1 hour') g(hour_start_utc)
      WHERE s.service_type=ANY(%(services)s::text[])
        AND s.source_month BETWEEN date_trunc('month',%(start)s::date)::date AND date_trunc('month',%(end)s::date)::date
    ), hours AS (
      SELECT h.* FROM coverage h JOIN taxi.dim_calendar c ON c.date=h.local_hour::date
      WHERE h.local_occurrences=1 AND c.date BETWEEN %(start)s::date AND %(end)s::date
        AND extract(hour FROM h.local_hour)::integer=ANY(%(hours)s::integer[])
        AND (%(days)s::text[] IS NULL OR c.day_type=ANY(%(days)s::text[]))
        AND (%(weekdays)s::integer[] IS NULL OR c.weekday_number=ANY(%(weekdays)s::integer[]))
    )'''

ZONE_SELECTION = '''(NOT %(nyc)s OR z.is_nyc)
        AND (%(zones)s::integer[] IS NULL OR z.zone_id=ANY(%(zones)s::integer[]))
        AND (%(boroughs)s::text[] IS NULL OR z.borough=ANY(%(boroughs)s::text[]))'''

ZONE_HOUR_BASE = ZONE_HOUR_GRID + ''', base AS (
      SELECT z.zone_id,z.zone_name,z.borough,h.hour_start_utc,
        extract(hour FROM h.local_hour)::integer pickup_hour,
        f.trip_count,f.duration_trip_count,f.duration_minutes_sum,
        f.fare_trip_count,f.fare_amount_sum,f.total_amount_trip_count,f.total_amount_sum,
        w.hour_start_utc IS NOT NULL weather_observed,
        (%(classes)s::text[] IS NULL OR w.weather_class=ANY(%(classes)s::text[])) qualifies
      FROM hours h CROSS JOIN taxi.dim_zone z
      LEFT JOIN taxi.fact_zone_hour f ON f.source_file=h.source_file AND f.zone_id=z.zone_id AND f.hour_start_utc=h.hour_start_utc
      LEFT JOIN taxi.zone_weather_map m ON m.zone_id=z.zone_id
      LEFT JOIN taxi.weather_hour w ON w.weather_grid_id=m.weather_grid_id AND w.hour_start_utc=h.hour_start_utc
      WHERE ''' + ZONE_SELECTION + ')'

ZONE_HOUR_TOTALS = '''count(DISTINCT hour_start_utc) requested_hours,
        count(DISTINCT hour_start_utc) FILTER(WHERE weather_observed) weather_observed_hours,
        count(DISTINCT hour_start_utc) FILTER(WHERE qualifies) eligible_hours,
        coalesce(sum(trip_count) FILTER(WHERE qualifies),0)::bigint trip_count,
        coalesce(sum(duration_trip_count) FILTER(WHERE qualifies),0)::bigint duration_trip_count,
        coalesce(sum(duration_minutes_sum) FILTER(WHERE qualifies),0) duration_minutes_sum,
        coalesce(sum(fare_trip_count) FILTER(WHERE qualifies),0)::bigint fare_trip_count,
        coalesce(sum(fare_amount_sum) FILTER(WHERE qualifies),0) fare_amount_sum,
        coalesce(sum(total_amount_trip_count) FILTER(WHERE qualifies),0)::bigint total_amount_trip_count,
        coalesce(sum(total_amount_sum) FILTER(WHERE qualifies),0) total_amount_sum'''

ZONE_HOUR_RATES = '''trip_count::double precision/nullif(eligible_hours,0) avg_trips_per_hour,
      duration_minutes_sum/nullif(duration_trip_count,0) avg_trip_duration_minutes,
      fare_amount_sum/nullif(fare_trip_count,0) avg_base_fare,
      weather_observed_hours::double precision/nullif(requested_hours,0) weather_coverage_fraction'''


def zone_summary(conn,*,start_date,end_date,services=None,hours=None,zone_ids=None,
                 day_types=None,weather_classes=None,nyc_only=True,sort_by='trip_count',limit=262):
    """Return matched-condition zone totals and exposure-aware averages.

    Counts include all selected services. avg_trips_per_hour divides their combined
    trips by distinct real clock hours, not by vehicles or service-hour rows.
    Weather-qualified hours use observed weather, with availability reported separately.
    """
    start,end=_date(start_date),_date(end_date)
    if end<start:raise ValueError('end_date must be on or after start_date')
    services=_coverage(conn,start,end,services)
    hours=list(range(24)) if hours is None else list(hours)
    if not hours or any(type(h)!=int or not 0<=h<=23 for h in hours):raise ValueError('hours must be integers from 0 to 23')
    if zone_ids is not None and (not zone_ids or any(type(i)!=int for i in zone_ids)):raise ValueError('zone_ids must be a nonempty integer list')
    if day_types is not None and (not day_types or set(day_types)-{'Weekday','Weekend','Federal holiday'}):raise ValueError('Unknown day_type')
    if weather_classes is not None:
        known={r['weather_class'] for r in conn.execute('SELECT DISTINCT weather_class FROM taxi.weather_hour')}
        if not weather_classes or set(weather_classes)-known:raise CoverageError('Weather classes are absent or unknown; check available_data()')
    sorts={'trip_count','avg_trips_per_hour','fare_amount_sum','avg_base_fare','avg_trip_duration_minutes'}
    if sort_by not in sorts or type(limit)!=int or not 1<=limit<=10000:raise ValueError('Invalid sort or result limit')
    params={'start':start,'end':end,'services':services,'hours':hours,'zones':zone_ids,
            'days':day_types,'classes':weather_classes,'nyc':nyc_only,'limit':limit}
    params.update(weekdays=None, boroughs=None)
    statement = sql.SQL(
        ZONE_HOUR_BASE + ''', totals AS (
          SELECT zone_id,zone_name,borough,''' + ZONE_HOUR_TOTALS + '''
          FROM base GROUP BY zone_id,zone_name,borough
        ) SELECT *,''' + ZONE_HOUR_RATES + '''
        FROM totals WHERE eligible_hours>0
        ORDER BY {} DESC NULLS LAST,zone_id LIMIT %(limit)s'''
    ).format(sql.Identifier(sort_by))
    result=_frame(conn.execute(statement,params))
    if weather_classes is not None and result.empty:
        overlap=conn.execute('''SELECT count(*) n FROM taxi.weather_hour
          WHERE (hour_start_utc AT TIME ZONE 'America/New_York')::date BETWEEN %s AND %s''',(start,end)).fetchone()['n']
        if not overlap:raise CoverageError('Weather has not been loaded for the requested dates')
    result.attrs['scope']={'start_date':str(start),'end_date':str(end),'services':services,
                           'weather_classes':weather_classes,'nyc_only':nyc_only}
    return result


def dashboard_rollups(conn, *, start_date, end_date, services, hours, zone_ids,
                      day_types, weekdays, boroughs, weather_class, nyc_only):
    """Return zone, local-hour and combined totals from one selected zone-hour grid."""
    services = _coverage(conn, start_date, end_date, services)
    params = {
        "start": start_date, "end": end_date, "services": services, "hours": hours,
        "zones": zone_ids, "days": day_types, "weekdays": weekdays,
        "boroughs": boroughs, "classes": None if weather_class == "all" else [weather_class],
        "nyc": nyc_only,
    }
    query = ZONE_HOUR_BASE + ''', totals AS (
      SELECT CASE WHEN grouping(zone_id)=0 THEN 'zone'
                  WHEN grouping(pickup_hour)=0 THEN 'hour' ELSE 'summary' END AS level,
        zone_id,zone_name,borough,pickup_hour,
        count(*) FILTER (WHERE NOT weather_observed) missing_weather_cells,
        ''' + ZONE_HOUR_TOTALS + '''
      FROM base
      GROUP BY GROUPING SETS ((zone_id,zone_name,borough), (pickup_hour), ())
    ) SELECT *,''' + ZONE_HOUR_RATES + '''
      FROM totals ORDER BY level, pickup_hour, trip_count DESC, zone_id'''
    return _frame(conn.execute(query, params))


def time_rollups(conn, *, start_date, end_date, services, hours, zone_ids,
                 day_types, weekdays, boroughs, weather_class, nyc_only):
    """Return pickup and duration totals for each requested real clock hour."""
    services = _coverage(conn, start_date, end_date, services)
    params = {
        "start": start_date, "end": end_date, "services": services, "hours": hours,
        "zones": zone_ids, "days": day_types, "weekdays": weekdays,
        "boroughs": boroughs, "classes": None if weather_class == "all" else [weather_class],
        "nyc": nyc_only,
    }
    # Exposure depends on distinct weather grids, including the unmapped
    # bucket. Aggregate recorded facts separately from zero-trip clock hours.
    query = ZONE_HOUR_GRID + ''', selected_zones AS (
      SELECT z.zone_id, m.weather_grid_id
      FROM taxi.dim_zone z LEFT JOIN taxi.zone_weather_map m USING (zone_id)
      WHERE ''' + ZONE_SELECTION + '''
    ), grids AS (
      SELECT DISTINCT weather_grid_id FROM selected_zones
    ), exposure AS (
      SELECT h.hour_start_utc, h.local_hour,
        coalesce(bool_or(%(classes)s::text[] IS NULL OR
          w.weather_class=ANY(%(classes)s::text[])), false)::integer AS eligible_hours,
        bool_or(w.hour_start_utc IS NOT NULL)::integer AS weather_observed_hours,
        bool_and(w.hour_start_utc IS NOT NULL) AS weather_zone_hours_complete
      FROM (SELECT DISTINCT hour_start_utc, local_hour FROM hours) h
      CROSS JOIN grids g
      LEFT JOIN taxi.weather_hour w
        ON w.hour_start_utc=h.hour_start_utc AND w.weather_grid_id=g.weather_grid_id
      GROUP BY h.hour_start_utc, h.local_hour
    ), trips AS (
      SELECT h.hour_start_utc,
        sum(f.trip_count)::bigint AS trip_count,
        sum(f.duration_trip_count)::bigint AS duration_trip_count,
        sum(f.duration_minutes_sum) AS duration_minutes_sum
      FROM hours h JOIN taxi.fact_zone_hour f USING (source_file, hour_start_utc)
      JOIN selected_zones z USING (zone_id)
      LEFT JOIN taxi.weather_hour w
        ON w.hour_start_utc=h.hour_start_utc AND w.weather_grid_id=z.weather_grid_id
      WHERE %(classes)s::text[] IS NULL OR w.weather_class=ANY(%(classes)s::text[])
      GROUP BY h.hour_start_utc
    )
    SELECT local_hour::date AS pickup_date, extract(hour FROM local_hour)::integer AS pickup_hour,
      1 AS requested_hours, eligible_hours,
      coalesce(trip_count, 0) AS trip_count,
      coalesce(duration_trip_count, 0) AS duration_trip_count,
      coalesce(duration_minutes_sum, 0.0) AS duration_minutes_sum,
      weather_observed_hours, weather_zone_hours_complete
    FROM exposure LEFT JOIN trips USING (hour_start_utc)
    ORDER BY exposure.hour_start_utc'''
    return conn.execute(query, params).fetchall()


def city_time_profile(conn,*,year=2025):
    """Citywide time profile; has no zone, weather or fare dimension."""
    if type(year)!=int or year not in (2025,2026):raise ValueError('Choose 2025 or 2026')
    return _frame(conn.execute('''SELECT t.service_type,c.day_type,t.pickup_hour,
      sum(t.trip_count)::bigint trip_count,count(*) eligible_hours,
      sum(t.duration_trip_count)::bigint duration_trip_count,sum(t.duration_minutes_sum) duration_minutes_sum,
      sum(t.trip_count)::double precision/count(*) avg_trips_per_hour,
      sum(t.duration_minutes_sum)/nullif(sum(t.duration_trip_count),0) avg_trip_duration_minutes
      FROM taxi.city_time_hour t JOIN taxi.dim_calendar c USING(date_key)
      WHERE t.eligible_for_hourly_analysis AND c.year=%s
      GROUP BY t.service_type,c.day_type,t.pickup_hour ORDER BY 1,2,3''',(year,)))


def warehouse_check(conn):
    sources=conn.execute('''SELECT count(*) source_files,coalesce(sum(input_rows),0) input_rows,
      coalesce(sum(raw_source_bytes),0) raw_source_bytes,
      coalesce(sum(valid_pickup_rows),0) valid_pickup_rows,coalesce(sum(valid_duration_rows),0) valid_duration_rows
      FROM taxi.source_batch''').fetchone()
    facts=conn.execute('''SELECT count(*) fact_rows,coalesce(sum(trip_count),0) valid_pickup_rows,
      coalesce(sum(duration_trip_count),0) valid_duration_rows FROM taxi.fact_zone_hour''').fetchone()
    if sources['valid_pickup_rows']!=facts['valid_pickup_rows'] or sources['valid_duration_rows']!=facts['valid_duration_rows']:
        raise ValueError('Warehouse/source counts do not reconcile')
    result={'status':'PASS','sources':sources,'zone_hour':facts,
            'references':conn.execute('SELECT name,row_count FROM taxi.reference_version ORDER BY name').fetchall(),
            'weather':conn.execute('SELECT count(*) grid_hours FROM taxi.weather_hour').fetchone(),
            'city_time':conn.execute('SELECT count(*) rows FROM taxi.city_time_hour').fetchone(),
            'database_bytes':conn.execute('SELECT pg_database_size(current_database()) bytes').fetchone()['bytes']}
    return result
