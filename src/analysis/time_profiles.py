"""Produce descriptive time profiles from the reviewed citywide hourly table."""
import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def time_profile(summary, year=2025):
    dates = pd.to_datetime(summary['date'])
    selected = summary.loc[summary['eligible_for_hourly_analysis'].eq(True) & dates.dt.year.eq(year)]
    if selected.empty:
        raise ValueError('No eligible hours in the requested year')
    profile = selected.groupby(['service_type','day_type','pickup_hour'], as_index=False).agg(
        total_trips=('trip_count','sum'), eligible_hours=('hour_start_utc','size'),
        duration_sum=('duration_minutes_sum','sum'), duration_n=('duration_trip_count','sum'),
    )
    profile['avg_trips_per_hour'] = profile.total_trips / profile.eligible_hours
    profile['avg_trip_duration_minutes'] = profile.duration_sum / profile.duration_n.where(profile.duration_n.gt(0))
    return profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT/'data/processed/time/time_hourly_summary.csv')
    parser.add_argument('--year', type=int, default=2025)
    parser.add_argument('--output', type=Path, default=ROOT/'outputs/time/hourly_profile.csv')
    args = parser.parse_args()
    result = time_profile(pd.read_csv(args.input, encoding='utf-8-sig'), args.year)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output, index=False)
    print(args.output)


if __name__ == '__main__':
    main()
