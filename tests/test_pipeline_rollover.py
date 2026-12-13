import json
import struct
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from scripts import fetch_netztransparenz as netz
from scripts import fetch_teias, import_netztransparenz
from scripts.discover_teias import TeiasEntry
from scripts.normalize_frequency import (
    MISSING_SENTINEL, build_manifest, encode_frequency_array, local_to_utc_iso,
    parse_teias_csv, read_frequency_i16, write_day_outputs, write_frequency_i16,
)
from scripts.validate_frequency import validate_data_root


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def teias(day="2027-01-01", rows=("00:00:00\t1,000\t50,000",)):
    return parse_teias_csv("\n".join(rows).encode(), source_url="local", fallback_date=day)


def test_multi_year_indexes_status_and_validation_are_consistent(tmp_path):
    for day in ("2024-02-29", "2026-12-31", "2027-01-01"):
        write_day_outputs(teias(day), tmp_path)
    german = import_netztransparenz.parse_netztransparenz_csv(
        b"Datum;Zeit;Frequenz\n31.12.2026;23:59:59;50\n01.01.2027;00:00:00;50.001", source_url="local"
    )
    for package in german.values():
        write_day_outputs(package, tmp_path)
    manifest = build_manifest(tmp_path)
    assert read_json(tmp_path / "manifest-summary.json")["years"] == [2024, 2026, 2027]
    assert not (tmp_path / "netztransparenz" / "2024").exists()
    assert manifest["sources"]["teias"]["days"]["2027-01-01"]["averageHz"] == 50
    shard = read_json(tmp_path / "manifest" / "2027.json")
    assert shard["sources"]["netztransparenz"]["availableDates"] == ["2027-01-01"]
    assert validate_data_root(tmp_path)["issues"] == []
    fetch_teias.write_status(tmp_path, {
        "processed": [{"date": "2026-12-31", "status": "complete"}, {"date": "2027-01-02", "status": "invalid"}],
        "missing": [], "failed": [], "workflowRunAt": "2027-01-01T22:00:00Z",
    })
    status = read_json(tmp_path / "status.json")
    assert status["lastSuccessfulNetztransparenzDataDate"] == status["lastSuccessfulDataDate"] == "2027-01-01"
    assert status["teiasDataDelayDays"] == 1
    assert validate_data_root(tmp_path)["issues"] == []
    status["lastSuccessfulTeiasDataDate"] = "2026-12-31"
    (tmp_path / "status.json").write_text(json.dumps(status))
    (tmp_path / "teias/2024/02/20240229.frequency.i16").write_bytes(b"\0\0")
    (tmp_path / "teias/2027/01/20270101.minute.json").unlink()
    path = tmp_path / "netztransparenz/2027/01/20270101.meta.json"
    data = read_json(path)
    data.update(averageHz=50.1, startUtc="2027-01-01T00:00:00Z", validSamples=0)
    path.write_text(json.dumps(data))
    (tmp_path / "manifest/2026.json").write_text("{}")
    issues = "\n".join(validate_data_root(tmp_path)["issues"])
    for message in ("binary size for teias 2024-02-29", "Missing minute", "averageHz", "startUtc",
                    "validSamples", "manifest mismatch for 2026", "Status latest date mismatch for teias"):
        assert message in issues


@pytest.mark.parametrize("offset", [45, 46])
def test_teias_sequence_numbers_and_known_mask_are_separate(tmp_path, offset):
    rows = tuple(f"00:00:{offset+i:02d}\t{i+46},000\t49,990" for i in range(9))
    package = teias("2024-03-03", rows)
    assert package.valid_samples == 9
    assert package.encoded[offset:offset+9].tolist() == [-100] * 9
    assert package.invalid_frequency_samples == 0
    paths = write_day_outputs(package, tmp_path)
    assert "legacyOrdinalStart" not in build_manifest(tmp_path)["sources"]["teias"]["days"]["2024-03-03"]
    # Recreate only the nine-sample signature from a legacy import.
    original = teias("2024-03-03", tuple(
        f"00:00:{offset+i+3:02d}\t{i+49},000\t{i+49},000" for i in range(3)
    ))
    write_day_outputs(original, tmp_path)
    build_manifest(tmp_path)
    record = read_json(tmp_path / "manifest/2024.json")["sources"]["teias"]["days"]["2024-03-03"]
    assert record["legacyOrdinalStart"] == offset
    assert record["validSamples"] == 3
    assert paths["frequency"].stat().st_size == 172800
    assert any("row-number" in w for w in validate_data_root(tmp_path)["warnings"])


