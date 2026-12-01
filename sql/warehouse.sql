-- A's warehouse. Kept in its own schema; no existing public tables are modified.
CREATE SCHEMA IF NOT EXISTS taxi;
CREATE TABLE IF NOT EXISTS taxi.schema_version (
    version integer PRIMARY KEY, installed_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO taxi.schema_version(version) VALUES (1) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS taxi.dim_calendar (
    date_key integer PRIMARY KEY, date date NOT NULL UNIQUE,
    year integer NOT NULL, quarter integer NOT NULL, month integer NOT NULL,
    month_name text NOT NULL, day_of_month integer NOT NULL,
    iso_year integer NOT NULL, iso_week integer NOT NULL,
    weekday_number integer NOT NULL CHECK (weekday_number BETWEEN 1 AND 7),
    weekday_name text NOT NULL, is_weekend boolean NOT NULL, day_type text NOT NULL,
    is_federal_holiday_actual boolean NOT NULL, federal_holiday_actual_name text NOT NULL,
    is_federal_holiday_observed boolean NOT NULL, federal_holiday_observed_name text NOT NULL,
    is_federal_holiday_context boolean NOT NULL,
    is_day_before_federal_holiday boolean NOT NULL, is_day_after_federal_holiday boolean NOT NULL,
    nycps_school_year text NOT NULL, nycps_event_names text NOT NULL, nycps_calendar_status text NOT NULL,
    is_nycps_no_attendance_all boolean NOT NULL, is_nycps_no_attendance_partial boolean NOT NULL,
    is_nycps_remote_instruction boolean NOT NULL, is_nycps_between_regular_years boolean NOT NULL,
    is_nycps_first_day boolean NOT NULL, is_nycps_last_day boolean NOT NULL,
    local_day_hours integer NOT NULL CHECK (local_day_hours IN (23,24,25)),
    is_dst_transition_day boolean NOT NULL, calendar_timezone text NOT NULL
);
CREATE TABLE IF NOT EXISTS taxi.dim_zone (
    zone_id integer PRIMARY KEY, borough text NOT NULL, zone_name text NOT NULL,
    service_zone text NOT NULL, location_status text NOT NULL,
    is_nyc boolean NOT NULL, has_geometry boolean NOT NULL
);
CREATE TABLE IF NOT EXISTS taxi.zone_weather_map (
    zone_id integer PRIMARY KEY REFERENCES taxi.dim_zone(zone_id), weather_grid_id text NOT NULL
);
CREATE TABLE IF NOT EXISTS taxi.reference_version (
    name text PRIMARY KEY, sha256 text NOT NULL, row_count bigint NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS taxi.source_batch (
    source_file text PRIMARY KEY, service_type text NOT NULL CHECK (service_type IN ('yellow','green')),
    source_month date NOT NULL, input_sha256 text NOT NULL, raw_source_sha256 text NOT NULL,
    raw_source_bytes bigint NOT NULL, input_rows bigint NOT NULL CHECK (input_rows>0),
    valid_pickup_rows bigint NOT NULL, valid_duration_rows bigint NOT NULL,
    duration_minutes_sum double precision NOT NULL,
    fare_trip_count bigint NOT NULL, fare_amount_sum double precision NOT NULL,
    total_amount_trip_count bigint NOT NULL, total_amount_sum double precision NOT NULL,
    period_start_utc timestamptz NOT NULL, period_end_utc timestamptz NOT NULL,
    quality_counts jsonb NOT NULL, metric_policy text NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(service_type,source_month),
    CHECK(valid_duration_rows<=valid_pickup_rows AND valid_pickup_rows<=input_rows),
    CHECK(fare_trip_count<=valid_pickup_rows AND total_amount_trip_count<=valid_pickup_rows),
    CHECK(period_end_utc>period_start_utc)
);
CREATE TABLE IF NOT EXISTS taxi.fact_zone_hour (
    source_file text NOT NULL REFERENCES taxi.source_batch(source_file) ON DELETE CASCADE,
    zone_id integer NOT NULL, hour_start_utc timestamptz NOT NULL,
    trip_count bigint NOT NULL CHECK(trip_count>0),
    duration_trip_count bigint NOT NULL CHECK(duration_trip_count>=0 AND duration_trip_count<=trip_count),
    duration_minutes_sum double precision NOT NULL CHECK(duration_minutes_sum>=0),
    fare_trip_count bigint NOT NULL CHECK(fare_trip_count>=0 AND fare_trip_count<=trip_count),
    fare_amount_sum double precision NOT NULL CHECK(fare_amount_sum>=0),
    total_amount_trip_count bigint NOT NULL CHECK(total_amount_trip_count>=0 AND total_amount_trip_count<=trip_count),
    total_amount_sum double precision NOT NULL CHECK(total_amount_sum>=0),
    PRIMARY KEY(source_file,zone_id,hour_start_utc)
);
-- No zone FK here: keep unmapped/missing IDs in reconciliation totals rather than losing trips.
-- -1 is the explicit missing-ID bucket; default NYC queries exclude it.
CREATE INDEX IF NOT EXISTS fact_zone_hour_time_zone ON taxi.fact_zone_hour(hour_start_utc,zone_id);
CREATE INDEX IF NOT EXISTS fact_zone_hour_zone_time ON taxi.fact_zone_hour(zone_id,hour_start_utc);

CREATE TABLE IF NOT EXISTS taxi.weather_batch (
    dataset_name text PRIMARY KEY, sha256 text NOT NULL,
    source_rows bigint NOT NULL, grid_hour_rows bigint NOT NULL,
    min_hour_utc timestamptz NOT NULL, max_hour_utc timestamptz NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS taxi.weather_hour (
    weather_grid_id text NOT NULL, hour_start_utc timestamptz NOT NULL,
    dataset_name text NOT NULL REFERENCES taxi.weather_batch(dataset_name) ON DELETE CASCADE,
    temperature_2m double precision NOT NULL, precipitation double precision NOT NULL,
    rain double precision NOT NULL, snowfall double precision NOT NULL,
    wind_speed_10m double precision NOT NULL,
    is_rainy boolean NOT NULL, is_dry boolean NOT NULL, weather_class text NOT NULL,
    PRIMARY KEY(weather_grid_id,hour_start_utc)
);
CREATE INDEX IF NOT EXISTS weather_hour_class_time ON taxi.weather_hour(weather_class,hour_start_utc);

CREATE TABLE IF NOT EXISTS taxi.city_summary_batch (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), sha256 text NOT NULL,
    source_rows bigint NOT NULL, raw_source_bytes bigint NOT NULL, source_files integer NOT NULL,
    valid_pickup_rows bigint NOT NULL, valid_duration_rows bigint NOT NULL,
    summary_rows bigint NOT NULL, loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS taxi.city_time_hour (
    service_type text NOT NULL CHECK(service_type IN ('yellow','green')),
    hour_start_utc timestamptz NOT NULL,
    date_key integer NOT NULL REFERENCES taxi.dim_calendar(date_key),
    pickup_hour integer NOT NULL CHECK(pickup_hour BETWEEN 0 AND 23),
    eligible_for_hourly_analysis boolean NOT NULL,
    trip_count bigint, duration_trip_count bigint, duration_minutes_sum double precision,
    PRIMARY KEY(service_type,hour_start_utc),
    CHECK(trip_count IS NULL OR trip_count>=0),
    CHECK(duration_trip_count IS NULL OR duration_trip_count BETWEEN 0 AND trip_count),
    CHECK(eligible_for_hourly_analysis OR (trip_count IS NULL AND duration_trip_count IS NULL))
);
CREATE TABLE IF NOT EXISTS taxi.load_audit (
    audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation text NOT NULL, object_name text NOT NULL, result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE VIEW taxi.zone_hour AS
SELECT f.*, s.service_type, c.date, c.date_key, c.day_type, c.weekday_name,
       extract(hour FROM f.hour_start_utc AT TIME ZONE 'America/New_York')::integer AS pickup_hour,
       z.borough, z.zone_name, z.location_status, w.weather_class,
       f.duration_minutes_sum/nullif(f.duration_trip_count,0) AS avg_trip_duration_minutes,
       f.fare_amount_sum/nullif(f.fare_trip_count,0) AS avg_base_fare
FROM taxi.fact_zone_hour f
JOIN taxi.source_batch s USING(source_file)
LEFT JOIN taxi.dim_calendar c ON c.date=(f.hour_start_utc AT TIME ZONE 'America/New_York')::date
LEFT JOIN taxi.dim_zone z USING(zone_id)
LEFT JOIN taxi.zone_weather_map m USING(zone_id)
LEFT JOIN taxi.weather_hour w ON w.weather_grid_id=m.weather_grid_id AND w.hour_start_utc=f.hour_start_utc;
