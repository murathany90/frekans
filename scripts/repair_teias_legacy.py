"""Repair TEIAS legacy ordinal corruption only from the original matching CSV.

Run from repository root: python scripts/repair_teias_legacy.py
Existing report rows are retained so interrupted runs can resume.
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.fetch_teias import unpack_if_zip
from scripts.normalize_frequency import (MISSING_SENTINEL, build_manifest, legacy_ordinal_start,
    parse_teias_csv, read_frequency_i16, write_day_outputs)

FIELDS = ['date', 'marker_start', 'result', 'old_valid', 'new_valid', 'changed_samples', 'source_sha256', 'detail']
_lock = threading.Lock()
_last_request = 0.0
_halt = threading.Event()

def check_url(url):
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname != 'webim.teias.gov.tr'
            or parts.username is not None or parts.password is not None or parts.port not in (None, 443)):
        raise ValueError('source URL must use HTTPS on webim.teias.gov.tr')

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def inventory(root):
    result = []
    for path in sorted((root / 'teias').glob('20??/[01][0-9]/*.frequency.i16')):
        with path.open('rb') as f:
            marker = legacy_ordinal_start(f.read(110))
        if marker is not None:
            meta_path = path.with_name(path.name.replace('.frequency.i16', '.meta.json'))
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            result.append((path, marker, meta))
    return result

def fetch(url, delay, timeout):
    global _last_request
    check_url(url)
    # Serialize request starts, including retries, to keep a predictable rate.
    with _lock:
        if _halt.is_set():
            raise RuntimeError('stopped after server rate-limit or service-unavailable response')
        time.sleep(max(0, _last_request + delay - time.monotonic()))
        _last_request = time.monotonic()
    try:
        with build_opener(SafeRedirect()).open(Request(url, headers={'User-Agent': 'zfrekans-rapor-data-bot/1.0'}), timeout=timeout) as response:
            check_url(response.geturl())
            return unpack_if_zip(response.read()), response.status
    except HTTPError as exc:
        if exc.code in (429, 503):
            _halt.set()
        raise

def local_source(directory, local_date, expected_hash):
    if directory is None:
        return None
    stem = local_date.replace('-', '')
    for path in sorted(directory.rglob('*')):
        if path.is_file() and path.suffix.lower() in ('.csv', '.zip', '.txt') and (stem in path.name or local_date in path.name):
            try:
                raw = unpack_if_zip(path.read_bytes())
                if hashlib.sha256(raw).hexdigest() == expected_hash:
                    return raw
            except (OSError, ValueError):
                continue
    return None

def prepare(item, delay, timeout, local_dir=None):
    path, marker, meta = item
    row = dict(date=meta['localDate'], marker_start=marker, result='failed', old_valid='', new_valid='', changed_samples='', source_sha256=meta.get('sha256', ''), detail='')
    try:
        old = read_frequency_i16(path)
        row['old_valid'] = sum(v != MISSING_SENTINEL for v in old)
        raw = local_source(local_dir, meta['localDate'], meta['sha256'])
        if raw is None:
            raw, status = fetch(meta['sourceUrl'], delay, timeout)
        else:
            status = meta.get('httpStatus', 200)
        package = parse_teias_csv(raw, source_url=meta['sourceUrl'], http_status=status, fallback_date=meta['localDate'])
        if package.sha256 != meta['sha256']:
            raise ValueError('source SHA-256 does not match existing metadata')
        if package.local_date != meta['localDate'] or len(package.encoded) != len(old):
            raise ValueError('source date or sample count mismatch')
        if package.valid_samples == 0 or legacy_ordinal_start(package.encoded.tobytes()[:110]) is not None:
            raise ValueError('source did not yield usable repaired samples')
        if package.valid_samples < row['old_valid']:
            raise ValueError('reparsed source has fewer valid samples than existing binary')
        changed = [i for i, (a, b) in enumerate(zip(old, package.encoded)) if a != b]
        outside = [i for i in changed if not marker <= i < marker + 9]
        unsafe = [i for i in outside if old[i] != MISSING_SENTINEL
                  or package.encoded[i] == MISSING_SENTINEL
                  or -10000 <= package.encoded[i] <= 10000]
        if unsafe:
            raise ValueError(f'{len(unsafe)} unsafe changed samples outside signature window; first second {unsafe[0]}')
        row.update(result='repaired', new_valid=package.valid_samples,
                   changed_samples=len(changed))
        if outside:
            row['detail'] = 'recovered outside 49–51 Hz: ' + ', '.join(
                f'second {i} = {50 + package.encoded[i] / 10000:.4f} Hz' for i in outside)
        return row, package
    except Exception as exc:
        row['detail'] = f'{type(exc).__name__}: {exc}'
        return row, None

def write_report(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: r['date']))
    temporary.replace(path)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-root', type=Path, default=Path('data'))
    p.add_argument('--report', type=Path, default=Path('reports/teias_legacy_repair.csv'))
    p.add_argument('--workers', type=int, default=3, choices=range(1, 6))
    p.add_argument('--delay', type=float, default=1.0)
    p.add_argument('--timeout', type=int, default=45)
    p.add_argument('--local-dir', type=Path, help='search matching dated CSV/ZIP files before downloading')
    args = p.parse_args()
    if args.delay < 1:
        p.error('delay must be at least one second')
    rows = {}
    if args.report.exists():
        with args.report.open(encoding='utf-8', newline='') as f:
            rows = {r['date']: r for r in csv.DictReader(f)}
    items = inventory(args.data_root)
    for _, marker, meta in items:
        rows[meta['localDate']] = dict(date=meta['localDate'], marker_start=marker, result='pending', old_valid='', new_valid='', changed_samples='', source_sha256=meta.get('sha256', ''), detail='')
    write_report(args.report, rows)
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(prepare, item, args.delay, args.timeout, args.local_dir) for item in items]
            for future in as_completed(futures):
                row, package = future.result()
                if package is not None:
                    try:
                        write_day_outputs(package, args.data_root)
                    except Exception as exc:
                        row.update(result='failed', detail=f'write error: {exc}')
                rows[row['date']] = row
                write_report(args.report, rows)
                print(row['date'], row['result'], row['detail'], flush=True)
    finally:
        build_manifest(args.data_root)
    print('remaining signatures:', len(inventory(args.data_root)), flush=True)

if __name__ == '__main__':
    main()
