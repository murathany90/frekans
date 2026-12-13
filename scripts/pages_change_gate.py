"""Skip Pages rebuilds for same-day polling heartbeat-only commits.

Compare the public site's recorded build commit with checked-out main. If the
comparison cannot be proven safe, publish rather than suppress a needed update.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import re
from urllib.request import Request, urlopen

HEARTBEATS = {"updatedAtUtc", "lastRunAt", "lastSuccessfulRunAt", "lastSuccessfulTeiasCheckUtc",
              "lastFailedRunAt", "lastErrorAtUtc"}


def status_projection(value):
    if isinstance(value, dict):
        return {k: (v[:10] if k in HEARTBEATS and isinstance(v, str) else status_projection(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [status_projection(v) for v in value]
    return value


def git(*args):
    return subprocess.check_output(["git", *args], text=True, stderr=subprocess.DEVNULL)


def needs_publish(base: str) -> bool:
    try:
        if len(base) != 40 or any(c not in "0123456789abcdef" for c in base):
            return True
        subprocess.check_call(["git", "merge-base", "--is-ancestor", base, "HEAD"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        paths = set(git("diff", "--name-only", base, "HEAD").splitlines())
        # A writer may regenerate manifest timestamps even when no daily data
        # changed. Compare their semantic content rather than ignoring indexes.
        for path in paths:
            if path == "data/status.json" or (path.startswith("data/") and
                    (path.endswith("/index.json") or path.startswith("data/manifest")) and path.endswith(".json")):
                old = json.loads(git("show", f"{base}:{path}"))
                new = json.loads(git("show", f"HEAD:{path}"))
                if status_projection(old) != status_projection(new):
                    return True
            elif path.startswith("reports/"):
                continue
            else:
                return True
        return False
    except (OSError, ValueError, subprocess.SubprocessError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--base")
    group.add_argument("--published", action="store_true")
    args = parser.parse_args()
    base = args.base or ""
    if args.published:
        try:
            request = Request("https://gridfreq.com/", headers={"Cache-Control": "no-cache", "User-Agent": "GridFreq-Pages-Capacity/1.0"})
            with urlopen(request, timeout=15) as response:
                html = response.read(2_000_000).decode("utf-8", errors="replace")
            match = re.search(r'<meta\s+name="gridfreq-build-commit"\s+content="([0-9a-f]{40})"', html)
            base = match[1] if match else ""
        except (OSError, ValueError):
            base = ""
    print("publish=true" if needs_publish(base) else "publish=false")


if __name__ == "__main__":
    main()
