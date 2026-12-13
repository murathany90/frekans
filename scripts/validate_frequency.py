from __future__ import annotations

import argparse
import json
import struct
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.normalize_frequency import (
    ACTIVE_STATUSES, ENCODING, ENCODING_BASE_HZ, ENCODING_SCALE, MISSING_SENTINEL,
    NETZTRANSPARENZ_TIMEZONE, TEIAS_TIMEZONE, expected_seconds_for_local_day,
    iter_meta_files, legacy_ordinal_start, local_day_start_utc, quality_score, read_frequency_i16,
    source_year_record, status_for_quality,
)


def validate_day(meta_path: Path, meta: dict, issues: list[str]) -> int | None:
    """Check physical counts independently of manifest and metadata claims."""
    source, day = meta["source"], meta["localDate"]
    label = f"{source} {day}"
    local_day = date.fromisoformat(day)
    timezone = {"teias": TEIAS_TIMEZONE, "netztransparenz": NETZTRANSPARENZ_TIMEZONE}[source]
    expected = expected_seconds_for_local_day(local_day, timezone)
    stem = local_day.strftime("%Y%m%d")
    if meta_path.parts[-4:] != (source, stem[:4], stem[4:6], f"{stem}.meta.json"):
        issues.append(f"Metadata path mismatch for {label}: {meta_path}")
    binary = meta_path.with_name(f"{stem}.frequency.i16")
    if not binary.is_file():
        issues.append(f"Missing binary for {label}")
        return None
    size = binary.stat().st_size
    if size != expected * 2:
        issues.append(f"Unexpected binary size for {label}: {size} != {expected * 2}")
        return None
    samples = read_frequency_i16(binary)
    missing = samples.count(MISSING_SENTINEL)
    valid = expected - missing
    score = quality_score(expected, valid, meta["duplicateSamples"], meta["invalidRows"], meta["invalidFrequencySamples"])
    checks = {
        "timezone": timezone, "startUtc": local_day_start_utc(local_day, timezone),
        "encoding": ENCODING, "sampleIntervalSeconds": 1, "expectedSamples": expected,
        "validSamples": valid, "missingSamples": missing,
        "qualityScore": score, "status": status_for_quality(score, valid, expected),
    }
    if "normalizedRecordCount" in meta:
        checks.update(recordCount=valid, normalizedRecordCount=valid, coveragePercent=round(100 * valid / expected, 6))
        if valid:
            start = datetime.fromisoformat(checks["startUtc"])
            first = next(i for i, sample in enumerate(samples) if sample != MISSING_SENTINEL)
            last = expected - 1 - next(i for i, sample in enumerate(reversed(samples)) if sample != MISSING_SENTINEL)
            checks.update(
                firstTimestampUtc=(start + timedelta(seconds=first)).isoformat().replace("+00:00", "Z"),
                lastTimestampUtc=(start + timedelta(seconds=last)).isoformat().replace("+00:00", "Z"),
                rawRecordCount=valid - meta["forwardFilledSeconds"] + meta["invalidRows"]
                + meta["invalidFrequencySamples"] + meta["duplicateSamples"],
            )
    for key, value in checks.items():
        if meta.get(key) != value:
            issues.append(f"Incorrect {key} for {label}: {meta.get(key)} != {value}")
    if valid:
        raw = samples if not missing else [v for v in samples if v != MISSING_SENTINEL]
        stats = {"averageHz": sum(raw) / valid, "minimumHz": min(raw), "maximumHz": max(raw)}
        for key, code in stats.items():
            measured = ENCODING_BASE_HZ + code / ENCODING_SCALE
            value = meta.get(key)
            if not isinstance(value, (int, float)) or not abs(measured - value) <= 0.5 / ENCODING_SCALE + 1e-10:
                issues.append(f"Binary {key} mismatch for {label}: {value} != {measured}")
    elif any(meta.get(k) is not None for k in ("minimumHz", "maximumHz", "averageHz")):
        issues.append(f"Non-empty statistics without valid samples for {label}")
    # Old three-column TEIAS files sometimes had the ordinal read as Hz.
    return legacy_ordinal_start(struct.pack("<55h", *samples[:55])) if source == "teias" else None


