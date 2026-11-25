# Analysis notebooks

01_time_analysis.ipynb is the migrated time-analysis entry point. Import the existing
time package first; it uses the full hourly summary, not the 1,000-row field preview.

Add the spatial, weather/fare and joint-analysis notebooks here as work progresses:

| Notebook | Owner | Focus |
|---|---|---|
| 01_time_analysis.ipynb | A | Peak timing, calendar patterns, holiday comparisons |
| 02_spatial_analysis.ipynb (to add) | B | Pickup zones, destinations, OD patterns |
| 03_weather_fare_analysis.ipynb (to add) | C | Weather associations, fare distributions and quality |
| 04_joint_analysis.ipynb (to add) | A+B+C | Matched time/zone/weather comparisons |

Use the shared quality masks, show sample sizes, clear large outputs before committing,
and write conclusions only after executing the analysis. Do not overwrite another
member's notebook from an older local copy.