def test_int16_endianness_limits_and_real_large_excursions(tmp_path):
    samples = encode_frequency_array([46.7233, None, 53.2767, 50.0001])
    path = tmp_path / "test.i16"
    write_frequency_i16(path, samples)
    assert path.read_bytes() == struct.pack("<hhhh", -32767, -32768, 32767, 1)
    assert read_frequency_i16(path) == samples
    for value in (46.7232, 53.2768, 1e300):
        with pytest.raises(ValueError):
            encode_frequency_array([value])
    package = teias(rows=("00:00:00\t49\t48,45678", "00:00:01\t50\t51,50001", "00:00:02\t51\t54,001"))
    assert package.encoded[:3].tolist() == [-15432, 15000, MISSING_SENTINEL]
    assert package.minimum_hz == pytest.approx(48.4568)
    assert package.meta["averageHz"] == pytest.approx(package.minute[0]["averageHz"])
    assert package.invalid_frequency_samples == 1


def test_teias_revision_repair_and_rejection_of_wrong_date_or_empty(monkeypatch, tmp_path):
    entry = TeiasEntry("2027-01-01", "20270101.csv", "slug", "text/csv", 0, "local")
    body = b";;;;00:00:00;0;49,900;01.01.2027;"
    monkeypatch.setattr(fetch_teias, "download_entry", lambda *a, **kw: (body, 200))
    first = fetch_teias.process_entry(entry, tmp_path)
    binary = tmp_path / "teias/2027/01/20270101.frequency.i16"
    assert fetch_teias.process_entry(entry, tmp_path)["status"] == "unchanged"
    binary.write_bytes(b"")
    fetch_teias.process_entry(entry, tmp_path)
    assert read_frequency_i16(binary)[0] == -1000
    body = body.replace(b"49,900", b"50,123")
    assert fetch_teias.process_entry(entry, tmp_path)["revision"]
    assert read_json(binary.with_name("20270101.meta.json"))["previousSha256"] == first["sha256"]
    body = body.replace(b"01.01.", b"02.01.")
    with pytest.raises(ValueError, match="gallery date"):
        fetch_teias.process_entry(entry, tmp_path)
    body = body.replace(b"02.01.", b"01.01.").replace(b"50,123", b"70,123")
    with pytest.raises(ValueError, match="No valid samples"):
        fetch_teias.process_entry(entry, tmp_path)
    assert read_frequency_i16(binary)[0] == 1230


def test_dst_offset_json_folds_and_nonexistent_times():
    data = json.dumps([
        {"timestamp": "2027-10-31T01:10:00Z", "frequency": 50.1},
        {"timestamp": "2027-10-31T02:10:00+02:00", "frequency": 49.9},
        {"timestamp": "2027-10-30T22:10:00Z", "frequency": 50.0},
    ]).encode()
    records = netz.parse_frequency_payload(data, requested_from="2027-10-31", requested_to="2027-10-31")
    normalized = netz.normalize_local_timestamps(records)
    assert normalized.samples_by_day["2027-10-31"] == {600: 50.0, 7800: 49.9, 11400: 50.1}
    assert normalized.first_timestamp_utc == "2027-10-30T22:10:00Z"
    assert normalized.last_timestamp_utc == "2027-10-31T01:10:00Z"
    assert local_to_utc_iso("2027-10-31", "02:10:00", "Europe/Berlin", fold=1) == normalized.last_timestamp_utc
    with pytest.raises(ValueError, match="Nonexistent"):
        local_to_utc_iso("2027-03-28", "02:10:00", "Europe/Berlin")
    plain = b"Datum;Zeit;Frequenz\n31.10.2027;02:00:00;50\n31.10.2027;02:00:00;50.1"
    records = netz.parse_frequency_payload(plain, requested_from="2027-10-31", requested_to="2027-10-31")
    assert netz.normalize_local_timestamps(records).duplicate_samples == 0


