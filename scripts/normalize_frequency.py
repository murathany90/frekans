from __future__ import annotations

import csv
import hashlib
import json
import math
import struct
import sys
from array import array
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from statistics import pstdev
from typing import Iterable
from zoneinfo import ZoneInfo

MISSING_SENTINEL = -32768
ENCODING_BASE_HZ = 50.0
ENCODING_SCALE = 10000
TEIAS_TIMEZONE = "Europe/Istanbul"
NETZTRANSPARENZ_TIMEZONE = "Europe/Berlin"
SOURCE_LABELS = {
    "teias": "TEİAŞ",
    "netztransparenz": "Netztransparenz",
}
ACTIVE_STATUSES = {"complete", "partial", "critical"}
ENCODING = {
    "type": "int16-le",
    "baseHz": ENCODING_BASE_HZ,
    "scale": ENCODING_SCALE,
    "missingValue": MISSING_SENTINEL,
}
LEGACY_ORDINAL_SIGNATURE = struct.pack("<9h", *([MISSING_SENTINEL] * 3 + [-10000, 0, 10000] + [MISSING_SENTINEL] * 3))


def legacy_ordinal_start(prefix: bytes) -> int | None:
    """Old TEIAS ordinals 46–54 appeared at second 45 or 46, depending on the counter origin."""
    return next((i for i in (45, 46) if prefix.startswith(LEGACY_ORDINAL_SIGNATURE, i * 2)), None)


@dataclass
class DayPackage:
    source: str
    local_date: str
    timezone: str
    source_url: str
    downloaded_at_utc: str
    http_status: int
    source_size: int
    sha256: str
    parsed_rows: int
    valid_samples: int
    expected_samples: int
    missing_samples: int
    duplicate_samples: int
    invalid_rows: int
    invalid_frequency_samples: int
    minimum_hz: float
    maximum_hz: float
    average_hz: float
    quality_score: int
    status: str
    encoded: array
    minute: list[dict]
    hourly: list[dict]
    meta: dict


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_frequency(raw: object) -> float:
    if raw is None:
        return math.nan
    text = str(raw).strip().replace("\ufeff", "").replace(" ", "")
    if not text:
        return math.nan
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return math.nan


def normalize_date(raw: object) -> str:
    text = str(raw or "").strip()
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def time_to_second(raw: object) -> int:
    text = str(raw or "").strip()
    try:
        parts = text.split(":")
        if len(parts) != 3:
            return -1
        hour, minute, second = (int(parts[0]), int(parts[1]), math.floor(float(parts[2])))
    except (ValueError, OverflowError):
        return -1
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return -1
    return hour * 3600 + minute * 60 + second


def expected_seconds_for_local_day(local_day: date, timezone_name: str) -> int:
    tz = ZoneInfo(timezone_name)
    start = datetime.combine(local_day, time.min, tzinfo=tz)
    end = datetime.combine(local_day + timedelta(days=1), time.min, tzinfo=tz)
    return int((end.astimezone(UTC) - start.astimezone(UTC)).total_seconds())


def local_day_start_utc(local_day: date, timezone_name: str) -> str:
    tz = ZoneInfo(timezone_name)
    start = datetime.combine(local_day, time.min, tzinfo=tz)
    return start.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def local_to_utc_iso(local_date: str, local_time: str, timezone_name: str, *, fold: int = 0) -> str:
    day = datetime.strptime(local_date, "%Y-%m-%d").date()
    second = time_to_second(local_time)
    if second < 0:
        raise ValueError(f"Invalid local time: {local_time}")
    tz = ZoneInfo(timezone_name)
    local_dt = (datetime.combine(day, time.min, tzinfo=tz) + timedelta(seconds=second)).replace(fold=fold)
    instant = local_dt.astimezone(UTC)
    if instant.astimezone(tz) != local_dt:
        raise ValueError(f"Nonexistent local time: {local_date} {local_time} in {timezone_name}")
    return instant.isoformat().replace("+00:00", "Z")


def is_encodable_frequency(value: float) -> bool:
    """The most negative int16 code is reserved exclusively for missing data."""
    return math.isfinite(value) and abs(value - ENCODING_BASE_HZ) * ENCODING_SCALE < 32767.5


