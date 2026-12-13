from __future__ import annotations

import argparse
import json
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.discover_teias import TeiasEntry, discover_teias_entries
from scripts.retention_manager import is_expired
from scripts.normalize_frequency import (
    ACTIVE_STATUSES, TEIAS_TIMEZONE, build_manifest, day_output_paths, latest_active_date,
    parse_teias_csv, read_frequency_i16, write_day_outputs, write_json,
)


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def date_range(start: date, end: date) -> list[date]:
    if end < start:
        return []
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def select_entries(args: argparse.Namespace, entries: list[TeiasEntry]) -> tuple[list[TeiasEntry], list[str]]:
    today = datetime.now(ZoneInfo(TEIAS_TIMEZONE)).date()
    by_date = {entry.local_date: entry for entry in entries}
    missing: list[str] = []
    if args.latest:
        return ([entries[-1]] if entries else []), missing
    if args.date:
        selected_date = parse_iso_date(args.date).isoformat()
        return ([by_date[selected_date]] if selected_date in by_date else []), ([] if selected_date in by_date else [selected_date])
    if args.lookback_days:
        end = today
        start = end - timedelta(days=max(0, int(args.lookback_days) - 1))
    else:
        end = parse_iso_date(args.end) if args.end else today
        start = parse_iso_date(args.start) if args.start else end.replace(month=1, day=1)
    selected: list[TeiasEntry] = []
    for day in date_range(start, min(end, today)):
        iso = day.isoformat()
        if iso in by_date:
            selected.append(by_date[iso])
        else:
            missing.append(iso)
    return selected, missing


def download_entry(entry: TeiasEntry, timeout: int = 60, retries: int = 3) -> tuple[bytes, int]:
    headers = {"User-Agent": "zfrekans-rapor-data-bot/1.0"}
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = Request(entry.file_url, headers=headers)
            with urlopen(request, timeout=timeout) as response:
                return response.read(), int(response.status)
        except HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504):
                raise
        except (URLError, TimeoutError) as error:
            last_error = error
        time.sleep(min(10, 2**attempt))
    raise RuntimeError(f"TEIAS download failed for {entry.local_date}: {last_error}")


def unpack_if_zip(data: bytes) -> bytes:
    if not data.startswith(b"PK"):
        return data
    with zipfile.ZipFile(BytesIO(data)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith((".csv", ".txt"))]
        if not names:
            raise ValueError("TEIAS zip file did not contain a csv/txt file")
        return archive.read(names[0])


def existing_meta_hash(data_root: Path, entry: TeiasEntry) -> str | None:
    stem = entry.local_date.replace("-", "")
    path = data_root / "teias" / entry.local_date[0:4] / entry.local_date[5:7] / f"{stem}.meta.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("sha256")
    except json.JSONDecodeError:
        return None


def json_matches(path: Path, expected: object) -> bool:
    try:
        return json.loads(path.read_text(encoding="utf-8")) == expected
    except (OSError, ValueError):
        return False


