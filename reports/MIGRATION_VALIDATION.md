# Migration validation — 2026-11-25

Executed locally on Windows, Python 3.12. No claim is made about remote CI until the
workflow has actually run on GitHub.

| Check | Result |
|---|---|
| Synthetic/reference integration tests | 7 passed |
| Canonical calendar reconstruction | All 730 rows and 32 columns match the reviewed table |
| Imported hourly summary and 2025 time profile | Commands completed; 144 service/day-type/hour groups |
| Migrated notebook | All four code cells executed; optional detail query skipped without all shards |
| Actual time ETL pilot | Jan 2025 Green: 48,326 rows retained |
| Actual combined A/B/C pilot | Jan 2025 Green: 48,326 rows retained in five 10,000-row batches |
| Source SHA256 | Matches the previously delivered time QA for the same source file |
| Source-row key and A's time fields | Unique/continuous row key; independent time output matches joint output |
| Python syntax | 20 source/archived/helper files parsed |

Pilot counts from the executed integrated output:

```json
{
  "is_valid_pickup_time": 48283,
  "is_valid_duration": 48002,
  "calendar_matched": 48320,
  "weather_matched": 48160,
  "fare_amount_usable": 48135,
  "total_amount_usable": 48140
}
```

The original quality reports under `reports/quality/` are supplied prior runs; they
are not newly rerun full-year evidence. No database connection, warehouse load,
Streamlit application, 2026 combined-weather run, or full-scope integrated rerun
was completed during this migration. Large original/processed data remains outside Git.
