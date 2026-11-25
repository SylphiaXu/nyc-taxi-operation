# NYC taxi project — hourly weather supplement

纽约五区出租车项目：逐小时历史天气补充数据

## Coverage / 覆盖范围

- **2025:** January 1–December 31, complete local calendar year.
- **2026:** January 1–September 30, matching the team's current taxi files; **not a full 2026 year**.
- Local timezone: **America/New_York**, including daylight saving time.
- All **262 official NYC TLC taxi zones**: Manhattan 69, Brooklyn 61, Queens 69, Bronx 43, Staten Island 20. Newark Airport (1) and unknown IDs (264/265) are excluded.
- Eight shared ERA5 reference grids, each containing 8,760 hourly records for 2025 and 6,551 for Jan–Sep 2026. Weather tables have **70,080** and **52,408** rows respectively. Do not multiply weather values by the number of zones sharing a grid.

## Files / 文件

| File | Purpose |
|---|---|
| NYC_Hourly_Weather_2025_ERA5.csv | 2025 hourly weather, one row per grid and UTC hour |
| NYC_Hourly_Weather_2026_ERA5.csv | Jan–Sep 2026 hourly weather, same schema |
| NYC_Taxi_Zone_Weather_Lookup.csv | Unique TLC LocationID → borough, zone name and weather grid |
| PROVENANCE_AND_VALIDATION.json | Exact requests, units, hashes, coverage and validation results |
| FIELD_DICTIONARY.json | Variable definitions and units |
| fetch_nyc_weather.py | Reproducible downloader and data validation; Python 3.10+, curl, timezone database |
| NYC_Weather_2025_2026_Complete.zip | Complete reproducible bundle, including all files above, raw responses and boundary sources |

The ZIP uses `processed/` for the three CSVs, `docs/` for metadata and `raw/` for unmodified API responses. CSVs are UTF-8 with BOM and can be read with pandas or Spark. The existing Manhattan-only weather files are legacy inputs; this supplement is the consistent five-borough replacement for analysis, not additional rows to append to those files.

## Weather source and spatial meaning / 来源与空间精度

Source: **Open-Meteo Historical Weather API, explicitly using ERA5**. Temperature, rainfall, snowfall and wind describe historical weather; these are reanalysis model estimates, not separate ground observations in each taxi zone, not live weather and not forecasts.

- Documentation: https://open-meteo.com/en/docs/historical-weather-api
- Terms: https://open-meteo.com/en/terms
- Licence: https://creativecommons.org/licenses/by/4.0/
- Taxi data and lookup: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page
- Official TLC boundary source: https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip
- WGS84 geometries: https://data.cityofnewyork.us/resource/8meu-9t5y.geojson?$limit=300

ERA5 has a **0.25-degree grid (approximately 25 km)**. A taxi zone's area-weighted polygon centroid is assigned to a quarter-degree reference grid. Multiple taxi zones, including zones in different boroughs, can share the same series. Coordinates returned by the API are checked against the requested reference grid. `cell_selection=nearest` and `elevation=nan` keep each reference-grid series consistent rather than applying different zone-specific elevation adjustments.

**小分区是出租车统计的粒度，不是天气观测的粒度。** 不能据此声称相邻街区各自的降雨有精确差异。沿海分区可能匹配到海岸附近或海面上的网格；该天气只作为宽尺度历史环境变量。

The NYC GeoJSON has duplicate/misassigned LocationIDs for Corona and the island polygons. The official TLC shapefile DBF is used to recover the correct IDs by matching borough, zone name and Shape_Area. IDs 57, 104 and 105 are corrected in the lookup; see the validation JSON. Do not use the uncorrected GeoJSON IDs as join keys.

## Match to taxi trips / 如何关联行程

1. Choose pickup zone `PULocationID`, not dropoff zone, for pickup-condition analysis.
2. Join to `NYC_Taxi_Zone_Weather_Lookup.csv` on `PULocationID = LocationID` (many trips to one lookup row).
3. Floor pickup datetime to its local hour. Yellow uses `tpep_pickup_datetime`; Green uses `lpep_pickup_datetime`. Treat these source timestamps as New York local time, not as UTC.
4. Join to weather on **weather_grid_id + pickup_hour**, following the DST rule below. Preserve service type so Yellow and Green results remain separately interpretable.
5. Report unmatched/invalid zone IDs or timestamps separately. Check row counts before/after every join. Do not turn missing weather into zero rainfall.