def process_entry(
    entry: TeiasEntry,
    data_root: Path,
    dry_run: bool = False,
    download_timeout: int = 60,
    download_retries: int = 3,
) -> dict:
    if is_expired(data_root, entry.local_date):
        return {"date": entry.local_date, "status": "retired"}
    if dry_run:
        return {"date": entry.local_date, "status": "dry_run", "url": entry.file_url}
    raw_data, status = download_entry(entry, timeout=download_timeout, retries=download_retries)
    parse_data = unpack_if_zip(raw_data)
    package = parse_teias_csv(parse_data, source_url=entry.file_url, http_status=status, fallback_date=entry.local_date)
    if package.local_date != entry.local_date:
        raise ValueError(f"TEIAS file date {package.local_date} differs from gallery date {entry.local_date}")
    if package.status not in ACTIVE_STATUSES:
        raise ValueError(f"No valid samples for {entry.local_date}")
    previous_hash = existing_meta_hash(data_root, entry)
    paths = day_output_paths(package, data_root)
    if previous_hash:
        previous = json.loads(paths["meta"].read_text(encoding="utf-8"))
        if package.status == "critical" and previous.get("status") in {"complete", "partial"}:
            raise ValueError(f"Refusing to replace {entry.local_date} with a critical-quality download")
        if (previous.get("status") in ACTIVE_STATUSES
                and paths["frequency"].is_file()
                and paths["frequency"].stat().st_size == package.expected_samples * 2
                and isinstance(previous.get("validSamples"), int)
                and package.valid_samples < previous["validSamples"]):
            raise ValueError(f"Refusing to replace {entry.local_date} with fewer valid samples")
    if previous_hash == package.sha256:
        # A parser repair can change samples even when the raw CSV is identical.
        if (all(p.is_file() for p in paths.values())
                and paths["frequency"].stat().st_size == package.expected_samples * 2
                and read_frequency_i16(paths["frequency"]) == package.encoded
                and all(previous.get(k) == package.meta[k] for k in ("status", "qualityScore", "validSamples"))
                and json_matches(paths["minute"], package.minute)
                and json_matches(paths["hourly"], package.hourly)):
            return {"date": entry.local_date, "status": "unchanged", "sha256": package.sha256,
                    "validSamples": package.valid_samples, "qualityScore": package.quality_score}
        for key in ("previousSha256", "revisionDetected"):
            if key in previous:
                package.meta[key] = previous[key]
    elif previous_hash:
        package.meta["previousSha256"] = previous_hash
        package.meta["revisionDetected"] = True
    write_day_outputs(package, data_root)
    return {
        "date": entry.local_date,
        "status": package.status,
        "sha256": package.sha256,
        "validSamples": package.valid_samples,
        "qualityScore": package.quality_score,
        "revision": bool(previous_hash and previous_hash != package.sha256),
    }


def write_status(data_root: Path, summary: dict, *, preserve_health: bool = False) -> None:
    path = data_root / "status.json"
    previous = {}
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
    now_utc = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    run_at = summary.get("workflowRunAt") or now_utc
    successful_dates = [item["date"] for item in summary["processed"] if item["status"] in ACTIVE_STATUSES | {"unchanged"}]
    has_success_this_run = bool(successful_dates)
    if previous.get("lastSuccessfulTeiasDataDate"):
        successful_dates.append(previous["lastSuccessfulTeiasDataDate"])
    if previous.get("lastSuccessfulDataDate"):
        successful_dates.append(previous["lastSuccessfulDataDate"])
    latest_success = latest_active_date(data_root, "teias", max(successful_dates, default=None))
    attempted_dates = [item["date"] for item in summary.get("processed", []) if item.get("date")]
    attempted_dates.extend(summary.get("missing", []))
    attempted_date = summary.get("attemptedDate") or max(attempted_dates, default=previous.get("lastAttemptedDataDate"))
    latest_netz = latest_active_date(
        data_root, "netztransparenz",
        previous.get("lastSuccessfulNetztransparenzDataDate") or previous.get("netztransparenz", {}).get("lastSuccessfulDataDate"),
    )
    data_delay_days = None
    if latest_success:
        run_day = datetime.fromisoformat(run_at).astimezone(ZoneInfo(TEIAS_TIMEZONE)).date()
        data_delay_days = (run_day - parse_iso_date(latest_success)).days
    failed_messages = summary.get("failed", [])
    has_failed = bool(failed_messages)
    prompt2_status = summary.get("result") or ("partial" if has_failed and has_success_this_run else "failed" if has_failed else "success")
    error_message = "; ".join(failed_messages)
    last_error = (
        {
            "step": summary.get("errorStep") or "TEIAS daily update",
            "message": error_message,
            "httpStatus": summary.get("httpStatus"),
            "retryCount": summary.get("retryCount"),
        }
        if has_failed
        else None
    )
    status = {
        **previous,
        "updatedAtUtc": run_at,
        "lastRunAt": run_at,
        "lastSuccessfulRunAt": run_at if prompt2_status == "success" else previous.get("lastSuccessfulRunAt"),
        "lastFailedRunAt": run_at if has_failed else previous.get("lastFailedRunAt"),
        "lastSuccessfulDataDate": latest_success,
        "lastAttemptedDataDate": attempted_date,
        "status": prompt2_status,
        "missingDates": summary.get("missing", []),
        "lastError": last_error,
        "lastWorkflowResult": prompt2_status,
        "lastSuccessfulTeiasCheckUtc": run_at if prompt2_status == "success" else previous.get("lastSuccessfulTeiasCheckUtc"),
        "lastSuccessfulTeiasDataDate": latest_success,
        "lastSuccessfulNetztransparenzDataDate": latest_netz,
        "teiasDataDelayDays": data_delay_days,
        "lastTeiasLookback": summary.get("missing", []),
        "missingDayCount": len(summary.get("missing", [])),
        "qualityWarnings": [item for item in summary["processed"] if item.get("qualityScore", 100) < 95],
        "revisionDates": [item for item in summary["processed"] if item.get("revision")],
        "lastErrorMessage": error_message if has_failed else None,
        "lastErrorAtUtc": run_at if has_failed else None,
    }
    if "netztransparenz" in status:
        status["netztransparenz"] = {**status["netztransparenz"], "lastSuccessfulDataDate": latest_netz}
    if preserve_health:
        # Historical maintenance can change availability without attesting
        # that the current daily source has recovered.
        status = {**previous, **{key: status[key] for key in (
            "lastSuccessfulDataDate", "lastSuccessfulTeiasDataDate", "lastSuccessfulNetztransparenzDataDate",
            "teiasDataDelayDays",
        )}}
    write_json(path, status)


