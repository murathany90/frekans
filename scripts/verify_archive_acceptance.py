"""Read-only comparison of the latest 15 UTC days in archived TEIAS and Netztransparenz i16 data."""
from __future__ import annotations

import csv
import json
import math
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.signal import welch

ROOT = Path(__file__).resolve().parents[1]
MISSING = -32768


def read_day(source: str) -> list[tuple[datetime, Path, dict]]:
    out = []
    for mp in (ROOT / "data" / source).rglob("*.meta.json"):
        meta = json.loads(mp.read_text(encoding="utf-8"))
        if not meta.get("startUtc"):
            continue
        start = datetime.fromisoformat(meta["startUtc"].replace("Z", "+00:00")).astimezone(UTC)
        bp = mp.with_name(mp.name.replace(".meta.json", ".frequency.i16"))
        out.append((start, bp, meta))
    return out


def unpack(path: Path) -> list[int]:
    raw = path.read_bytes()
    if len(raw) % 2:
        raise ValueError(f"odd byte count: {path}")
    return list(struct.unpack("<" + "h" * (len(raw) // 2), raw))


def stats(values: list[float]) -> tuple[float | None, float | None, float | None]:
    return (min(values), max(values), sum(values) / len(values)) if values else (None, None, None)


def main() -> int:
    teias, nt = read_day("teias"), read_day("netztransparenz")
    # For each UTC calendar day select actual source files covering that instant, using metadata UTC,
    # never local date strings. At boundaries with overlapping files, prefer the latest start.
    all_days = sorted({(s + timedelta(seconds=i)).date() for s, _, m in teias + nt
                       for i in (0, int(m.get("expectedSamples", 0)) - 1) if m.get("expectedSamples", 0)})
    rows = []
    for day in reversed(all_days):
        if len(rows) >= 15:
            break
        day_start = datetime.combine(day, datetime.min.time(), UTC)
        day_end = day_start + timedelta(days=1)
        def covering(items):
            candidates = [x for x in items if x[0] < day_end and x[0] + timedelta(seconds=int(x[2].get("expectedSamples", 0))) > day_start]
            return max(candidates, key=lambda x: x[0]) if candidates else None
        a, b = covering(teias), covering(nt)
        if not a or not b or not a[1].is_file() or not b[1].is_file():
            continue
        # Stitch source-local days onto each UTC day: a single local day intersects only
        # part of the UTC day. Fill each source from whichever metadata interval covers it.
        def utc_day_samples(items):
            result = [MISSING] * 86400
            for start, path, meta in items:
                duration = int(meta.get("expectedSamples", 0))
                if start >= day_end or start + timedelta(seconds=duration) <= day_start:
                    continue
                if not path.is_file(): continue
                vals = unpack(path)
                lo = max(day_start, start); hi = min(day_end, start + timedelta(seconds=len(vals)))
                if hi <= lo: continue
                dest = int((lo-day_start).total_seconds()); src = int((lo-start).total_seconds())
                count = int((hi-lo).total_seconds())
                result[dest:dest+count] = vals[src:src+count]
            return result
        aa, bb = utc_day_samples(teias), utc_day_samples(nt)
        pairs = list(zip(aa, bb))
        n = 86400
        valid = [(x, y) for x, y in pairs if x != MISSING and y != MISSING]
        av = [50 + x / 10000 for x, _ in valid]; bv = [50 + y / 10000 for _, y in valid]
        amin, amax, amean = stats(av); bmin, bmax, bmean = stats(bv)
        diffs = [y - x for x, y in zip(av, bv)]
        corr = None
        if len(av) > 1:
            ma, mb = sum(av)/len(av), sum(bv)/len(bv)
            va = sum((x-ma)**2 for x in av); vbv = sum((y-mb)**2 for y in bv)
            if va and vbv: corr = sum((x-ma)*(y-mb) for x,y in zip(av,bv))/math.sqrt(va*vbv)
        # One-second RoCoF (Hz/s), computed only across adjacent valid timestamps.
        ra, rb = [], []
        for j in range(1, len(pairs)):
            x0,y0 = pairs[j-1]; x1,y1 = pairs[j]
            if all(v != MISSING for v in (x0,y0,x1,y1)):
                ra.append((x1-x0)/10000); rb.append((y1-y0)/10000)
        # Welch on the longest common continuous run, with up to 4096 samples
        # per Hann window and SciPy's default half-window overlap.
        psd_ratio = peak_a = peak_b = None
        runs, run = [], []
        for x, y in pairs:
            if x != MISSING and y != MISSING:
                run.append((x, y))
            elif run:
                runs.append(run)
                run = []
        if run:
            runs.append(run)
        longest = max(runs, key=len, default=[])
        if len(longest) > 1:
            xa, xb = 50 + np.asarray(longest, dtype=float).T / 10000
            fa, pa = welch(xa, fs=1.0, nperseg=min(4096, len(xa)), detrend="constant")
            fb, pb = welch(xb, fs=1.0, nperseg=min(4096, len(xb)), detrend="constant")
            peak_a = float(fa[1 + np.argmax(pa[1:])])
            peak_b = float(fb[1 + np.argmax(pb[1:])])
            area_a, area_b = np.trapezoid(pa, fa), np.trapezoid(pb, fb)
            psd_ratio = float(area_b / area_a) if area_a else None
        rows.append({
            "utc_date": day.isoformat(), "teias_local_date": a[2]["localDate"], "netz_local_date": b[2]["localDate"],
            "teias_start_utc": a[2]["startUtc"], "netz_start_utc": b[2]["startUtc"],
            "teias_expected": a[2].get("expectedSamples"), "teias_valid_meta": a[2].get("validSamples"),
            "teias_missing_meta": a[2].get("missingSamples"), "netz_expected": b[2].get("expectedSamples"),
            "netz_valid_meta": b[2].get("validSamples"), "netz_missing_meta": b[2].get("missingSamples"),
            "utc_expected_seconds": n, "paired_valid_samples": len(valid), "teias_min_hz": amin, "teias_max_hz": amax,
            "teias_mean_hz": amean, "netz_min_hz": bmin, "netz_max_hz": bmax, "netz_mean_hz": bmean,
            "mean_abs_difference_mhz": (sum(abs(d) for d in diffs)/len(diffs)*1000 if diffs else None),
            "correlation": corr, "teias_rocof_abs_max_hz_s": max(map(abs,ra), default=None),
            "netz_rocof_abs_max_hz_s": max(map(abs,rb), default=None), "welch_peak_hz_teias": peak_a,
            "welch_peak_hz_netz": peak_b, "welch_integrated_psd_ratio_netz_teias": psd_ratio,
        })
    rows.sort(key=lambda r: r["utc_date"])
    output = ROOT / "reports" / "real_data_acceptance.csv"
    output.parent.mkdir(exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["utc_date"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} UTC-day rows to {output.relative_to(ROOT)}")
    for r in rows:
        print(r["utc_date"], r["paired_valid_samples"], r["correlation"])
    return 0 if len(rows) == 15 else 1


if __name__ == "__main__":
    raise SystemExit(main())
