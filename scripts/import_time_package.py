"""Import already cleaned time results from the team's ZIP without executing its code."""
import argparse
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {'time_hourly_summary.csv', 'time_hourly_summary.parquet', 'time_exceptions.parquet'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zip', type=Path, required=True)
    args = parser.parse_args()
    target = ROOT/'data/processed/time'
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.zip) as archive:
        for name in ALLOWED:
            if name not in archive.namelist():
                raise ValueError(f'Missing expected member: {name}')
        # Only exact allowlisted basenames are extracted, never arbitrary ZIP paths.
        for name in sorted(ALLOWED):
            (target/name).write_bytes(archive.read(name))
    print(target)


if __name__ == '__main__':
    main()
