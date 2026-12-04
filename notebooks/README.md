# Analysis notebooks

01_time_analysis.ipynb is the migrated time-analysis entry point. Import the existing
time package first; it uses the full hourly summary, not the 1,000-row field preview.

Add the spatial, weather/fare and joint-analysis notebooks here as work progresses:

| Notebook | Owner | Focus |
|---|---|---|
| 01_time_analysis.ipynb | A | Peak timing, calendar patterns, holiday comparisons |
| 02_spatial_analysis.ipynb | B | Pickup zones, destinations, OD patterns |
| [04_weather_impact.ipynb](04_weather_impact.ipynb) | C | Matched time and zone comparisons of pickup rates, base fares and duration across weather conditions |

Use the shared quality masks, show sample sizes, clear large outputs before committing,
and write conclusions only after executing the analysis. Do not overwrite another
member's notebook from an older local copy.
