"""Calculate daily and intraday context using the dashboard warehouse."""

from datetime import date

from psycopg import Error as PostgresError

from src.database.connection import connect
from src.database.queries import time_rollups
from src.services.dashboard import WeatherCoverageError, _normalize


def get_time_rows(filters, start_date, end_date, *, hours=None):
    """Return JSON-ready date/hour rows for an inclusive New York date range.

    By default, all 24 local hour labels are requested. Pass `hours` to use an
    explicit hour selection. All other analytical filters follow the dashboard.
    """
    if not isinstance(filters, dict):
        raise ValueError("Time analysis requires the applied dashboard filters.")
    active = _normalize({
        **filters, "date_start": start_date, "date_end": end_date, "hours": hours,
    })
    try:
        connection = connect()
    except (ValueError, PostgresError):
        raise RuntimeError("Check the local warehouse connection settings.") from None
    try:
        with connection as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            rows = time_rollups(
                db, start_date=date.fromisoformat(active["date_start"]),
                end_date=date.fromisoformat(active["date_end"]), services=active["service"],
                hours=active["hours"], zone_ids=active["zone_ids"], day_types=active["day_types"],
                weekdays=active["weekday_numbers"], boroughs=active["borough"],
                weather_class=active["weather_class"], nyc_only=active["nyc_only"],
            )
    except PostgresError:
        raise RuntimeError("The time analysis query could not run. Check the local warehouse setup.") from None
    if active["weather_class"] != "all" and any(not row["weather_zone_hours_complete"] for row in rows):
        raise WeatherCoverageError(
            "Weather is missing for one or more selected zone-hours. Choose all weather or a covered window."
        )
    return [{**row, "pickup_date": row["pickup_date"].isoformat()} for row in rows]
