"""Read-only capacity forecast for a built Pages dist directory."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path

MIB = 1024 ** 2
STOP_BYTES = 850 * MIB
# Based on the optimized two-source archive; conservative rounded planning rate.
DEFAULT_GROWTH_BYTES = 650_000


def capacity(size: int, growth: int = DEFAULT_GROWTH_BYTES) -> dict:
    if size < 0 or growth <= 0:
        raise ValueError("Invalid size or growth")
    return {"bytes": size, "mib": round(size / MIB, 2),
            "level": "stop" if size > STOP_BYTES else "critical" if size >= 800 * MIB else "watch" if size >= 750 * MIB else "normal",
            "remainingBytes": max(0, STOP_BYTES - size),
            "remainingDaysWithoutRetention": max(0, (STOP_BYTES - size) // growth),
            "assumedDailyGrowthBytes": growth,
            "forecastWithoutRetentionBytes": {str(d): size + d * growth for d in (30, 90, 180, 365)}}


def measured_growth(dist: Path) -> int:
    """Estimate from recent published files, plus 5 KB/day catalog overhead."""
    estimates = []
    for source in ("teias", "netztransparenz"):
        days = {}
        for path in (dist / "data" / source).glob("20??/[01][0-9]/*"):
            match = re.fullmatch(r"(\d{8})\.(frequency\.i16|minute\.json|hourly\.json|meta\.json)", path.name)
            if match and path.is_file():
                days[match[1]] = days.get(match[1], 0) + path.stat().st_size
        recent = sorted(days)[-30:]
        if len(recent) < 10:
            return DEFAULT_GROWTH_BYTES
        estimates.append(sum(days[d] for d in recent) / len(recent))
    return int(sum(estimates)) + 5000


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--daily-growth-bytes", type=int, default=None)
    args = parser.parse_args()
    if not args.dist.is_dir():
        parser.error("Build dist first")
    result = capacity(sum(p.stat().st_size for p in args.dist.rglob("*") if p.is_file()), args.daily_growth_bytes if args.daily_growth_bytes is not None else measured_growth(args.dist))
    print(json.dumps(result, indent=2))
    if result["level"] != "normal":
        print(f"::warning::GridFreq Pages capacity {result['level']}: {result['mib']} MiB; {result['remainingDaysWithoutRetention']} days without retention")
    return int(result["level"] == "stop")


if __name__ == "__main__":
    raise SystemExit(main())
