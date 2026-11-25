# Data access and local placement

Large data files remain in the team's existing Drive. Links do not grant access;
request access from the team if needed. Raw TLC files can also be downloaded from
the official URLs in `data/manifests/tlc_sources.csv`.

| Data | Existing source | Put locally |
|---|---|---|
| Yellow/Green raw trips | [TLC raw folder](https://drive.google.com/drive/folders/1J2lvbMJ9jUVL1o4w0A6NgYWsq6bniLaS) | `data/raw/tlc/` (nested folders work for full time ETL) |
| Existing cleaned time package | [Time folder](https://drive.google.com/drive/folders/1k9YsFo_1Iyd0X6pOTlJXK6KDB6xl5kMT) | Run `scripts/import_time_package.py` |
| 29 time-detail shards | [Time detail folder](https://drive.google.com/drive/folders/12IgRAbKUQ0OxC7El2NSnA42IGdayWvYq) | `data/processed/time/data/` |
| Weather acquisition package | [Citywide weather](https://drive.google.com/drive/folders/1738WhQZdbN_MDv0KYCK6PKlg7xYcrVQk) | Extract ZIP contents into `data/external/weather/` |
| Reviewed 2025 zone-hour weather | [C Weather folder](https://drive.google.com/drive/folders/1kL6mCa_SE9OPSJ-Hz_kqsrzThI5l4N6i) | `data/processed/weather/weather_zone_hour.parquet` |
| Spatial work | [Zones folder](https://drive.google.com/drive/folders/1EXkMsuSJgf7ny-tzMWERAWZgLAllbmxF) | Code/reference/QA migrated; full trip outputs are not in the supplied ZIP |

The original TLC manifest includes files beyond the MVP; the download and time ETL
scripts explicitly select Yellow/Green. No Uber/Lyft files enter this workflow.

The time package is about 28.7 MB and excludes the 2.65 GB detail. The hourly summary
is about 9.4 MB. Import only the summary if that is sufficient for your question.
Never combine the exceptions table with the main detail: exceptions are already a subset.

Weather source files cover 2025 and part of 2026, but the currently reviewed joined
weather/fare module is restricted to 2025. Do not bypass that restriction by renaming
a 2026 file. Weather uses shared ERA5 grids, not independent observations per zone.

Use the canonical 32-column `data/reference/calendar.csv`. The older source-calendar
package has 36 columns and different blank-label conventions; the rebuild helper
normalizes it before comparison. Do not join both versions into the same table.
