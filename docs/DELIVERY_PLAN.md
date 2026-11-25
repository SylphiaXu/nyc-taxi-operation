# Final delivery checklist

Based on the instructor's updated project requirements supplied by the team.

| Required item | Evidence to deliver | Current state |
|---|---|---|
| Data store and ETL design | Architecture, table grain/keys, transformations and quality rules | Module code and time SQL available; integrated warehouse design to finalize |
| Python end-to-end implementation | Acquisition/reference inputs → ETL → data store → application | Modules migrated; shared 2025 ETL tested on synthetic data and the actual Jan Green source; full run, store and app integration pending |
| GitHub repository | Readable code and notebooks with genuine team contributions | Migration files prepared; remote publication tracked separately |
| README instructions | Environment, data access, exact run order and limitations | Included in this migration |
| Cloud credentials separately | Minimum necessary access details in the Canvas note requested by the instructor | Submit at hand-in; never commit real credentials |
| Live presentation and demo | Background, sources/procurement, implemented technologies, quality/licensing/scalability, conclusions/future work | Proposal references retained; final findings/demo still to produce |
| Prior notebook/slide submission requirements | Check the current Canvas submission fields for `.ipynb`, slide format and page limit | Confirm against the latest assignment page before submission |

Before claiming end-to-end completion:

1. Run the shared ETL on one actual source month and reconcile each owner's outputs.
2. Run the agreed project scope with saved source hashes and quality counts.
3. Load the data store with duplicate-safe keys; validate query results against Parquet.
4. Complete A/B/C and joint analyses with documented sample sizes and comparisons.
5. Connect the real interface to those queries; demonstrate filters and useful outputs.
6. Reproduce setup on a teammate's machine using only README + authorized data/secrets.
7. Measure runtime, memory, storage and query latency before quoting resource/cost estimates.
8. Confirm instructor access to the repository and required data. Every member participates.

## Data-volume requirement

The earlier rubric requires a source dataset of at least 1 GB. The reviewed 42
Yellow/Green files together contain 1,432,696,813 bytes; the 24 files for 2025 alone
contain 844,433,216 bytes. Therefore the current **2025-only joint pilot does not
establish that the final joint analysis meets the 1 GB source requirement**. Extend
and validate the weather/fare integration for the agreed 2026 months, or agree a
different qualifying scope with the instructor. Do not count derived columns,
duplicate exports or multiple copies toward original source size.