def encode_frequency_array(values: Iterable[float | None]) -> array:
    encoded = array("h")
    for value in values:
        if value is None or not math.isfinite(float(value)):
            encoded.append(MISSING_SENTINEL)
            continue
        if not is_encodable_frequency(float(value)):
            raise ValueError(f"Frequency value out of int16 encoding range: {value}")
        raw = round((float(value) - ENCODING_BASE_HZ) * ENCODING_SCALE)
        encoded.append(raw)
    return encoded


def decode_frequency_array(values: Iterable[int]) -> list[float | None]:
    decoded: list[float | None] = []
    for value in values:
        if int(value) == MISSING_SENTINEL:
            decoded.append(None)
        else:
            decoded.append(ENCODING_BASE_HZ + int(value) / ENCODING_SCALE)
    return decoded


def encoded_to_floats(values: Iterable[int]) -> list[float]:
    return [math.nan if int(v) == MISSING_SENTINEL else ENCODING_BASE_HZ + int(v) / ENCODING_SCALE for v in values]


def read_frequency_i16(path: Path) -> array:
    data = array("h")
    with path.open("rb") as handle:
        data.frombytes(handle.read())
    if sys.byteorder != "little":
        data.byteswap()
    return data


def write_frequency_i16(path: Path, encoded: array) -> None:
    if encoded.typecode != "h" or encoded.itemsize != 2:
        raise ValueError("Expected signed 16-bit frequency samples")
    if sys.byteorder != "little":
        encoded = encoded[:]
        encoded.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(encoded.tobytes())


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def stats_for_values(values: list[float]) -> dict:
    clean = [v for v in values if math.isfinite(v)]
    if not clean:
        return {
            "validSamples": 0,
            "averageHz": None,
            "minimumHz": None,
            "maximumHz": None,
            "standardDeviationHz": None,
            "meanAbsoluteDeviationFrom50Mhz": None,
        }
    return {
        "validSamples": len(clean),
        "averageHz": sum(clean) / len(clean),
        "minimumHz": min(clean),
        "maximumHz": max(clean),
        "standardDeviationHz": pstdev(clean) if len(clean) > 1 else 0.0,
        "meanAbsoluteDeviationFrom50Mhz": sum(abs(v - ENCODING_BASE_HZ) * 1000 for v in clean) / len(clean),
    }


def build_minute_rows(values: list[float], expected_samples: int) -> list[dict]:
    rows: list[dict] = []
    minute_count = math.ceil(expected_samples / 60)
    for minute_index in range(minute_count):
        start = minute_index * 60
        end = min(expected_samples, start + 60)
        stats = stats_for_values(values[start:end])
        rows.append(
            {
                "minute": minute_index,
                "averageHz": stats["averageHz"],
                "minimumHz": stats["minimumHz"],
                "maximumHz": stats["maximumHz"],
                "validSamples": stats["validSamples"],
            }
        )
    return rows


def build_hourly_rows(values: list[float], expected_samples: int) -> list[dict]:
    rows: list[dict] = []
    hour_count = math.ceil(expected_samples / 3600)
    for hour_index in range(hour_count):
        start = hour_index * 3600
        end = min(expected_samples, start + 3600)
        stats = stats_for_values(values[start:end])
        rows.append({"hour": hour_index, **stats})
    return rows


def quality_score(expected: int, valid: int, duplicates: int, invalid_rows: int, invalid_frequency: int) -> int:
    if expected <= 0:
        return 0
    missing = max(0, expected - valid)
    penalty = 100 * (missing / expected)
    penalty += min(30, duplicates * 0.02)
    penalty += min(30, invalid_rows * 0.05)
    penalty += min(30, invalid_frequency * 0.2)
    return max(0, min(100, round(100 - penalty)))


def status_for_quality(score: int, valid: int, expected: int) -> str:
    if valid <= 0:
        return "invalid"
    if score >= 95 and valid == expected:
        return "complete"
    if score >= 80:
        return "partial"
    return "critical"


