"""Pickup-zone and NYC origin/destination summaries from local trip Parquet."""

import pandas as pd
import pyarrow.parquet as pq

from ..etl.time import transform


PICKUP_KEYS = ["service_type", "PULocationID"]
OD_KEYS = [*PICKUP_KEYS, "DOLocationID"]
PICKUP_METRICS = ["pickup_count", "duration_minutes_sum", "duration_sample"]
COVERAGE_COLUMNS = [
    "source_file", "service_type", "source_month", "source_rows", "eligible_days",
    "valid_pickups_in_window", "nyc_pickups", "nyc_od",
]


def summarize_spatial(trips, zones):
    nyc_ids = zones.loc[zones["is_nyc"], "LocationID"]
    pickup = trips.loc[
        trips["is_valid_pickup_time"] & trips["PULocationID"].isin(nyc_ids)
    ]
    pickups = pickup.groupby(PICKUP_KEYS, as_index=False).agg(
        pickup_count=("PULocationID", "size"),
        duration_minutes_sum=("trip_duration_minutes", "sum"),
        duration_sample=("trip_duration_minutes", "count"),
    )
    od = pickup.loc[pickup["DOLocationID"].isin(nyc_ids)]
    routes = od.groupby(OD_KEYS).size().rename("trip_count").reset_index()
    return pickups, routes


def spatial_window(paths, zones, calendar, *, start, end, hours=(0, 24), day_type=None):
    """Use local dates and hours with exclusive end bounds."""
    dates = calendar.assign(date=pd.to_datetime(calendar["date"]))
    dates = dates.loc[dates["date"].between(pd.Timestamp(start), pd.Timestamp(end), inclusive="left")]
    if day_type is not None:
        dates = dates.loc[dates["day_type"].eq(day_type)]
    months = dates.groupby(dates["date"].dt.strftime("%Y-%m"))["date_key"].agg(list)

    pickup_batches = []
    route_batches = []
    audit = []
    for path in sorted(paths):
        service, month = path.stem.split("_tripdata_")
        if month not in months:
            continue
        date_keys = months.loc[month]
        prefix = "tpep" if service == "yellow" else "lpep"
        columns = [
            f"{prefix}_pickup_datetime",
            f"{prefix}_dropoff_datetime",
            "PULocationID",
            "DOLocationID",
        ]
        source_row = 0
        window_pickups = 0
        nyc_pickups = 0
        nyc_od = 0
        with pq.ParquetFile(path) as source:
            for batch in source.iter_batches(batch_size=250_000, columns=columns):
                raw = batch.to_pandas(ignore_metadata=True)
                local_hour = raw[columns[0]].dt.hour
                in_hours = raw.loc[local_hour.between(*hours, inclusive="left")]
                trips = transform(in_hours, service, path.name, month, source_row)
                trips["source_row_number"] = source_row + in_hours.index.to_numpy(dtype="uint32")
                source_row += batch.num_rows
                selected = trips.loc[trips["pickup_date_key"].isin(date_keys)]
                pickups, routes = summarize_spatial(selected, zones)
                pickup_batches.append(pickups)
                route_batches.append(routes)
                window_pickups += int(selected["is_valid_pickup_time"].sum())
                nyc_pickups += int(pickups["pickup_count"].sum())
                nyc_od += int(routes["trip_count"].sum())

        audit.append({
            "source_file": path.name,
            "service_type": service,
            "source_month": month,
            "source_rows": source_row,
            "eligible_days": len(date_keys),
            "valid_pickups_in_window": window_pickups,
            "nyc_pickups": nyc_pickups,
            "nyc_od": nyc_od,
        })

    coverage = pd.DataFrame(audit, columns=COVERAGE_COLUMNS)
    if pickup_batches:
        pickups = pd.concat(pickup_batches).groupby(PICKUP_KEYS, as_index=False)[PICKUP_METRICS].sum()
        routes = pd.concat(route_batches).groupby(OD_KEYS, as_index=False)["trip_count"].sum()
    else:
        pickups = pd.DataFrame(columns=PICKUP_KEYS + PICKUP_METRICS)
        routes = pd.DataFrame(columns=OD_KEYS + ["trip_count"])
    labels = zones.set_index("LocationID")
    pickups["pu_zone"] = pickups["PULocationID"].map(labels["Zone"])
    pickups["pu_borough"] = pickups["PULocationID"].map(labels["Borough"])
    pickups["eligible_days"] = pickups["service_type"].map(
        coverage.groupby("service_type")["eligible_days"].sum()
    )
    pickups["pickups_per_day"] = pickups["pickup_count"] / pickups["eligible_days"]
    pickups["avg_duration_minutes"] = pickups["duration_minutes_sum"] / pickups["duration_sample"].where(
        pickups["duration_sample"].gt(0)
    )
    return pickups, routes, coverage


def top_destinations(routes, zones, *, service, origin_id, limit=5):
    selected = routes.loc[
        routes["service_type"].eq(service) & routes["PULocationID"].eq(origin_id)
    ].copy()
    labels = zones.set_index("LocationID")
    selected["do_zone"] = selected["DOLocationID"].map(labels["Zone"])
    selected["do_borough"] = selected["DOLocationID"].map(labels["Borough"])
    selected["od_sample"] = selected["trip_count"].sum()
    selected["destination_share"] = selected["trip_count"] / selected["od_sample"]
    return selected.sort_values(["trip_count", "DOLocationID"], ascending=[False, True]).head(limit)