def test_german_invalid_values_are_not_forward_filled():
    records = [{"local_date": "2027-01-01", "local_time": f"00:00:0{i}", "frequency_hz": value}
               for i, value in enumerate([48.8, 54.2, 50.0, 50.1, 51.7])]
    validated = netz.validate_frequency_records(records, requested_from="2027-01-01", requested_to="2027-01-01")
    result = netz.normalize_local_timestamps(validated["records"])
    assert result.samples_by_day["2027-01-01"] == {0: 48.8, 2: 50.0, 3: 50.1, 4: 51.7}
    assert result.invalid_frequency_samples == 1
    assert result.raw_record_count == 5
    assert result.forward_filled_seconds == 0


def test_fallback_with_sparse_rows_preserves_second_occurrence_when_first_was_missing():
    data = b"Datum;Zeit;Frequenz\n31.10.2027;02:59:59;50.1\n31.10.2027;02:00:01;49.9"
    manual = import_netztransparenz.parse_netztransparenz_csv(data, source_url="test")["2027-10-31"]
    assert manual.encoded[7201] == MISSING_SENTINEL
    assert manual.encoded[10801] == -1000
    records = netz.parse_frequency_payload(data, requested_from="2027-10-31", requested_to="2027-10-31")
    result = netz.normalize_local_timestamps(records)
    assert result.samples_by_day["2027-10-31"] == {10799: 50.1, 10800: 50.1, 10801: 49.9}


def test_german_manual_import_cross_year_and_actual_coverage(monkeypatch, tmp_path):
    csv_file = tmp_path / "local.csv"
    csv_file.write_bytes(b"Datum;Zeit;Frequenz\n31.12.2026;23:59:59;48.9\n01.01.2027;00:00:01;50\n01.01.2027;00:00:09;51.1")
    root = tmp_path / "data"
    root.mkdir()
    (root / "status.json").write_text(json.dumps({"netztransparenz": {"lastSuccessfulDataDate": "2026-12-01"}}))
    monkeypatch.setattr(sys, "argv", ["import", "--input", str(csv_file), "--output-root", str(root / "netztransparenz/2026")])
    assert import_netztransparenz.main() == 0
    meta = read_json(root / "netztransparenz/2027/01/20270101.meta.json")
    assert meta["firstTimestampUtc"] == "2026-12-31T23:00:01Z"
    assert meta["lastTimestampUtc"] == "2026-12-31T23:00:09Z"
    assert meta["largestGapSeconds"] == 8 and meta["gapsOverFourSeconds"] == 1
    assert read_json(root / "status.json")["netztransparenz"]["lastSuccessfulDataDate"] == "2027-01-01"
    assert validate_data_root(root)["issues"] == []