def build_day_package(
    *,
    source: str,
    local_date: date,
    timezone_name: str,
    samples_by_second: dict[int, float],
    source_url: str,
    sha256: str,
    downloaded_at_utc: str,
    http_status: int,
    source_size: int,
    duplicate_samples: int,
    parsed_rows: int,
    invalid_rows: int,
    invalid_frequency_samples: int,
) -> DayPackage:
    expected = expected_seconds_for_local_day(local_date, timezone_name)
    values = [math.nan] * expected
    valid = 0
    for second, frequency in sorted(samples_by_second.items()):
        if not 0 <= second < expected:
            invalid_rows += 1
        elif not is_encodable_frequency(frequency):
            invalid_frequency_samples += 1
        else:
            values[second] = frequency
            valid += 1

    encoded = encode_frequency_array(values)
    # Summaries and the binary must describe exactly the same quantized samples.
    values = encoded_to_floats(encoded)
    finite = [v for v in values if math.isfinite(v)]
    missing = expected - valid
    score = quality_score(expected, valid, duplicate_samples, invalid_rows, invalid_frequency_samples)
    status = status_for_quality(score, valid, expected)
    minimum = min(finite) if finite else math.nan
    maximum = max(finite) if finite else math.nan
    average = sum(finite) / len(finite) if finite else math.nan
    minute = build_minute_rows(values, expected)
    hourly = build_hourly_rows(values, expected)
    start_utc = local_day_start_utc(local_date, timezone_name)
    meta = {
        "source": source,
        "sourceLabel": SOURCE_LABELS.get(source, source),
        "localDate": local_date.isoformat(),
        "timezone": timezone_name,
        "startUtc": start_utc,
        "sampleIntervalSeconds": 1,
        "expectedSamples": expected,
        "validSamples": valid,
        "missingSamples": missing,
        "duplicateSamples": duplicate_samples,
        "invalidRows": invalid_rows,
        "invalidFrequencySamples": invalid_frequency_samples,
        "encoding": ENCODING.copy(),
        "minimumHz": None if not finite else minimum,
        "maximumHz": None if not finite else maximum,
        "averageHz": None if not finite else average,
        "sha256": sha256,
        "sourceUrl": source_url,
        "downloadedAtUtc": downloaded_at_utc,
        "httpStatus": http_status,
        "sourceSize": source_size,
        "parsedRows": parsed_rows,
        "qualityScore": score,
        "status": status,
    }
    return DayPackage(
        source=source,
        local_date=local_date.isoformat(),
        timezone=timezone_name,
        source_url=source_url,
        downloaded_at_utc=downloaded_at_utc,
        http_status=http_status,
        source_size=source_size,
        sha256=sha256,
        parsed_rows=parsed_rows,
        valid_samples=valid,
        expected_samples=expected,
        missing_samples=missing,
        duplicate_samples=duplicate_samples,
        invalid_rows=invalid_rows,
        invalid_frequency_samples=invalid_frequency_samples,
        minimum_hz=minimum,
        maximum_hz=maximum,
        average_hz=average,
        quality_score=score,
        status=status,
        encoded=encoded,
        minute=minute,
        hourly=hourly,
        meta=meta,
    )


def split_csv_line(line: str) -> list[str]:
    delimiter = max(("\t", ";", ","), key=line.count)
    return next(csv.reader([line], delimiter=delimiter, quotechar='"'))


def is_teias_counter(raw: str) -> bool:
    number = parse_frequency(raw)
    return number.is_integer() and 0 <= number <= 86400


def parse_teias_row(cols: list[str], fallback_date: str = "", schema: tuple[int, int, int | None] | None = None) -> tuple[str, int, float] | None:
    if schema is not None:
        time_index, freq_index, date_index = schema
        if max(time_index, freq_index, date_index or 0) >= len(cols):
            return None
        timestamp = cols[time_index].strip()
        second = time_to_second(timestamp)
        row_date = normalize_date(cols[date_index]) if date_index is not None else ""
        if second < 0 and " " in timestamp:
            date_part, time_part = timestamp.rsplit(" ", 1)
            second = time_to_second(time_part)
            row_date = row_date or normalize_date(date_part)
        return row_date or fallback_date, second, parse_frequency(cols[freq_index])
    # Official headerless exports: fixed eight-column schema, or legacy
    # time/ordinal/frequency schema. Never infer Hz from a plausible value.
    if len(cols) >= 8 and time_to_second(cols[4]) >= 0:
        return normalize_date(cols[7]), time_to_second(cols[4]), parse_frequency(cols[6])
    second = time_to_second(cols[0]) if cols else -1
    if second >= 0 and len(cols) == 3:
        date_column = normalize_date(cols[2])
        if date_column:
            return date_column, second, parse_frequency(cols[1])
        if is_teias_counter(cols[1]):
            return fallback_date, second, parse_frequency(cols[2])
    if second >= 0 and len(cols) == 4 and normalize_date(cols[3]) and is_teias_counter(cols[1]):
        return normalize_date(cols[3]), second, parse_frequency(cols[2])
    return None


