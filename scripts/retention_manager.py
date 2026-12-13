"""Calendar-based, conservative retention for the GitHub Pages archive.

Default is a read-only plan. Apply only in the serialized data writer checkout
after a successful fetch, before validation and publication. No history rewrite.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SOURCES = ("teias", "netztransparenz")
SUFFIXES = ("frequency.i16", "minute.json", "hourly.json", "meta.json")
INITIAL_CUTOFF = date(2024, 1, 1)
MIN_OBSERVED_RATIO = 0.98
MIN_QUALITY = 95
STATE_FILE = "retention.json"
BLOCK_DAYS = 10
MAX_HEALTH_AGE = timedelta(hours=48)


def load_cutoff(root: Path) -> date:
    path = root / STATE_FILE
    if not path.exists():
        return INITIAL_CUTOFF
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("schemaVersion") != 1:
        raise ValueError("Unknown retention state schema")
    cutoff = date.fromisoformat(state["keepFrom"])
    if cutoff < INITIAL_CUTOFF:
        raise ValueError("Invalid retention cutoff")
    return cutoff


def is_expired(root: Path, local_date: str) -> bool:
    # Do not prohibit archives predating 2024 until retention is explicitly applied.
    return (root / STATE_FILE).exists() and date.fromisoformat(local_date) < load_cutoff(root)


def shift_year(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        # Exclusive cutoff on leap day: keep Feb 28 until the next boundary.
        return day.replace(year=day.year + years, day=28)


def day_paths(root: Path, source: str, day: date) -> list[Path]:
    stem = day.strftime("%Y%m%d")
    return [root / source / stem[:4] / stem[4:6] / f"{stem}.{suffix}" for suffix in SUFFIXES]


def safe_file(root: Path, path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()) and all(
        not parent.is_symlink() for parent in path.parents if parent != root and parent.is_relative_to(root)
    )


def qualifies(root: Path, source: str, day: date) -> bool:
    from scripts.normalize_frequency import (
        MISSING_SENTINEL, TEIAS_TIMEZONE, NETZTRANSPARENZ_TIMEZONE,
        expected_seconds_for_local_day, read_frequency_i16, legacy_ordinal_start,
    )
    paths = day_paths(root, source, day)
    if not all(safe_file(root, p) for p in paths):
        return False
    try:
        meta = json.loads(paths[3].read_text(encoding="utf-8"))
        zone = TEIAS_TIMEZONE if source == "teias" else NETZTRANSPARENZ_TIMEZONE
        expected = expected_seconds_for_local_day(day, zone)
        valid = meta["validSamples"]
        filled = meta.get("forwardFilledSeconds", 0)
        if (meta.get("source") != source or meta.get("localDate") != day.isoformat()
                or meta.get("status") not in ("complete", "partial")
                or meta.get("qualityScore", 0) < MIN_QUALITY
                or meta.get("expectedSamples") != expected
                or not isinstance(valid, int) or not isinstance(filled, int)
                or not 0 <= filled <= valid <= expected
                or valid - filled < expected * MIN_OBSERVED_RATIO
                or paths[0].stat().st_size != expected * 2
                or not meta.get("sha256")):
            return False
        samples = read_frequency_i16(paths[0])
        if expected - samples.count(MISSING_SENTINEL) != valid:
            return False
        if source == "teias" and legacy_ordinal_start(samples[:55].tobytes()) is not None:
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError):
        return False


def plan_cutoff(current: date, as_of: date, accepted) -> tuple[date, str | None]:
    """Advance only over contiguous complete blocks of new local calendar days.

    A year ends with a shorter block (5/6 days). Leap-year boundaries are
    mapped by calendar anniversary, not a fixed 1095-second-day count.
    as_of is exclusive; today is never counted.
    """
    cutoff = current
    for year in range(max(2027, current.year + 3), as_of.year + 1):
        cursor = date(year, 1, 1)
        end_year = date(year + 1, 1, 1)
        while cursor < end_year:
            end = min(cursor + timedelta(days=BLOCK_DAYS), end_year)
            target = shift_year(end, -3)
            if target <= cutoff:
                cursor = end
                continue
            if end > as_of:
                return cutoff, None
            for offset in range((end - cursor).days):
                day = cursor + timedelta(days=offset)
                for source in SOURCES:
                    if not accepted(source, day):
                        return cutoff, f"{source}: {day.isoformat()}"
            cutoff = target
            cursor = end
    return cutoff, None


def expired_files(root: Path, cutoff: date) -> list[Path]:
    files = []
    for source in SOURCES:
        for path in (root / source).glob("20??/[01][0-9]/*"):
            stem, _, suffix = path.name.partition(".")
            if suffix not in SUFFIXES or len(stem) != 8 or not stem.isdigit():
                continue
            day = datetime.strptime(stem, "%Y%m%d").date()
            if path.parent.parent.name != stem[:4] or path.parent.name != stem[4:6]:
                raise ValueError(f"Archive date/path mismatch: {path}")
            if day < cutoff:
                if not safe_file(root, path):
                    raise ValueError(f"Unsafe archive file: {path}")
                files.append(path)
    return sorted(files)


def source_health_blockers(root: Path, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    try:
        status = json.loads((root / "status.json").read_text(encoding="utf-8"))
        nt = status.get("netztransparenz", {})
        checks = (
            ("teias", status, ("success",), "lastSuccessfulTeiasCheckUtc"),
            ("netztransparenz", nt, ("success", "not_yet_published"), "lastSuccessfulRunAt"),
        )
        blockers = []
        for source, info, allowed, key in checks:
            if info.get("status") not in allowed or info.get("lastError"):
                blockers.append(f"{source}: source status is not healthy")
                continue
            try:
                checked = datetime.fromisoformat(info[key])
                if checked.tzinfo is None or not timedelta(0) <= now - checked <= MAX_HEALTH_AGE:
                    raise ValueError("stale or future timestamp")
            except (KeyError, ValueError, TypeError):
                blockers.append(f"{source}: no successful source check within 48 hours")
        return blockers
    except (OSError, ValueError, TypeError, AttributeError):
        return ["Source status missing or invalid"]


def source_status_ok(root: Path, now: datetime | None = None) -> bool:
    return not source_health_blockers(root, now)


def make_plan(root: Path, as_of: date) -> dict:
    before = load_cutoff(root)
    after, blocker = plan_cutoff(before, as_of, lambda s, d: qualifies(root, s, d))
    paths = expired_files(root, after) if after > before else []
    health_blockers = source_health_blockers(root)
    return {"schemaVersion": 1, "asOf": as_of.isoformat(), "previousKeepFrom": before.isoformat(),
            "keepFrom": after.isoformat(), "blockedBy": blocker,
            "sourceStatusOk": not health_blockers, "sourceHealthBlockers": health_blockers,
            "fileCount": len(paths), "reclaimBytes": sum(p.stat().st_size for p in paths),
            "files": [p.relative_to(root).as_posix() for p in paths]}


def derived_paths(root: Path) -> list[Path]:
    return [root / "manifest.json", root / "manifest-summary.json", root / STATE_FILE,
            *root.glob("manifest/20??.json"), *[p for s in SOURCES for p in (root / s).glob("20??/index.json")]]


def apply_plan(root: Path, as_of: date) -> dict:
    from scripts.normalize_frequency import build_manifest, write_json, iter_meta_files
    from scripts.validate_frequency import validate_data_root

    plan = make_plan(root, as_of)
    if not plan["sourceStatusOk"]:
        return {**plan, "applied": False, "reason": "source status is not healthy"}
    if plan["keepFrom"] == plan["previousKeepFrom"]:
        return {**plan, "applied": False}
    # The workflow also validates before committing. This local rollback protects
    # manual invocations against exceptions during deletion/reindex/validation.
    targets = [root / p for p in plan["files"]]
    old_derived = derived_paths(root)
    for p in old_derived:
        if p.exists() and not safe_file(root, p):
            raise ValueError(f"Unsafe derived file: {p}")
    with tempfile.TemporaryDirectory(prefix="gridfreq-retention-") as tmp:
        backup = Path(tmp)
        saved = set()
        for p in targets + old_derived:
            if p.exists():
                rel = p.relative_to(root)
                dest = backup / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                saved.add(rel)
        try:
            for p in targets:
                p.unlink()
            # Remove stale indexes and shards from fully retired years.
            for source in SOURCES:
                years = {p.parts[-3] for p in iter_meta_files(root, source)}
                for p in (root / source).glob("20??/index.json"):
                    if p.parent.name not in years:
                        p.unlink()
            years = {p.parts[-3] for p in iter_meta_files(root)}
            for p in root.glob("manifest/20??.json"):
                if p.stem not in years:
                    p.unlink()
            build_manifest(root)
            write_json(root / STATE_FILE, {"schemaVersion": 1, "keepFrom": plan["keepFrom"]})
            result = validate_data_root(root)
            if result["issues"]:
                raise ValueError("Retention validation failed: " + "; ".join(result["issues"][:5]))
        except BaseException:
            for p in derived_paths(root):
                if p.exists() and p.relative_to(root) not in saved:
                    p.unlink()
            for rel in saved:
                dest = root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup / rel, dest)
            raise
    return {**plan, "applied": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--apply", action="store_true", help="Explicitly apply a validated retention plan")
    args = parser.parse_args()
    if args.apply and args.as_of > datetime.now(timezone.utc).date():
        parser.error("Cannot apply retention using a future date")
    result = apply_plan(args.data_root, args.as_of) if args.apply else make_plan(args.data_root, args.as_of)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["blockedBy"]:
        print(f"::warning::Retention paused at {result['blockedBy']}; older data retained", file=sys.stderr)
    if result["keepFrom"] != result["previousKeepFrom"] and not result["sourceStatusOk"]:
        print("::warning::Retention blocked: " + "; ".join(result["sourceHealthBlockers"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
