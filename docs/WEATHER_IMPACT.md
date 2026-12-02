# Weather impact on NYC taxi trips

## Question and data

How do recorded pickup rates, base fares and in-taxi duration differ across zones during comparable weather and reference hours? The Streamlit weather tab lets the reader run that comparison for the dashboard filters or a 2025 Yellow taxi example.

| Team contribution | Role in the analysis |
| --- | --- |
| A's warehouse and calendar | The loaded trip months determine where we can compare. NYC local pickup hour and calendar day type define the time strata. Both repeated fall-back clock hours follow the warehouse's exclusion rule. |
| B's pickup zones and aggregates | TLC pickup zones connect recorded trips to weather grids. Zone-hour counts and valid-fare and valid-duration sums provide the outcomes. B's zone geometry is used in the map. |
| C's weather and fare analysis | Hourly ERA5 weather identifies each cohort. The matched estimates, plots and CSV use the shared valid base-fare and duration fields. |

The reviewed 2025 weather covers January through December. The checked extension covers January through September 2026 once it is loaded into the warehouse. ERA5 weather is shared by nearby zones through eight grid locations. The mapped changes reflect recorded taxi activity in each zone and the weather of its assigned grid. [Weather data and units](WEATHER_SOURCE.md) · [2026 warehouse load](handoff/README_A_2026_CN.md)

## Comparison groups

| Condition | Hourly rule | Reference |
| --- | --- | --- |
| Light rain | Rain from 0.1 to under 2.5 mm, with zero snowfall | Zero precipitation |
| Moderate rain | Rain from 2.5 to under 7.6 mm, with zero snowfall | Zero precipitation |
| Heavy rain | Rain at least 7.6 mm, with zero snowfall | Zero precipitation |
| Snowfall | Recorded snowfall above zero, including rain mixed with snow | Zero precipitation |
| Other precipitation | Positive precipitation without any of the above rain or snow conditions | Zero precipitation |
| Freezing and dry | Zero precipitation and temperature at or below 0 °C | Zero precipitation, temperature above 0 and below 30 °C, wind below 30 km/h |
| Hot and dry | Zero precipitation and temperature at or above 30 °C | Same mild, less windy reference |
| Windy and dry | Zero precipitation and wind at or above 30 km/h | Same mild, less windy reference |

**All rain** pools the three rain tiers. **Moderate or heavy rain** pools the two upper tiers to give a broader view when strictly heavy hours are sparse. These alternatives overlap the individual tiers. Temperature and wind comparisons can overlap one another and describe separate exposures. The thresholds define project comparison groups, including the wind cutoff at 30 km/h.

## How the estimates are calculated

1. Form strata by pickup zone, taxi type, local year and month, local hour and calendar day type. Each selected UTC hour enters once per loaded zone and taxi type. Retain observed hours with zero recorded pickups and report how much weather coverage is available.
2. Keep strata with both the selected weather and the reference. The pickup rate uses recorded pickups divided by zone–taxi-type hours. Standardize reference rates to the weather cohort's distribution of hours across the same strata. The map shows the percentage difference relative to the standardized reference rate.
3. Base fares and duration use separate valid-record counts. For either metric, use only the strata with valid samples on both sides, and weight the reference means by the number of valid records on the weather side. Display the difference in dollars or minutes, with the corresponding sample counts.
4. Require at least 12 matched hours on each side for an estimate, and at least 30 valid records on each side for fares or duration. A zero reference pickup rate cannot produce a percentage. Unavailable estimates appear in gray. The CSV retains observed exposure and the status for each outcome.

The map and the treemap use signed changes for color. A rectangle's area is the number of recorded pickups in matched weather hours. The ranked bars and table give values, counts and a way to check the contrast for individual zones.

## Findings from the 2025 warehouse

These examples use the full 2025 NYC Yellow taxi scope, all local pickup hours and weekdays and weekends excluding federal holidays. Each change compares the weather cohort with the standardized no-precipitation reference.

| Weather and pickup zone | Weather vs. reference pickups per zone-hour | Change in pickups per zone-hour | Mean base-fare difference | Weather / reference hours | Valid weather / reference fares |
| --- | ---: | ---: | ---: | ---: | ---: |
| Moderate or heavy rain · East Village | 172.30 vs. 150.25 | +14.68% | +$1.23 | 69 / 894 | 10,666 / 105,845 |
| Moderate or heavy rain · JFK Airport | 264.60 vs. 268.39 | −1.41% | +$0.04 | 67 / 933 | 16,571 / 229,724 |
| Snowfall · JFK Airport | 173.83 vs. 213.73 | −18.67% | −$0.28 | 139 / 1,161 | 22,684 / 236,206 |
| Snowfall · Midtown Center | 225.30 vs. 216.46 | +4.08% | +$0.07 | 144 / 1,177 | 31,112 / 272,388 |

The rain contrast differs between East Village and JFK even after matching calendar and hour. The snowfall contrast also runs in opposite directions at JFK and Midtown. Strictly heavy rain at 7.6 mm/h or above had at most five matched weather hours in any zone in this scope, below the 12-hour minimum. The broader rain comparison uses its own 2.5 mm/h threshold. [Verified case data](../reports/weather_impact/verified_cases.json)

### Map and treemap

These snapshots show the matched pickup-rate comparison for the rain example. The interactive Streamlit views also offer base fare and duration as color outcomes.

![Pickup-rate change map with East Village and JFK Airport highlighted](../reports/weather_impact/pickup_rate_map.png)

![Pickup activity treemap grouped by borough and pickup zone](../reports/weather_impact/pickup_rate_treemap.png)

## What the records can tell us

Recorded pickups measure completed activity. The data contain neither rider requests nor cancellations, pickup wait, active taxis or unserved demand. Trip duration covers the time from pickup to drop-off. Lower or higher pickup rates can reflect changes in both demand and taxis' ability to serve it. The direction can differ by zone.

Mean base-fare differences describe the trips that took place. They may reflect longer trips, slower traffic and changes in the types of trips recorded. Matching addresses the listed calendar and location dimensions. It does not identify what would have happened to the same trip under different weather or whether a shortage or price change occurred. [TLC trip fields](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) · [TLC fare rules](https://www.nyc.gov/site/tlc/passengers/taxi-fare.page)

## Reproduce the analysis

Use the team's loaded PostgreSQL warehouse. The Git repository contains code, reference files and data manifests. The raw trip Parquet files and full warehouse backups are distributed separately. [Data access](DATA_ACCESS.md) · [Warehouse walkthrough](A_DATABASE_WALKTHROUGH_CN.md)

```bash
python -m pip install -r requirements-app.txt -r requirements-analysis.txt
python -m src.database check
python -m streamlit run app/streamlit_app.py
```

In the weather tab, select **2025 Yellow taxi review example**, choose **Moderate or heavy rain**, and run the comparison. **Use dashboard filters** applies the active date, pickup-hour, day-type, taxi-type and zone choices. The weather comparison uses its own chosen condition and reference.

Full-year requests use the loaded zone-hour data. Large selections across both taxi types and all hours can take longer than a single zone, month or time window.

Run [the weather impact notebook](../notebooks/04_weather_impact.ipynb) for the documented filters and selected zone comparisons. [Verified cases](../reports/weather_impact/verified_cases.json)
