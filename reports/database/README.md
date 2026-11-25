# A: actual PostgreSQL verification and first time baseline

Verified on 2026-11-25 using PostgreSQL 18.7 in an isolated GitHub Actions database.
[Full source verification run](https://github.com/SylphiaXu/nyc-taxi-operation/actions/runs/45674896489)
uses commit `9558200da3e719fb04e60a6853d1c852139857d1`. The subsequent code commit
`bc2a8f61eea90aadbfd9243b275f620cdcce8646` passed 20 real PostgreSQL/reference tests.

| Item | Measured result |
|---|---:|
| Reviewed source files | 42 |
| Original source records | 83,277,166 |
| Original bytes | 1,432,696,813 |
| Valid pickup records | 83,264,670 |
| Valid duration records | 82,268,857 |
| Zone-hour aggregate rows | 2,742,484 |
| City/service real-hour grid rows | 30,622 |
| Normalized weather grid-hour rows | 70,064 |
| Database bytes, including system overhead | 872,486,591 |
| Source download, rebuild, load, rerun and query wall time in this CI run | 194.81 seconds |

Each original source SHA256 and byte count was checked against the reviewed snapshot.
Every source was loaded and re-submitted unchanged; no duplicate appending occurred.
Database counts reconciled with the reviewed time QA; a custom-format pg_dump was exported.
The dump directory was readable by pg_restore 18.6. A clean restore has not been tested.
Runtime/storage figures describe this CI run, not measured capacity on a teammate's laptop.

## Scope and limitations

Trip sources cover January 2025 through September 2026, Yellow and Green only.
Weather covers the reviewed 2025 snapshot only. Raw and cleaned trip-level data stay in Drive.
Facts are pickup-zone/hour summaries; OD, medians, payment breakdowns and idle time are not stored.
The verification database was temporary; use the bundle on a team machine for continued operation.

## First descriptive result: local pickup peak hour, full 2025

Computed by `city_time_profile()` from the actual database, separately by service and day type.
The citywide grid includes all preserved source locations. NYC-only zone queries have a different scope.
The denominator includes eligible real clock hours, including ordinary zero-trip hours.

| Service | Day type | Peak local hour | Pickups per observed hour | Observed hours at that hour |
|---|---|---:|---:|---:|
| green | Federal holiday | 17:00 | 96.36 | 11 |
| green | Weekday | 17:00 | 145.01 | 250 |
| green | Weekend | 16:00 | 97.09 | 104 |
| yellow | Federal holiday | 18:00 | 6,662.00 | 11 |
| yellow | Weekday | 18:00 | 10,085.34 | 250 |
| yellow | Weekend | 18:00 | 8,448.00 | 104 |

These peaks summarize the selected calendar groups; they do not establish causal effects, unmet demand,
sufficient vehicle supply or optimal dispatch. Federal holiday results have only 11 observations per
displayed peak hour; investigate individual dates/regions before operational conclusions.

## Reuse the actual delivery

[42-source loading bundle](https://drive.google.com/file/d/1R7n0HY-jiEFLloUDt-8NxrceHo6O19JF/view)
is the normal beginner loading path.
[Verified database archive](https://drive.google.com/file/d/18kE7Lkx1Qw-1ZnxOme6lT-9MiJ1ic16K/view)
contains the PostgreSQL dump plus the reports preserved here. Both are in the team 03_Code folder.
Follow [the Chinese walkthrough](../../docs/A_DATABASE_WALKTHROUGH_CN.md) for the initial local setup.
Do not upload local .env files, passwords or database cluster directories.