def test_january_publication_lag_preserves_december_and_detects_daily_revisions(monkeypatch, tmp_path):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, 23, 40, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(netz, "datetime", Frozen)
    value = "50.001"
    def download(start, end, **_):
        if start.year == 2027:
            raise FileNotFoundError("no January ZIP yet")
        body = f"Datum;Zeit;Frequenz\n31.12.2026;00:00:00;{value}\n".encode()
        return {"data": body, "sourceUrl": "test", "httpStatus": 200, "sourceSize": len(body),
                "latestPublishedDate": "2026-12-31"}

    monkeypatch.setattr(netz, "download_official_zip", download)
    args = netz.build_parser().parse_args([
        "--from", "2026-12-31", "--source", "zip", "--refresh", "--output-root", str(tmp_path), "--request-delay", "0",
    ])
    result = netz.run(args)
    assert result["status"] == "partial"  # One observed second is not a complete day.
    assert result["incompleteDates"] == ["2026-12-31"]
    assert result["notYetPublishedDates"] == ["2027-01-01"]
    assert result["requestedTo"] == "2027-01-01"
    assert read_json(tmp_path / "status.json")["lastSuccessfulNetztransparenzDataDate"] == "2026-12-31"
    value = "50.0010"  # Monthly ZIP bytes changed, the daily samples did not.
    assert netz.run(args)["processed"][0]["status"] == "unchanged"
    value = "50.003"
    assert netz.run(args)["processed"][0]["status"] != "unchanged"
    path = tmp_path / "netztransparenz/2026/12/20261231.meta.json"
    assert read_json(path)["revisionDetected"] is True
    assert read_json(path)["averageHz"] == pytest.approx(50.003)
    assert validate_data_root(tmp_path)["issues"] == []


def test_data_writers_serialize_and_checkout_branch_tip():
    workflows = Path(".github/workflows")
    names = ("teias_daily_update", "netztransparenz_daily_update", "backfill_2026")
    groups = set()
    for name in names:
        text = (workflows / f"{name}.yml").read_text(encoding="utf-8")
        groups.add(next(line for line in text.splitlines() if line.startswith("  group: ")))
        assert "ref: ${{ github.ref }}" in text
        assert "cancel-in-progress: false" in text
        assert "git pull --rebase" in text
        assert "git push || true" not in text
        assert "git push --force" not in text
    assert len(groups) == 1

def test_refresh_rejects_incomplete_revision_and_processes_other_days(monkeypatch, tmp_path):
    payload = b"Datum;Zeit;Frequenz\n01.11.2026;00:00:00;50\n01.11.2026;00:00:01;50\n"
    def download(start, end, **kwargs):
        return {"data": payload, "sourceUrl": "test", "httpStatus": 200,
                "sourceSize": len(payload), "latestPublishedDate": "2026-11-02"}
    monkeypatch.setattr(netz, "download_official_zip", download)
    args = netz.build_parser().parse_args(["--from", "2026-11-01", "--to", "2026-11-02",
        "--source", "zip", "--refresh", "--output-root", str(tmp_path), "--request-delay", "0"])
    netz.run(args)
    path = netz.source_day_paths(tmp_path, "2026-11-01")["frequency"]
    original = path.read_bytes()
    payload = b"Datum;Zeit;Frequenz\n01.11.2026;00:00:00;50\n02.11.2026;00:00:00;50\n"
    result = netz.run(args)
    assert result["status"] == "partial"
    assert result["lastError"]["dates"] == ["2026-11-01"]
    assert [item["status"] for item in result["processed"]] == ["rejected", "critical"]
    assert path.read_bytes() == original
    assert netz.is_existing_valid(tmp_path, "2026-11-02")


def test_fill_missing_skips_unpublished_and_avoids_discovery(monkeypatch, tmp_path):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 5, tzinfo=UTC).astimezone(tz)
    monkeypatch.setattr(netz, "datetime", Frozen)
    def unexpected(*args, **kwargs):
        raise AssertionError("unexpected network call")
    monkeypatch.setattr(netz, "discover_frequency_endpoint", unexpected)
    args = netz.build_parser().parse_args(["--from", "2026-11-03", "--to", "2026-11-04",
        "--output-root", str(tmp_path), "--request-delay", "0"])
    result = netz.run(args)
    assert result["status"] == "not_yet_published"
    assert result["notYetPublishedDates"] == ["2026-11-03", "2026-11-04"]