def validate_data_root(data_root: Path) -> dict:
    issues, warnings = [], []
    from scripts.retention_manager import STATE_FILE, expired_files, load_cutoff
    if (data_root / STATE_FILE).exists():
        try:
            expired = expired_files(data_root, load_cutoff(data_root))
            if expired:
                issues.append(f"{len(expired)} archive files are outside the retained date range")
        except (OSError, ValueError, KeyError, TypeError) as error:
            issues.append(f"Invalid retention state: {error}")
    total_bytes = sum(p.stat().st_size for p in data_root.rglob("*") if p.is_file())

    def read_json(path: Path) -> dict:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("Expected an object")
            return value
        except (ValueError, OSError) as error:
            issues.append(f"Cannot read {path}: {error}")
            return {}

    manifest = read_json(data_root / "manifest.json")
    summary = read_json(data_root / "manifest-summary.json")
    sources = manifest.get("sources", {})
    active, excluded = {}, {}
    suspicious = []
    for path in iter_meta_files(data_root):
        meta = read_json(path)
        try:
            marker = validate_day(path, meta, issues)
            if marker is not None:
                suspicious.append(meta["localDate"])
            source, day = meta["source"], meta["localDate"]
            info = sources.get(source, {})
            active.setdefault(source, set())
            excluded.setdefault(source, set())
            if meta["status"] not in ACTIVE_STATUSES:
                excluded[source].add(day)
                if day in info.get("availableDates", []):
                    issues.append(f"Invalid active day: {source} {day}")
                else:
                    warnings.append(f"Invalid day excluded from active manifest: {source} {day}")
                continue
            active[source].add(day)
            record = info.get("days", {}).get(day, {})
            keys = ["timezone", "status", "qualityScore", "sha256", "expectedSamples", "validSamples", "sourceMethod"]
            if "averageHz" in record:  # Older manifest versions only store the average in the daily meta.
                keys.append("averageHz")
                if record.get("legacyOrdinalStart") != marker:
                    issues.append(f"Incorrect legacyOrdinalStart for {source} {day}")
            if record.get("date") != day or any(record.get(k) != meta.get(k) for k in keys):
                issues.append(f"Manifest metadata mismatch for {source} {day}")
            for kind, suffix in (("frequency", "frequency.i16"), ("minute", "minute.json"),
                                 ("hourly", "hourly.json"), ("meta", "meta.json")):
                target = path.with_name(f"{day.replace('-', '')}.{suffix}")
                relative = target.relative_to(data_root).as_posix()
                if not target.is_file():
                    issues.append(f"Missing {kind} file for {source} {day}: {relative}")
                if (record.get("files", {}).get(kind) != relative
                        or info.get("files", {}).get(day, {}).get(kind) != relative):
                    issues.append(f"Incorrect {kind} path for {source} {day}")
        except (KeyError, ValueError, TypeError, OSError) as error:
            issues.append(f"Invalid metadata {path}: {error}")
    if suspicious:
        warnings.append(f"Possible TEIAS row-number artifacts in {len(suspicious)} days "
                        f"({min(suspicious)} through {max(suspicious)}). Re-import original CSV files.")
    if not sources or set(sources) != set(active) or set(summary.get("sources", {})) != set(sources):
        issues.append("Manifest source list does not match daily metadata")
    years = sorted({int(day[:4]) for s in active for day in active[s] | excluded[s]})
    shards = {str(y): f"manifest/{y}.json" for y in years}
    if summary.get("years") != years or summary.get("shards") != shards:
        issues.append("Manifest summary years or shard paths do not match daily metadata")
    status = read_json(data_root / "status.json") if (data_root / "status.json").is_file() else {}
    for source, info in sources.items():
        dates = sorted(active.get(source, set()))
        invalid = sorted(excluded.get(source, set()))
        if (info.get("availableDates") != dates or info.get("excludedDates") != invalid
                or sorted(info.get("days", {})) != dates or sorted(info.get("files", {})) != dates
                or info.get("firstDate") != (dates[0] if dates else None)
                or info.get("latestDate") != (dates[-1] if dates else None)):
            issues.append(f"Manifest dates do not match metadata for {source}")
        brief = summary.get("sources", {}).get(source, {})
        if brief != {k: v for k, v in info.items() if k not in ("days", "files")}:
            issues.append(f"Manifest summary mismatch for {source}")
        date_keys = ("lastSuccessfulDataDate", "lastSuccessfulTeiasDataDate") if source == "teias" else (
            "lastSuccessfulNetztransparenzDataDate",
        )
        if any(key in status and status[key] != info.get("latestDate") for key in date_keys):
            issues.append(f"Status latest date mismatch for {source}")
        if (source == "netztransparenz" and "lastSuccessfulDataDate" in status.get(source, {})
                and status[source]["lastSuccessfulDataDate"] != info.get("latestDate")):
            issues.append(f"Nested status latest date mismatch for {source}")
    for year, path in shards.items():
        shard = read_json(data_root / path)
        expected_sources = {}
        for source, info in sources.items():
            record = source_year_record(info, int(year))
            if not (record["availableDates"] or record["excludedDates"]):
                continue
            expected_sources[source] = record
            index = read_json(data_root / source / year / "index.json")
            if (index.get("year") != int(year) or index.get("source") != source
                    or any(index.get(k) != record[k] for k in ("availableDates", "excludedDates", "days"))):
                issues.append(f"Source index mismatch for {source} {year}")
        if shard.get("year") != int(year) or shard.get("sources") != expected_sources:
            issues.append(f"Yearly manifest mismatch for {year}")
    return {"totalBytes": total_bytes, "issues": issues, "warnings": warnings}


def write_storage_report(result: dict) -> None:
    root = Path("reports/data_quality")
    root.mkdir(parents=True, exist_ok=True)
    mib = result["totalBytes"] / (1024 * 1024)
    lines = [
        "# Storage Report",
        "",
        f"- Data bytes: {result['totalBytes']}",
        f"- Data MiB: {mib:.2f}",
        f"- Issue count: {len(result['issues'])}",
        f"- Warning count: {len(result.get('warnings', []))}",
        "",
        "## Issues",
        "",
        "\n".join(f"- {issue}" for issue in result["issues"]) or "None",
        "",
        "## Warnings",
        "",
        "\n".join(f"- {warning}" for warning in result.get("warnings", [])) or "None",
    ]
    (root / "storage_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate optimized frequency data files.")
    parser.add_argument("--data-root", default="data")
    args = parser.parse_args()
    result = validate_data_root(Path(args.data_root))
    write_storage_report(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