def run(args: argparse.Namespace) -> dict:
    data_root = Path(args.output_root)
    entries = discover_teias_entries(
        timeout=int(args.discovery_timeout),
        retries=int(args.discovery_retries),
        retry_delay=float(args.discovery_delay),
    )
    if not entries:
        raise ValueError("TEIAS gallery contained no dated frequency files")
    selected, missing = select_entries(args, entries)
    selected = [entry for entry in selected if not is_expired(data_root, entry.local_date)]
    missing = [day for day in missing if not is_expired(data_root, day)]
    attempted_dates = [entry.local_date for entry in selected] + missing
    summary = {
        "processed": [],
        "missing": missing,
        "failed": [],
        "attemptedDate": max(attempted_dates, default=None),
        "workflowRunAt": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "retryCount": int(args.discovery_retries),
        "discoveredCount": len(entries),
        "latestDiscoveredDate": entries[-1].local_date if entries else None,
    }
    for index, entry in enumerate(selected):
        try:
            summary["processed"].append(
                process_entry(
                    entry,
                    data_root,
                    dry_run=args.dry_run,
                    download_timeout=int(args.download_timeout),
                    download_retries=int(args.download_retries),
                )
            )
        except Exception as error:  # noqa: BLE001 - CLI summary should continue across days
            summary["failed"].append(f"{entry.local_date}: {error}")
        if not args.dry_run and index < len(selected) - 1:
            time.sleep(float(args.request_delay))
    if not summary["processed"] and not summary["failed"] and attempted_dates:
        summary["result"] = "not_yet_published"
    if not args.dry_run and attempted_dates:
        build_manifest(data_root)
        # Explicit dates and historical range maintenance do not attest live health.
        historical = bool(args.date or args.start or args.end or not (args.lookback_days or args.latest))
        write_status(data_root, summary, preserve_health=historical)
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch and normalize TEIAS daily frequency files.")
    parser.add_argument("--date")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--lookback-days", type=int)
    parser.add_argument("--latest", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output-root", default="data")
    parser.add_argument("--request-delay", default="0.25")
    parser.add_argument("--discovery-timeout", type=int, default=60)
    parser.add_argument("--discovery-retries", type=int, default=3)
    parser.add_argument("--discovery-delay", type=float, default=2)
    parser.add_argument("--download-timeout", type=int, default=120)
    parser.add_argument("--download-retries", type=int, default=3)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    summary = run(args)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    # A good day must not be discarded because another day failed. The workflow
    # still validates all outputs; status records partial failures for alerts.
    usable = any(item.get("status") in ACTIVE_STATUSES | {"unchanged"} for item in summary.get("processed", []))
    return 1 if summary.get("failed") and not usable else 0


if __name__ == "__main__":
    raise SystemExit(main())