def test_refresh_isolates_a_wrong_product_day_from_new_frequency_data(monkeypatch, tmp_path):
    payload = ("Datum;Zeit;Frequenz\n"
               + "01.11.2026;00:00:00;50\n"
               + "01.11.2026;00:00:01;50\n").encode()

    def download(*args, **kwargs):
        return {"data": payload, "sourceUrl": "test", "httpStatus": 200,
                "sourceSize": len(payload), "latestPublishedDate": "2026-11-02"}

    monkeypatch.setattr(netz, "download_official_zip", download)
    args = netz.build_parser().parse_args(["--from", "2026-11-01", "--to", "2026-11-02",
        "--source", "zip", "--refresh", "--output-root", str(tmp_path), "--request-delay", "0"])
    netz.run(args)
    path = netz.source_day_paths(tmp_path, "2026-11-01")["frequency"]
    original = path.read_bytes()
    payload = ("Datum;Zeit;Frequenz\n" + "01.11.2026;00:00:00;500\n" * 10
               + "02.11.2026;00:00:00;50.003\n").encode()
    result = netz.run(args)
    assert result["lastError"]["dates"] == ["2026-11-01"]
    assert path.read_bytes() == original
    assert netz.is_existing_valid(tmp_path, "2026-11-02")


def test_inventory_can_skip_zip_postback_without_hiding_new_days(monkeypatch):
    file = {"filename": "test.zip", "start": date(2026, 12, 1), "end": date(2026, 12, 12)}
    posts = []
    monkeypatch.setattr(netz, "discover_official_frequency_files",
                        lambda *a, **kw: {"files": [file], "latestPublishedDate": "2026-12-12"})
    monkeypatch.setattr(netz, "postback_download_file",
                        lambda item, **kw: posts.append(item["filename"]) or b"PK")
    start, end = date(2026, 12, 12), date(2026, 12, 13)
    assert netz.download_official_zip(start, end, missing_dates=[end])["data"] is None
    assert not posts
    assert netz.download_official_zip(start, end, missing_dates=[start, end])["data"] == b"PK"
    assert posts == ["test.zip"]


def test_teias_rejects_less_complete_revision_and_repairs_helpers(monkeypatch, tmp_path):
    entry = TeiasEntry('2027-01-01', '20270101.csv', 'slug', 'text/csv', 0, 'local')
    body = b'00:00:00\t1,000\t49,900\n00:00:01\t2,000\t49,901'
    monkeypatch.setattr(fetch_teias, 'download_entry', lambda *a, **kw: (body, 200))
    fetch_teias.process_entry(entry, tmp_path)
    directory = tmp_path / 'teias/2027/01'
    meta = directory / '20270101.meta.json'
    original = meta.read_bytes()
    body = b'00:00:00\t1,000\t49,900'
    with pytest.raises(ValueError, match='fewer valid samples'):
        fetch_teias.process_entry(entry, tmp_path)
    assert meta.read_bytes() == original
    body += b'\n00:00:01\t2,000\t49,901'
    minute = directory / '20270101.minute.json'
    minute.write_text('broken', encoding='utf-8')
    assert fetch_teias.process_entry(entry, tmp_path)['status'] != 'unchanged'
    assert isinstance(read_json(minute), list)


def test_incomplete_automatic_day_is_retried(monkeypatch, tmp_path):
    payload = b"Datum;Zeit;Frequenz\n01.11.2026;00:00:00;50\n"
    calls = []
    def download(*args, **kwargs):
        calls.append(1)
        return {"data": payload, "sourceUrl": "test", "httpStatus": 200,
                "sourceSize": len(payload), "latestPublishedDate": "2026-11-01"}
    monkeypatch.setattr(netz, "download_official_zip", download)
    args = netz.build_parser().parse_args(["--from", "2026-11-01", "--to", "2026-11-01",
        "--source", "zip", "--output-root", str(tmp_path), "--request-delay", "0"])
    assert netz.run(args)["status"] == "partial"
    payload += b"01.11.2026;00:00:01;50.001\n"
    assert netz.run(args)["status"] == "partial"
    assert len(calls) == 2
    assert read_json(tmp_path / "netztransparenz/2026/11/20261101.meta.json")["validSamples"] == 2
