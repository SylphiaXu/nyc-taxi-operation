# NYC Taxi Operations

**A data engineering and analytics project for understanding when and where recorded taxi activity changes across New York City.**

We combine Yellow/Green trip records, a reviewed calendar and hourly weather to study
pickup activity, fares, trip duration and destination patterns. The intended users are taxi drivers learning NYC's activity patterns by comparing
historical dates, time windows, weather and pickup zones.

The data describes completed, reported trips. It does not contain all ride requests,
idle vehicles or full operating costs. We will not label recorded pickups as unmet
demand, total passenger charges as profit, or historical rankings as optimal dispatch.

[中文开始说明](docs/GETTING_STARTED_CN.md) · [Team workflow](CONTRIBUTING.md) ·
[Data access](docs/DATA_ACCESS.md) · [Migration record](docs/MIGRATION.md)

## Reproduce the course submission

The [final submission notebook](notebooks/05_final_submission.ipynb) runs the
Python ETL on the January 2025 Green Taxi file. It includes saved outputs so
readers can review the results directly on GitHub.

To rerun the notebook, clone this repository, activate a Python 3.12 virtual
environment, and run the following from the repository root:

```bash
python -m pip install -r requirements-analysis.txt
jupyter lab notebooks/05_final_submission.ipynb
```

In JupyterLab, select **Restart Kernel and Run All Cells**. The notebook uses
the committed taxi zone, calendar, and weather references and downloads the
reviewed TLC Parquet file if a local copy is unavailable. The default run
requires no PostgreSQL connection. It preserves all 48,326 input rows and
checks the evening pickup counts and eligible hours for all 262 zones
against the saved PostgreSQL acceptance result.

To reproduce the full application, follow the
[data access guide](docs/DATA_ACCESS.md) and the
[warehouse handoff](docs/handoff/START_HERE_B_CN.md) to obtain the aggregate
bundle, configure PostgreSQL, and load the data. Keep the connection settings
in a local `.env` using [.env.example](.env.example) as a template. From the
repository root, run:

```bash
python -m pip install -r requirements-app.txt
python -m src.database check
python scripts/check_B_handoff.py --database
python -m streamlit run app/streamlit_app.py
```

Use the URL printed by Streamlit to open the homepage and dashboard.

## A → B handoff: start here

**B: open [the step-by-step handoff](docs/handoff/START_HERE_B_CN.md).** It includes
the team Drive loading bundle, a saved real PostgreSQL query with acceptance checks,
the startup notebook, and the reviewed historical insight registry.

```text
python scripts/check_B_handoff.py
```

The default command checks files only. After configuring and loading your own database,
run `python scripts/check_B_handoff.py --database` to reconcile it and compare the saved
query. These checks prepare the shared data for B's spatial queries.

The [52-card directory](reports/insights/README.md) provides scope-checked historical
evidence. Weather candidates remain unpublished for C's review.

## A: PostgreSQL database and time analysis

Start with the [step-by-step Chinese database walkthrough](docs/A_DATABASE_WALKTHROUGH_CN.md).
It covers Anaconda on Windows, isolated PostgreSQL setup, loading the 42-source
aggregate bundle, reconciliation, time queries and the B/C query interface.

The `taxi` warehouse has been tested against real PostgreSQL: 20 checks passed,
and all 42 reviewed sources (83,277,166 input records) completed aggregation,
loading, reconciliation and unchanged-input rerun verification. See the
[actual verification and time baseline](reports/database/README.md).
The Actions database is temporary and is not a continuously hosted team database.

## B: Spatial analysis and dashboard handoff

