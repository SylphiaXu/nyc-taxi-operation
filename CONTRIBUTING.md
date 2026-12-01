# Working together

All three members contribute to one repository through their own GitHub accounts.
The repository owner invites the other two under Settings → Collaborators → Add people.
For a private repository, the instructor also needs access if the course requires it.

| Owner | Main analytical perspective | Shared engineering responsibility |
|---|---|---|
| A | Time, calendar, peak shifts and holiday comparisons | PostgreSQL schema/loading, time transformation and database reconciliation |
| B | Pickup zones, destinations, OD and distance | Spatial validation, shared aggregation/query functions and OD extensions |
| C | Weather associations and fare distributions | Weather mapping, fare-quality rules, application integration and demo |

Each owner is responsible for understanding their data, producing an executable
notebook, checking results and explaining findings. Database/application work is
shared during integration; it does not replace the analytical responsibility above.

## Holiday handoff before the December 5 presentation

Follow the [current staged delivery plan](docs/handoff/TEAM_EXECUTION_CN.md).
While A is available before November 29, A prioritizes the shared ETL, an initial
working PostgreSQL database and basic Python/SQL queries. A owns the initial
warehouse and handoff; B extends analytical queries and spatial/OD outputs, while
C connects the frontend and validates the
weather/fare behavior. Each member still develops and explains their own analytical
perspective. This sequence replaces the earlier plan that left the initial database
until B returned.

The implemented database interface and loading steps are documented in
[A's database walkthrough](docs/A_DATABASE_WALKTHROUGH_CN.md). Each teammate can
load the same checksummed bundle into a local database for independent work.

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


## A → B acceptance

Use [B’s starting checklist](docs/handoff/START_HERE_B_CN.md) and record both the code
version and actual filters with each sample. `check_B_handoff.py` checks files by default;
`--database` checks the receiver’s local database. The default PASS is not database proof.
Use the v2 module at `src/insights/catalog.py`; copied screenshots and the old standalone
adapter are not substitutes for matching the query’s true scope.