def teias_header_schema(cols: list[str]) -> tuple[int, int, int | None] | None:
    names = [c.strip().casefold().replace("ı", "i") for c in cols]
    freq = [i for i, c in enumerate(names) if "frekans" in c or "frequency" in c]
    clock = [i for i, c in enumerate(names) if any(x in c for x in ("saat", "zaman", "time"))]
    dates = [i for i, c in enumerate(names) if "tarih" in c or "date" in c]
    if len(freq) != 1 or len(clock) != 1 or len(dates) > 1:
        raise ValueError("Unknown TEIAS header schema")
    return clock[0], freq[0], dates[0] if dates else None


def parse_teias_csv(
    data: bytes,
    *,
    source_url: str,
    downloaded_at_utc: str | None = None,
    http_status: int = 200,
    fallback_date: str = "",
) -> DayPackage:
    text = data.decode("utf-8-sig", errors="replace")
    samples: dict[int, float] = {}
    local_date: str | None = None
    parsed_rows = 0
    invalid_rows = 0
    invalid_frequency = 0
    duplicate_samples = 0
    lines = [line for line in text.splitlines() if line.strip()]

    schema = None
    if lines and any(name in lines[0].casefold() for name in ("frekans", "frequency")):
        schema = teias_header_schema(split_csv_line(lines.pop(0)))

    for raw_line in lines:
        parsed_rows += 1
        if raw_line.lstrip().startswith("<"):
            invalid_rows += 1
            continue
        row = parse_teias_row(split_csv_line(raw_line), fallback_date=fallback_date, schema=schema)
        if not row:
            invalid_rows += 1
            continue
        row_date, second, frequency = row
        if not row_date or second < 0:
            invalid_rows += 1
            continue
        local_date = local_date or row_date
        if row_date != local_date:
            invalid_rows += 1
            continue
        if not is_encodable_frequency(frequency):
            invalid_frequency += 1
            continue
        if second in samples:
            duplicate_samples += 1
        samples[second] = frequency

    if not local_date:
        raise ValueError("No TEIAS frequency rows found")
    return build_day_package(
        source="teias",
        local_date=datetime.strptime(local_date, "%Y-%m-%d").date(),
        timezone_name=TEIAS_TIMEZONE,
        samples_by_second=samples,
        source_url=source_url,
        sha256=sha256_bytes(data),
        downloaded_at_utc=downloaded_at_utc or utc_now_iso(),
        http_status=http_status,
        source_size=len(data),
        duplicate_samples=duplicate_samples,
        parsed_rows=parsed_rows,
        invalid_rows=invalid_rows,
        invalid_frequency_samples=invalid_frequency,
    )


def day_output_paths(package: DayPackage, data_root: Path) -> dict[str, Path]:
    year = package.local_date[0:4]
    month = package.local_date[5:7]
    stem = package.local_date.replace("-", "")
    day_dir = data_root / package.source / year / month
    return {
        "frequency": day_dir / f"{stem}.frequency.i16",
        "minute": day_dir / f"{stem}.minute.json",
        "hourly": day_dir / f"{stem}.hourly.json",
        "meta": day_dir / f"{stem}.meta.json",
    }


def write_day_outputs(package: DayPackage, data_root: str | Path = "data") -> dict[str, Path]:
    root = Path(data_root)
    from scripts.retention_manager import is_expired
    if is_expired(root, package.local_date):
        raise ValueError(f"Date {package.local_date} is outside the retained archive")
    paths = day_output_paths(package, root)
    write_frequency_i16(paths["frequency"], package.encoded)
    write_json(paths["minute"], package.minute)
    write_json(paths["hourly"], package.hourly)
    write_json(paths["meta"], package.meta)
    return paths