- [Spatial analysis and presentation findings](docs/SPATIAL_ANALYSIS_CN.md)
- [Dashboard API and integration guide for C](docs/handoff/B_TO_C_DASHBOARD_CN.md)
- [B's PostgreSQL acceptance and measured examples](reports/handoff/B_README.md)

The dashboard service returns a consistent zone table, summary, hourly profile, comparison
and historical hints for one filter selection. The WGS84 boundaries join the zone table
by integer `zone_id`. The Streamlit page is C’s interface work.

## C: Weather, pickup activity and fares

The Streamlit weather tab compares rain intensity, snowfall, dry temperature and
wind conditions with matched reference hours. It uses A’s calendar and B’s
pickup zones to map changes in recorded pickups, valid base fares and in-taxi
duration. [Methods, dashboard and analysis notebook](docs/WEATHER_IMPACT.md)

## Current scope and status

This repository imports the team's existing Drive work and adds a shared integration
entry point. It is the starting point for analysis, not a claim that the final project
and live application are finished.

| Component | Available work | Scope / remaining work |
|---|---|---|
| A — time | Time ETL, daily calendar, hourly summary, quality reports, notebook | 2025 full year + Jan–Sep 2026; execute and develop the analysis |
| B — space | Zone ETL, spatial/OD notebook, GeoJSON, dashboard filters and verified database examples | Offline OD uses trip-level data; dashboard uses warehouse pickup-zone hours |
| C — weather / fares | Weather preparation, fare cleaning, joined workflow and supplied QA | Reviewed joined workflow supports **2025 only**; 2026 integration remains to be extended |
| Shared integration | Batch entry point combining A/B/C transformations | Seven synthetic/reference checks and an actual Jan 2025 Green pilot; full-scope integrated rerun still required |
| Warehouse | Versioned `taxi` schema, source loading, audit and query modules | All 42 sources verified in PostgreSQL; load the bundle on the team's machine for continued use |
| Application | Dashboard data service and interface contract | C connects the Streamlit page |

The inspected time delivery contains **83,277,166 records**, from 42 monthly source
files, about **1.43 GB of original inputs**. All source areas are retained. Use legal
NYC zone filters when presenting a five-borough result. Uber/Lyft are outside this MVP.
The 2025–2026 calendar has 730 rows; this does not imply availability of trips through
December 2026.

## Questions to investigate

1. How do peak pickup hours shift across weekdays, weekends, holidays and months?
2. Which pickup zones have different destination patterns and trip durations at comparable times?
3. How do recorded activity and fare distributions vary with rain, snow or temperature, after accounting for time and location?
4. Do apparently attractive zone/time windows remain attractive after checking duration, fare quality and sample size?

These are questions, not findings. Each analysis should report the comparison window,
filters, denominators, missingness and sample size. Weather associations are not causal effects.

## Repository layout

| Path | Contents |
|---|---|
| `src/etl/` | Time, zones, fares, weather, and the shared integration entry point |
| `src/analysis/` | Reusable analytical transformations |
| `notebooks/` | Time, spatial and handoff notebooks |
| `data/reference/` | Small calendar, zone and weather-mapping tables |
| `data/manifests/` | Source inventory, URLs and shard manifest |
| `data/sample/` | Actual 1,000-row time-field preview; not a representative analysis dataset |
| `data/raw/`, `data/external/`, `data/processed/` | Local data, excluded from Git |
| `sql/` | Provided time-warehouse schema and queries |
| `reports/quality/` | Supplied time, zone, weather and fare quality reports |
| `scripts/` | Data download/import and calendar reconstruction helpers |
| `docs/` | Instructions, handoffs, provenance and delivery plan |
| `tests/` | Synthetic checks for time boundaries, joins, row identity and reruns |
| `archive/` | Earlier demos/utilities with different scope; excluded from the main workflow |
| `app/` | Final application work to be added |

## Setup

Use Python 3.12. Run commands from the repository root.

```bash
git clone https://github.com/SylphiaXu/nyc-taxi-operation.git
cd nyc-taxi-operation
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` on Windows PowerShell, or
`source .venv/bin/activate` on macOS/Linux. Then:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

The tests use synthetic fixtures and require no full trip download or cloud credentials.
See `reports/MIGRATION_VALIDATION.md` for what was actually checked during migration.

## Start analysis from the existing cleaned time data

1. Download `Trip_Time_Analysis_Ready.zip` from the [Time folder](https://drive.google.com/drive/folders/1k9YsFo_1Iyd0X6pOTlJXK6KDB6xl5kMT).
2. Import it without executing any code from the ZIP:

```bash
python scripts/import_time_package.py --zip /path/to/Trip_Time_Analysis_Ready.zip
python -m src.analysis.time_profiles --year 2025
jupyter lab
```

Open `notebooks/01_time_analysis.ipynb`. The descriptive profile is written to
`outputs/time/hourly_profile.csv`. Both this command and the notebook use the complete
citywide hourly table, not the preview sample. The hourly table has no zone dimension.

Only download the 29 detail shards when a question requires individual trips or zone/OD
drill-down. Put them in `data/processed/time/data/`; keep them out of Git.

## Rebuild time data from original TLC files

For a small first run, download a single month of Green trips:

```bash
python scripts/download_tlc.py --year 2025 --service green --month 01
python -m src.etl.time --service green --month-start 2025-01 --month-end 2025-01 --limit 1
```

The `--limit` path is a pilot and does not create the full hourly summary. To rebuild
all available months, download the 2025 and 2026 sources described in the manifest,
then run `python -m src.etl.time`. Source sizes are checked against that manifest;
quality reports also record SHA256. An official source revision requires review,
not silently substituting an updated file.

## Prepare weather and run the combined 2025 ETL

Download the existing citywide weather source package and extract its contents into
`data/external/weather/`. See [data access](docs/DATA_ACCESS.md).

```bash
python -m src.etl.weather --weather data/external/weather/processed/NYC_Hourly_Weather_2025_ERA5.csv --lookup data/reference/weather_zone_lookup.csv --provenance data/external/weather/docs/PROVENANCE_AND_VALIDATION.json --outdir data/processed/weather --format parquet
python -m src.etl.pipeline --input data/raw/tlc/green_tripdata_2025-01.parquet --weather data/processed/weather/weather_zone_hour.parquet
```

Use a quoted glob such as `"data/raw/tlc/*_tripdata_2025-*.parquet"` to process multiple
2025 files. This entry point rejects 2026 input until the shared weather rules are
extended and validated. It reads trips in batches and replaces each source's output
atomically on rerun, preserving `(source_file, source_row_number)` as the row key.
It produces integrated Parquet and count-based quality reports. It does not claim to
have loaded PostgreSQL or completed the final interface.

## Shared data rules

- New York local time defines calendar dates and pickup hours. UTC identifies real instants.
- Repeated/nonexistent DST hours are flagged; the pipeline does not guess a UTC offset.
- Pickup counts use `is_valid_pickup_time`; duration statistics use `is_valid_duration`.
- Default valid duration is `0 < minutes <= 360`, a project rule rather than a TLC rule.
- Fare flags retain negative, zero and high values; default core-fare usable range is `0 < USD <= 500`.
- Missing or out-of-coverage weather does not delete a trip. Weather maps zones to eight shared ERA5 grids; it is not an exact street-level measurement.
- Reconcile row counts after every join; calendar and right-hand weather keys must be unique.
- Aggregate average duration as total valid minutes / valid duration count, not mean of hourly means.
- Keep ordinary zero-trip hours in exposure denominators. Excluded DST hours are not zero demand.
- Compare 2025 and 2026 only over matching months; 2026 is partial.

## Team and final hand-in

See [CONTRIBUTING.md](CONTRIBUTING.md) for shared ownership and branches, and
[DELIVERY_PLAN.md](docs/DELIVERY_PLAN.md) for the instructor's deliverables.
Course-technology requirements must refer to the technologies actually implemented
and taught. The imported code uses pandas/PyArrow; it should not be described as
PySpark. MongoDB is not required merely because the instructor gives it as an example
of a cloud secret.

Real connection strings and keys belong in local environment variables and the
instructor's separate Canvas submission note. `.env.example` contains placeholders
only. This repository does not include a permissive software license: the three
authors should agree on one before licensing their work. Public visibility alone
does not establish a license for the code or source datasets.

## Sources

- [NYC TLC trip records and dictionaries](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)
- [Project data in Drive](https://drive.google.com/drive/folders/1lQ2pcAea04p9gBdRlkI6kiL4lNd5cOzI)
- [Calendar provenance](docs/data_sources/calendar_sources.csv)
- [Weather provenance](docs/data_sources/weather_provenance.json)

Access to the private team Drive is separate from repository visibility. Before
hand-in, give the instructor the required data access, or verify official-download
reproduction. Check the dataset and weather API terms before redistribution or use
beyond this educational project.
