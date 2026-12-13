from datetime import date
from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import retention_manager as rm
from scripts.pages_capacity import capacity, MIB
from scripts.pages_change_gate import status_projection
from scripts.normalize_frequency import build_day_package, write_day_outputs, build_manifest


def test_calendar_cutoffs_2026_to_2030():
    cutoff = rm.INITIAL_CUTOFF
    accept = lambda source, day: True
    assert rm.plan_cutoff(cutoff, date(2026, 12, 31), accept) == (cutoff, None)
    assert rm.plan_cutoff(cutoff, date(2027, 1, 10), accept) == (cutoff, None)
    cutoff, _ = rm.plan_cutoff(cutoff, date(2027, 1, 11), accept)
    assert cutoff == date(2024, 1, 11)
    cutoff, _ = rm.plan_cutoff(cutoff, date(2028, 1, 1), accept)
    assert cutoff == date(2025, 1, 1)
    cutoff, _ = rm.plan_cutoff(cutoff, date(2028, 3, 1), accept)
    assert cutoff == date(2025, 3, 1)
    cutoff, _ = rm.plan_cutoff(cutoff, date(2029, 1, 1), accept)
    assert cutoff == date(2026, 1, 1)
    cutoff, _ = rm.plan_cutoff(cutoff, date(2030, 1, 1), accept)
    assert cutoff == date(2027, 1, 1)


def test_blocked_source_and_no_skip():
    cutoff, blocker = rm.plan_cutoff(rm.INITIAL_CUTOFF, date(2027, 1, 31),
        lambda s, d: not (s == "netztransparenz" and d == date(2027, 1, 12)))
    assert cutoff == date(2024, 1, 11)
    assert blocker == "netztransparenz: 2027-01-12"


def package(source, day, samples):
    return build_day_package(source=source, local_date=day,
        timezone_name="Europe/Istanbul" if source == "teias" else "Europe/Berlin",
        samples_by_second=samples, source_url="test", sha256="a"*64,
        downloaded_at_utc="2027-01-11T00:00:00Z", http_status=200,
        source_size=1, duplicate_samples=0, parsed_rows=len(samples),
        invalid_rows=0, invalid_frequency_samples=0)


def test_dry_run_apply_rollback_and_no_resurrection(tmp_path, monkeypatch):
    root = tmp_path / "data"
    for source in rm.SOURCES:
        for day in (date(2024, 1, 1), date(2024, 1, 11), date(2027, 1, 10)):
            write_day_outputs(package(source, day, {0: 50.0}), root)
    build_manifest(root)
    (root / "status.json").write_text(json.dumps({"status": "success", "netztransparenz": {"status": "success"}}))
    monkeypatch.setattr(rm, "qualifies", lambda *args: True)
    plan = rm.make_plan(root, date(2027, 1, 11))
    assert plan["fileCount"] == 8 and plan["reclaimBytes"] > 0
    assert all((root / p).exists() for p in plan["files"])
    import scripts.validate_frequency as validator
    with monkeypatch.context() as m:
        m.setattr(validator, "validate_data_root", lambda root: {"issues": ["forced failure"]})
        with pytest.raises(ValueError, match="Retention validation failed"):
            rm.apply_plan(root, date(2027, 1, 11))
        assert all((root / p).exists() for p in plan["files"])
        assert not (root / rm.STATE_FILE).exists()
    result = rm.apply_plan(root, date(2027, 1, 11))
    assert result["applied"] and not any((root / p).exists() for p in plan["files"])
    assert rm.load_cutoff(root) == date(2024, 1, 11)
    assert rm.make_plan(root, date(2027, 1, 11))["fileCount"] == 0
    assert not rm.apply_plan(root, date(2027, 1, 11))["applied"]
    with pytest.raises(ValueError, match="outside the retained archive"):
        write_day_outputs(package("teias", date(2024, 1, 1), {0: 50.0}), root)
    assert validator.validate_data_root(root)["issues"] == []


def test_critical_day_and_dst_do_not_qualify(tmp_path):
    day = date(2028, 3, 26)
    write_day_outputs(package("netztransparenz", day, {0: 50.0}), tmp_path)
    assert not rm.qualifies(tmp_path, "netztransparenz", day)
    p = package("netztransparenz", day, dict.fromkeys(range(82800), 50.0))
    write_day_outputs(p, tmp_path)
    assert rm.qualifies(tmp_path, "netztransparenz", day)
    meta = rm.day_paths(tmp_path, "netztransparenz", day)[3]
    data = json.loads(meta.read_text())
    data["forwardFilledSeconds"] = 5000
    meta.write_text(json.dumps(data))
    assert not rm.qualifies(tmp_path, "netztransparenz", day)


def test_failed_source_prevents_deletion(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "qualifies", lambda *args: True)
    assert not rm.apply_plan(tmp_path, date(2027, 1, 11))["applied"]
    assert not (tmp_path / rm.STATE_FILE).exists()


def test_capacity_and_status_gate():
    assert capacity(750*MIB)["level"] == "watch"
    assert capacity(800*MIB)["level"] == "critical"
    assert capacity(850*MIB+1)["level"] == "stop"
    assert capacity(771225075)["remainingDaysWithoutRetention"] == 184
    a = {"updatedAtUtc": "2027-01-01T12:00:00Z", "status": "success"}
    b = {**a, "updatedAtUtc": "2027-01-01T18:00:00Z"}
    assert status_projection(a) == status_projection(b)
    assert status_projection(a) != status_projection({**b, "status": "partial"})
    assert status_projection(a) != status_projection({**b, "updatedAtUtc": "2027-01-02T00:00:00Z"})