def iter_meta_files(data_root: Path, source: str | None = None) -> Iterable[Path]:
    pattern = f"{source}/20??/[01][0-9]/*.meta.json" if source else "*/20??/[01][0-9]/*.meta.json"
    return sorted(data_root.glob(pattern))


def rel_data_path(path: Path, data_root: Path) -> str:
    return path.relative_to(data_root).as_posix()


def build_source_index(data_root: str | Path, source: str, year: int | None = None) -> dict:
    root = Path(data_root)
    if year is None:
        year = datetime.now(ZoneInfo(TEIAS_TIMEZONE if source == "teias" else NETZTRANSPARENZ_TIMEZONE)).year
    index: dict[str, object] = {
        "schemaVersion": 1,
        "source": source,
        "year": year,
        "updatedAtUtc": utc_now_iso(),
        "availableDates": [],
        "excludedDates": [],
        "days": {},
        "excludedDays": {},
    }
    for meta_path in sorted((root / source / str(year)).glob("[01][0-9]/*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        local_date = meta["localDate"]
        stem = local_date.replace("-", "")
        month = local_date[5:7]
        base = root / source / str(year) / month
        if (date.fromisoformat(local_date).year != year or meta["source"] != source
                or meta_path != base / f"{stem}.meta.json"):
            raise ValueError(f"Metadata source/date does not match its path: {meta_path}")
        files = {
            "frequency": rel_data_path(base / f"{stem}.frequency.i16", root),
            "minute": rel_data_path(base / f"{stem}.minute.json", root),
            "hourly": rel_data_path(base / f"{stem}.hourly.json", root),
            "meta": rel_data_path(base / f"{stem}.meta.json", root),
        }
        day_record = {
            "date": local_date,
            "timezone": meta["timezone"],
            "status": meta["status"],
            "qualityScore": meta["qualityScore"],
            "sha256": meta["sha256"],
            "expectedSamples": meta["expectedSamples"],
            "validSamples": meta["validSamples"],
            "averageHz": meta["averageHz"],
            "files": files,
        }
        if meta.get("sourceMethod"):
            day_record["sourceMethod"] = meta["sourceMethod"]
        if source == "netztransparenz":
            # Manual imports do not apply forward fill.
            day_record["forwardFilledSeconds"] = meta.get("forwardFilledSeconds", 0)
        if (source == "teias" and meta.get("minimumHz") is not None
                and meta["minimumHz"] <= 49 and meta["maximumHz"] >= 51):
            with (root / files["frequency"]).open("rb") as binary:
                marker = legacy_ordinal_start(binary.read(110))
            if marker is not None:
                day_record["legacyOrdinalStart"] = marker
        if meta.get("status") not in ACTIVE_STATUSES:
            index["excludedDates"].append(local_date)
            index["excludedDays"][local_date] = {
                **day_record,
                "reason": "invalid_frequency_day",
            }
            continue
        index["availableDates"].append(local_date)
        index["days"][local_date] = day_record
    index["availableDates"] = sorted(set(index["availableDates"]))
    index["excludedDates"] = sorted(set(index["excludedDates"]))
    write_json(root / source / str(year) / "index.json", index)
    return index


def manifest_years(root: Path) -> list[int]:
    years = set()
    for meta_path in iter_meta_files(root):
        try:
            years.add(int(meta_path.parts[-3]))
        except (IndexError, ValueError):
            continue
    return sorted(years)


def latest_active_date(root: Path, source: str, fallback: str | None = None) -> str | None:
    """A rebuilt index is authoritative even when the latest day was excluded."""
    summary = root / "manifest-summary.json"
    if summary.exists():
        info = json.loads(summary.read_text(encoding="utf-8")).get("sources", {}).get(source)
        if info is not None:
            return info["latestDate"]
    indexes = sorted((root / source).glob("20[0-9][0-9]/index.json"), reverse=True)
    for path in indexes:
        dates = json.loads(path.read_text(encoding="utf-8"))["availableDates"]
        if dates:
            return max(dates)
    return None if indexes else fallback


def source_year_record(source_info: dict, year: int) -> dict:
    prefix = f"{year}-"
    days = {
        local_date: day
        for local_date, day in source_info.get("days", {}).items()
        if local_date.startswith(prefix)
    }
    files = {
        local_date: file_set
        for local_date, file_set in source_info.get("files", {}).items()
        if local_date.startswith(prefix)
    }
    excluded_dates = [
        local_date
        for local_date in source_info.get("excludedDates", [])
        if str(local_date).startswith(prefix)
    ]
    available_dates = sorted(days)
    return {
        **source_info,
        "firstDate": available_dates[0] if available_dates else None,
        "latestDate": available_dates[-1] if available_dates else None,
        "availableDates": available_dates,
        "excludedDates": sorted(excluded_dates),
        "days": days,
        "files": files,
    }


def write_split_manifest_files(root: Path, manifest: dict, years: list[int]) -> None:
    summary_sources = {}
    for source, source_info in manifest.get("sources", {}).items():
        summary_sources[source] = {
            "label": source_info.get("label"),
            "timezone": source_info.get("timezone"),
            "firstDate": source_info.get("firstDate"),
            "latestDate": source_info.get("latestDate"),
            "availableDates": source_info.get("availableDates", []),
            "excludedDates": source_info.get("excludedDates", []),
            "status": source_info.get("status"),
        }

    summary = {
        "schemaVersion": 2,
        "updatedAtUtc": manifest["updatedAtUtc"],
        "storage": manifest["storage"],
        "years": years,
        "sources": summary_sources,
        "shards": {str(year): f"manifest/{year}.json" for year in years},
        "fallback": "manifest.json",
    }
    write_json(root / "manifest-summary.json", summary)

    for year in years:
        year_manifest = {
            "schemaVersion": 2,
            "updatedAtUtc": manifest["updatedAtUtc"],
            "storage": manifest["storage"],
            "year": year,
            "sources": {},
        }
        for source, source_info in manifest.get("sources", {}).items():
            record = source_year_record(source_info, year)
            if record["availableDates"] or record["excludedDates"]:
                year_manifest["sources"][source] = record
        write_json(root / "manifest" / f"{year}.json", year_manifest)


def build_manifest(data_root: str | Path = "data") -> dict:
    root = Path(data_root)
    sources: dict[str, dict] = {}
    years = manifest_years(root)
    for source in sorted({path.parts[-4] for path in iter_meta_files(root)}):
        source_years = sorted({int(path.parts[-3]) for path in iter_meta_files(root, source)})
        source_indexes = [build_source_index(root, source, year) for year in source_years]
        dates = sorted({date for index in source_indexes for date in index["availableDates"]})
        excluded_dates = sorted({date for index in source_indexes for date in index.get("excludedDates", [])})
        label = SOURCE_LABELS.get(source, source)
        timezone = None
        files: dict[str, dict] = {}
        days: dict[str, dict] = {}
        for index in source_indexes:
            for local_date, day in index["days"].items():
                timezone = timezone or day["timezone"]
                days[local_date] = day
                files[local_date] = day["files"]
        if timezone is None:
            for index in source_indexes:
                for day in index.get("excludedDays", {}).values():
                    timezone = day["timezone"]
                    break
                if timezone:
                    break
        sources[source] = {
            "label": label,
            "timezone": timezone,
            "firstDate": dates[0] if dates else None,
            "latestDate": dates[-1] if dates else None,
            "availableDates": dates,
            "excludedDates": excluded_dates,
            "days": days,
            "status": "active" if source == "teias" else (
                "automatic_update"
                if any(day.get("sourceMethod") in {"api", "official_zip"} for day in days.values())
                else "manual_monthly_import"
            ),
            "files": files,
        }

    manifest = {
        "schemaVersion": 1,
        "updatedAtUtc": utc_now_iso(),
        "storage": {"type": "github-pages", "baseUrl": "./data"},
        "sources": sources,
    }
    write_json(root / "manifest.json", manifest)
    write_split_manifest_files(root, manifest, years)
    return manifest
