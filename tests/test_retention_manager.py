from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import json
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import retention_manager as rm
from scripts.pages_capacity import capacity, MIB
from scripts.pages_change_gate import needs_publish, status_projection
from scripts import backfill_2026, fetch_netztransparenz, fetch_teias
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
    now = datetime.now(timezone.utc).isoformat()
    (root / "status.json").write_text(json.dumps({"status": "success", "lastSuccessfulTeiasCheckUtc": now,
        "netztransparenz": {"status": "success", "lastSuccessfulRunAt": now}}))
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


def test_retired_backfill_avoids_discovery_and_keeps_failed_health(tmp_path, monkeypatch):
    original = b'{"status":"failed","lastError":{"step":"fetch"},"netztransparenz":{"status":"failed"}}'
    (tmp_path / "status.json").write_bytes(original)
    (tmp_path / rm.STATE_FILE).write_text(json.dumps({"schemaVersion": 1, "keepFrom": "2027-01-01"}))

    def unexpected(*args, **kwargs):
        pytest.fail("A retired backfill must not contact its source")

    monkeypatch.setattr(backfill_2026, "discover_teias_entries", unexpected)
    assert backfill_2026.run_teias_backfill(tmp_path)["status"] == "retired"
    monkeypatch.setattr(fetch_netztransparenz, "download_official_zip", unexpected)
    args = fetch_netztransparenz.build_parser().parse_args([
        "--from", "2026-12-01", "--to", "2026-12-02", "--source", "zip", "--output-root", str(tmp_path),
    ])
    assert fetch_netztransparenz.run(args)["status"] == "retired"
    assert (tmp_path / "status.json").read_bytes() == original
    assert not rm.source_status_ok(tmp_path)


def test_historical_maintenance_preserves_live_health_with_new_availability(tmp_path):
    status = {"status": "failed", "lastError": {"message": "current outage"},
              "lastSuccessfulTeiasCheckUtc": "2027-01-01T00:00:00Z"}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    day = date(2026, 1, 1)
    write_day_outputs(package("teias", day, {0: 50.0}), tmp_path)
    fetch_teias.write_status(tmp_path, {"processed": [{"date": day.isoformat(), "status": "critical"}]},
                            preserve_health=True)
    result = json.loads(path.read_text())
    for key, value in status.items():
        assert result[key] == value
    assert result["lastSuccessfulTeiasDataDate"] == day.isoformat()


def test_pages_gate_observes_status_only_failures_in_temporary_git_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        process = subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                                  *args], check=True, capture_output=True, text=True)
        return process.stdout.strip()

    git("init", "-q")
    (tmp_path / "data").mkdir()
    status_path = tmp_path / "data/status.json"

    def commit_status(value):
        status_path.write_text(json.dumps(value), encoding="utf-8")
        git("add", "data/status.json")
        git("commit", "-qm", "Fixture")
        return git("rev-parse", "HEAD")

    state = {"updatedAtUtc": "2027-01-01T12:00:00Z", "status": "success"}
    published = commit_status(state)
    commit_status({**state, "updatedAtUtc": "2027-01-01T18:00:00Z"})
    assert not needs_publish(published)
    commit_status({**state, "status": "failed", "lastError": {"step": "fetch"}})
    assert needs_publish(published)
    assert needs_publish("missing")


def test_retention_health_requires_recent_checks(tmp_path):
    now = datetime(2027, 1, 11, 12, tzinfo=timezone.utc)
    status = {"status": "success", "lastSuccessfulTeiasCheckUtc": now.isoformat(),
              "netztransparenz": {"status": "not_yet_published", "lastSuccessfulRunAt": now.isoformat()}}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    assert rm.source_status_ok(tmp_path, now)
    status["netztransparenz"]["lastSuccessfulRunAt"] = (now - timedelta(hours=49)).isoformat()
    path.write_text(json.dumps(status))
    assert not rm.source_status_ok(tmp_path, now)
    assert "48 hours" in rm.source_health_blockers(tmp_path, now)[0]
    status["netztransparenz"]["lastSuccessfulRunAt"] = (now + timedelta(minutes=1)).isoformat()
    path.write_text(json.dumps(status))
    assert not rm.source_status_ok(tmp_path, now)
    del status["lastSuccessfulTeiasCheckUtc"]
    path.write_text(json.dumps(status))
    assert len(rm.source_health_blockers(tmp_path, now)) == 2


def test_netz_historical_status_keeps_live_health(tmp_path):
    status = {"status": "failed", "netztransparenz": {"status": "failed",
        "lastError": {"message": "live outage"}, "lastSuccessfulRunAt": "2026-12-10T00:00:00Z"}}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    fetch_netztransparenz.update_status(tmp_path, {
        "status": "success", "processed": [{"date": "2026-11-01", "status": "complete"}]},
        preserve_health=True)
    updated = json.loads(path.read_text())
    assert updated["netztransparenz"]["lastSuccessfulDataDate"] == "2026-11-01"
    for key, value in status["netztransparenz"].items():
        assert updated["netztransparenz"][key] == value
    assert updated["status"] == "failed"


def test_historical_status_without_prior_health_does_not_attest_recovery(tmp_path):
    fetch_teias.write_status(tmp_path, {"processed": [{"date": "2026-11-01", "status": "complete"}]},
                             preserve_health=True)
    fetch_netztransparenz.update_status(tmp_path, {"processed": [{"date": "2026-11-01", "status": "complete"}]},
                                       preserve_health=True)
    assert not rm.source_status_ok(tmp_path)