### Daylight saving time / 夏令时（必须处理）

The authoritative weather key is **weather_grid_id + time_utc**. UTC hours are continuous and unique. `pickup_hour` is a convenient local label and is **not always unique**.

- On November 2, 2025, local 01:00 occurs twice. Both records carry `is_dst_ambiguous_hour=True`; `local_hour_fold` distinguishes the two UTC occurrences. Taxi source local timestamps do not provide enough information to select a fold reliably.
- For this educational prototype, use the conservative policy: **exclude both repeated-hour weather records and all taxi trips in that local hour from joined analysis**, count/report the exclusions, and enforce a many-to-one join. Do not average the two weather rows and silently keep the taxi records. A different policy requires documented evidence.
- On March 9, 2025 and March 8, 2026, local 02:00 does not exist. Any taxi records in these nonexistent local hours should be quarantined. They will not match this weather table.
- If using Spark, set `spark.sql.session.timeZone` consistently and test DST handling. Do not convert naive taxi local timestamps to UTC using a fixed -4/-5 offset.

Example pandas join, after parsing timestamps and keeping a copy of excluded rows:

```python
lookup = pd.read_csv('NYC_Taxi_Zone_Weather_Lookup.csv')
weather = pd.concat([
    pd.read_csv('NYC_Hourly_Weather_2025_ERA5.csv'),
    pd.read_csv('NYC_Hourly_Weather_2026_ERA5.csv')
], ignore_index=True)
ambiguous = weather['is_dst_ambiguous_hour'].astype(str).str.lower().eq('true')
weather = weather.loc[~ambiguous].copy()
weather['pickup_hour'] = pd.to_datetime(weather['pickup_hour'])
trips['pickup_hour'] = pd.to_datetime(trips[pickup_column]).dt.floor('h')
excluded_fallback = trips['pickup_hour'].eq(pd.Timestamp('2025-11-02 01:00'))
trips = trips.loc[~excluded_fallback].copy()
trips = trips.merge(lookup, left_on='PULocationID', right_on='LocationID',
                    how='left', validate='many_to_one')
joined = trips.merge(weather, on=['weather_grid_id', 'pickup_hour'],
                     how='left', validate='many_to_one', indicator='weather_join')
# Audit weather_join != 'both', out-of-window timestamps and invalid zones.
```

## Measurements / 变量定义

- `temperature_2m`: °C, instantaneous value at pickup-hour start.
- `wind_speed_10m`: km/h, instantaneous value at pickup-hour start.
- `precipitation`: mm water equivalent of total precipitation during the pickup hour.
- `rain`: mm of rain during that hour; `snowfall`: cm of snow, **not mm**.
- API precipitation is a preceding-hour accumulation. Therefore the exported pickup-hour precipitation comes from the **next API timestamp**, covering `[pickup_hour_start, pickup_hour_start + 1 hour)`. `precipitation_window_end_utc` makes that alignment explicit. Raw API responses preserve the original preceding-hour convention.
- `weather_class`: `rain` if rain > 0, otherwise `dry` if total precipitation = 0, otherwise `other_precipitation`. Rain/snow mixtures are classed as rain; snowfall remains available separately. “Not raining” does not necessarily mean dry.
- `utc_offset_hours` is -5 or -4; `local_hour_fold` is 0/1. See the field dictionary for details.

This is a historical scenario filter. It does not demonstrate that weather caused a trip or fare change. Fare analysis still needs comparable dates/day types/hours, adequate sample sizes and separate taxi service profiles.

## Checks and attribution / 检查与署名

Validation checks cover 262 unique official zone IDs, five-borough coverage, returned grid coordinates, expected hourly coverage, units, zero missing required measurements, nonnegative precipitation/wind, unique grid–UTC keys, continuous UTC hours and explicit repeated local hours. Raw responses and processed CSV SHA-256 hashes are recorded in the JSON. These checks establish usability and join integrity, not independent measurement accuracy.

Suggested slide/dashboard attribution: **Weather: Open-Meteo Historical Weather API (ERA5), CC BY 4.0; taxi zones: NYC TLC. Processed by the project team; changes include hourly alignment, timezone conversion and zone-to-grid assignment.**

The free API is for noncommercial/educational use under its published limits. The dataset licence and the free API access conditions are separate. Recheck access terms and plans before commercial deployment. No API key or payment was required for this educational download.
