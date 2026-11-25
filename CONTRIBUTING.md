# Working together

All three members contribute to one repository through their own GitHub accounts.
The repository owner invites the other two under Settings → Collaborators → Add people.
For a private repository, the instructor also needs access if the course requires it.

| Owner | Main analytical perspective | Shared engineering responsibility |
|---|---|---|
| A | Time, calendar, peak shifts and holiday comparisons | Time transformation, common row key, integrated pipeline checks |
| B | Pickup zones, destinations, OD and distance | Spatial validation, warehouse schema/loading and spatial query checks |
| C | Weather associations and fare distributions | Weather mapping, fare-quality rules, application integration and demo |

Each owner is responsible for understanding their data, producing an executable
notebook, checking results and explaining findings. Database/application work is
shared during integration; it does not replace the analytical responsibility above.

## Holiday handoff before the December 5 presentation

Follow the [current staged delivery plan](docs/SCHEDULE_2026-12-05_CN.md).
While A is available before November 29, A prioritizes the shared ETL, an initial
working PostgreSQL database and basic Python/SQL queries. B then takes over ongoing
database work and spatial queries; C connects the frontend and validates the
weather/fare behavior. Each member still develops and explains their own analytical
perspective. This sequence replaces the earlier plan that left the initial database
until B returned.

## Small, reviewable changes

1. Pull the latest `main` before starting.
2. Use a branch such as `analysis/time`, `analysis/space`, or `analysis/weather-fares`.
3. Change your own module/notebook. Propose shared schema changes before using them.
4. Run `python -m pytest tests -q`; run your changed notebook on its stated input.
5. Commit with your own configured Git name/email, then open a pull request.
6. Have another member check the assumptions and output before merging.

Do not fabricate historical commits for work done in Drive. The initial import is
one snapshot; later genuine commits and reviews document the collaboration.

## Shared contract

- Use repository-relative paths and CLI parameters; no personal desktop paths.
- Keep `(source_file, source_row_number)` stable from the original file before sorting/filtering.
- A filtered view is acceptable for analysis, but document its exact quality masks.
- Keep source-month, service, date/time conventions and units explicit.
- Show both pickup and valid-duration/valid-fare sample sizes where applicable.
- Do not commit full trip files, local databases, tokens or notebook outputs containing secrets.
- Keep results reproducible; update README when the execution order changes.

## Definition of done for an analysis

The notebook runs from a clean kernel, names its data version and scope, reports
sample sizes and missingness, uses a fair denominator, and includes a finding
supported by the executed output. A teammate can explain the result and reproduce it.
