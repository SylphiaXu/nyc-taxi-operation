# Drive-to-repository migration

Inspected: 2026-11-25. Source Drive content is retained unchanged.

| Drive location | Repository destination / handling |
|---|---|
| `03_Code` | Earlier Manhattan examples retained under `archive/early_demos/` |
| `02_Data/cleaned data/Time` | `src/etl/time.py`, time notebook, canonical calendar, dictionaries and supplied quality reports |
| `02_Data/cleaned data/Zones/LOCATION_CLEANING.zip` | `src/etl/zones.py`, zone lookup/boundaries and supplied quality reports |
| `02_Data/cleaned data/Weather` | Current fare/weather code, handoff, reports; old join/repair utilities archived |
| `02_Data/NYC_Weather_2025_2026` | Acquisition script, grid mapping and source provenance; large data remains in Drive |
| Calendar source package | Original builder archived; reviewed seed tables included; normalization helper added |
| `04_Presentation` | Existing files indexed below; no proposal draft relabeled as final |
| `01_Proposal_and_Planning` | No direct files returned by the inspected folder listing |

Adaptations: package-relative imports, repository-relative paths, a cross-platform
weather download option fix, correct source-count checks for selected time ranges,
a batch integration entry point, shared time-profile function and executable tests.
The original Drive files were not changed or deleted. A local actual January 2025 Green pilot was rerun to validate the adapted entry points.

Important limitations discovered:

- The supplied spatial ZIP has code/reference/quality reports, not its 42 cleaned trip outputs.
- C's audited weather/fare join is 2025-only; A and B retain the wider source period.
- Early demos have a narrower geography and 180-minute cutoff; they are not current results.
- No implemented database loader or final application was present in the inspected source folders.
- The canonical analysis calendar differs from the older source builder output; both are named explicitly.

`data/manifests/drive_inventory.json` records inspected direct children. Large raw-file
subfolders and individual time shards were not all re-downloaded; their existing
manifests are retained. This migration is not an assertion that every Drive artifact
has been fully rerun or independently verified.

## Presentation references

- [Working group slide deck supplied by the team](https://docs.google.com/presentation/d/1UWAt-KBTKlXG21RgHBAxb_VZWym1pMZ6UFt4fjY1FJw/edit)
- [Existing presentation folder](https://drive.google.com/drive/folders/10lk9fZVusnKNcoOzsY7vN6X99Bund1Wp)
- Existing drafts: `Proposal_Addendum_MVP_Team.pptx`, `Member_C_P8-P10.pptx`, `Member_C_Speaker_Notes.md`.

These remain in Drive. Ownership and dates in the inventory refer to files, not proof
that an old slide's team division or technical claims remain current.
