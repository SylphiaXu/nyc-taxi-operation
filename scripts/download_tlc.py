"""Download reviewed source filenames from the official TLC manifest."""
import argparse
import csv
import hashlib
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year', choices=['2025', '2026'], default='2025')
    parser.add_argument('--service', choices=['yellow', 'green', 'both'], default='both')
    parser.add_argument('--month', help='Optional month 01-12; start with a pilot month')
    args = parser.parse_args()
    if args.month and not re.fullmatch('0[1-9]|1[0-2]', args.month):
        parser.error('--month must be 01-12')
    target = ROOT/'data/raw/tlc'
    target.mkdir(parents=True, exist_ok=True)
    with (ROOT/'data/manifests/tlc_sources.csv').open(encoding='utf-8-sig',newline='') as f:
        records = list(csv.DictReader(f))
    for rec in records:
        name = rec['filename']
        match = re.fullmatch(r'(yellow|green)_tripdata_(202[56])-(\d{2})\.parquet', name)
        if not match or match[2] != args.year or args.service not in ['both', match[1]] or args.month and match[3] != args.month:
            continue
        url = rec['source_url']
        if urlparse(url).scheme != 'https' or urlparse(url).hostname != 'd37ci6vzurychx.cloudfront.net':
            raise ValueError('Source URL is outside the reviewed official TLC download host')
        dest = target/name
        expected = int(rec['bytes'])
        # An existing file is not silently trusted only because its size matches.
        if dest.exists():
            raise FileExistsError(f'{dest} already exists; verify it against the QA SHA256 before reusing it')
        temporary = dest.with_suffix('.parquet.download')
        with urlopen(url, timeout=120) as src, temporary.open('wb') as out:
            while chunk := src.read(1024*1024):
                out.write(chunk)
        if temporary.stat().st_size != expected:
            raise ValueError(f'{name}: source size changed; review the manifest before processing')
        temporary.replace(dest)
        print(name, dest.stat().st_size, flush=True)


if __name__ == '__main__':
    main()
