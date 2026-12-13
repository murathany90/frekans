"""Record a failed automatic run using the previously committed status only."""
from datetime import datetime, timezone
from pathlib import Path
import json


def main():
    path = Path("data/status.json")
    status = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    nt = dict(status.get("netztransparenz", {}))
    nt.update(lastRunAt=now, lastFailedRunAt=now, status="failed",
              lastError={"step": "daily_update", "category": "workflow_failed",
                         "message": "Automatic update failed; previously committed archive retained.", "httpStatus": None})
    status.update(updatedAtUtc=now, netztransparenz=nt)
    path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
