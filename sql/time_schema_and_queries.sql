-- PostgreSQL schema. Parquet is loaded through Python; PostgreSQL COPY cannot read Parquet directly.
-- Load all 42 data/*.parquet files with a Python Arrow/SQL client, preserving source_file + source_row_number.
-- calendar.csv can be loaded with COPY ... FORMAT csv, HEADER true, ENCODING UTF8.
CREATE TABLE IF NOT EXISTS calendar (
    "date" DATE,
    "date_key" INTEGER,
    "year" INTEGER,
    "quarter" INTEGER,
    "month" INTEGER,
    "month_name" TEXT,
    "day_of_month" INTEGER,
    "iso_year" INTEGER,
    "iso_week" INTEGER,
    "weekday_number" INTEGER,
    "weekday_name" TEXT,
    "is_weekend" INTEGER,
    "day_type" TEXT,
    "is_federal_holiday_actual" INTEGER,
    "federal_holiday_actual_name" TEXT,
    "is_federal_holiday_observed" INTEGER,
    "federal_holiday_observed_name" TEXT,
    "is_federal_holiday_context" INTEGER,
    "is_day_before_federal_holiday" INTEGER,
    "is_day_after_federal_holiday" INTEGER,
    "nycps_school_year" TEXT,
    "nycps_event_names" TEXT,
    "nycps_calendar_status" TEXT,
    "is_nycps_no_attendance_all" INTEGER,
    "is_nycps_no_attendance_partial" INTEGER,
    "is_nycps_remote_instruction" INTEGER,
    "is_nycps_between_regular_years" INTEGER,
    "is_nycps_first_day" INTEGER,
    "is_nycps_last_day" INTEGER,
    "local_day_hours" INTEGER,
    "is_dst_transition_day" INTEGER,
    "calendar_timezone" TEXT,
    PRIMARY KEY (date), UNIQUE (date_key)
);
CREATE TABLE IF NOT EXISTS trip_time (
    "source_file" TEXT,
    "source_row_number" BIGINT,
    "service_type" TEXT,
    "source_month" TEXT,
    "pickup_datetime" TIMESTAMP,
    "dropoff_datetime" TIMESTAMP,
    "pickup_datetime_utc" TIMESTAMPTZ,
    "dropoff_datetime_utc" TIMESTAMPTZ,
    "pickup_date" DATE,
    "dropoff_date" DATE,
    "pickup_date_key" INTEGER,
    "pickup_hour" INTEGER,
    "dropoff_hour" INTEGER,
    "pickup_hour_start_utc" TIMESTAMPTZ,
    "duration_minutes_elapsed" DOUBLE PRECISION,
    "trip_duration_minutes" DOUBLE PRECISION,
    "pickup_missing" BOOLEAN,
    "dropoff_missing" BOOLEAN,
    "pickup_outside_project_range" BOOLEAN,
    "dropoff_outside_plausible_range" BOOLEAN,
    "pickup_outside_source_month" BOOLEAN,
    "pickup_dst_ambiguous" BOOLEAN,
    "dropoff_dst_ambiguous" BOOLEAN,
    "pickup_dst_nonexistent" BOOLEAN,
    "dropoff_dst_nonexistent" BOOLEAN,
    "duration_nonpositive" BOOLEAN,
    "duration_over_360min" BOOLEAN,
    "calendar_matched" BOOLEAN,
    "is_valid_pickup_time" BOOLEAN,
    "is_valid_duration" BOOLEAN,
    "PULocationID" INTEGER,
    "DOLocationID" INTEGER,
    "trip_distance" DOUBLE PRECISION,
    "fare_amount" DOUBLE PRECISION,
    "total_amount" DOUBLE PRECISION,
    PRIMARY KEY (source_file, source_row_number)
);
CREATE INDEX IF NOT EXISTS trip_time_date_hour_idx ON trip_time (pickup_date, pickup_hour, service_type);
CREATE INDEX IF NOT EXISTS trip_time_zone_hour_idx ON trip_time ("PULocationID", pickup_date, pickup_hour);
-- Join once when querying; avoid physically repeating calendar text on 83M detail rows.
CREATE OR REPLACE VIEW trip_time_enriched AS
SELECT t.*, c.* FROM trip_time t LEFT JOIN calendar c ON t.pickup_date=c.date;

-- Pickup counts: invalid drop-off does NOT remove an otherwise eligible pickup.
SELECT service_type, pickup_hour, day_type, count(*) AS trips
FROM trip_time_enriched WHERE is_valid_pickup_time
GROUP BY service_type, pickup_hour, day_type ORDER BY service_type, day_type, pickup_hour;

-- Duration statistics: NULL durations are excluded; no ABS() or forced positive replacement.
SELECT service_type, pickup_hour, avg(trip_duration_minutes) AS avg_minutes,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY trip_duration_minutes) AS median_minutes,
       count(*) AS duration_sample
FROM trip_time WHERE is_valid_duration
GROUP BY service_type,pickup_hour;

-- Source-row handoff to B/C: join on BOTH source_file AND source_row_number.
-- Context fare/distance/zone fields retain source values; apply B's agreed rules before analyzing them.
-- Historical design examples. For the implemented, namespaced warehouse use
-- sql/warehouse.sql through python -m src.database init instead of this draft.
