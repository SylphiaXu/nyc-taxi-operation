# Earlier material

These files are retained for traceability and are not the production entry points.
The early demos use Manhattan scenarios and a 180-minute cutoff; the current project
uses all source areas and a default 360-minute duration review threshold. Do not
reuse their result JSON as findings for the expanded project.

The calendar builder produces a 36-column source table. The reviewed analysis
calendar has 32 columns and explicit no-holiday/no-event labels. Use the canonical
data/reference/calendar.csv, or scripts/rebuild_calendar.py to rebuild and normalize.
Weather repair/join utilities are historical; use src.etl.weather and
src.etl.fare_weather for the currently reviewed 2025 workflow.
