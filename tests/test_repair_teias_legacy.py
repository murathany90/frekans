from array import array
from pathlib import Path
import hashlib

from scripts import repair_teias_legacy as repair
from scripts.normalize_frequency import MISSING_SENTINEL, write_frequency_i16


def test_prepare_recovers_frequency_column_and_rejects_changed_source(tmp_path, monkeypatch):
    raw = b'00:00:45\t46,000\t49,941\n00:00:46\t47,000\t49,942\n00:00:47\t48,000\t49,943\n00:00:48\t49,000\t49,944\n00:00:49\t50,000\t49,945\n00:00:50\t51,000\t49,946\n00:00:51\t52,000\t49,947\n00:00:52\t53,000\t49,948\n00:00:53\t54,000\t49,949\n'
    old = array('h', [MISSING_SENTINEL] * 86400)
    old[45:54] = array('h', [MISSING_SENTINEL] * 3 + [-10000, 0, 10000] + [MISSING_SENTINEL] * 3)
    path = tmp_path / 'day.frequency.i16'
    write_frequency_i16(path, old)
    meta = {'localDate': '2024-01-01', 'sourceUrl': 'https://example.test/source', 'sha256': hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(repair, 'fetch', lambda *args: (raw, 200))
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert row['result'] == 'repaired'
    assert list(package.encoded[45:54]) == [-590, -580, -570, -560, -550, -540, -530, -520, -510]
    assert row['old_valid'] == 3 and row['new_valid'] == 9
    meta['sha256'] = 'different'
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert row['result'] == 'failed' and package is None
    assert 'SHA-256' in row['detail']
    assert path.read_bytes() == old.tobytes()


def test_rejects_changes_outside_signature_and_untrusted_hosts(tmp_path, monkeypatch):
    import pytest
    raw = b'00:00:45\t46,000\t49,941\n00:00:46\t47,000\t49,942\n00:00:47\t48,000\t49,943\n00:00:48\t49,000\t49,944\n00:00:49\t50,000\t49,945\n00:00:50\t51,000\t49,946\n00:00:51\t52,000\t49,947\n00:00:52\t53,000\t49,948\n00:00:53\t54,000\t49,949\n'
    old = array('h', [MISSING_SENTINEL] * 86400)
    old[45:54] = array('h', [MISSING_SENTINEL] * 3 + [-10000, 0, 10000] + [MISSING_SENTINEL] * 3)
    old[100] = -50
    path = tmp_path / 'day.frequency.i16'
    write_frequency_i16(path, old)
    meta = {'localDate': '2024-01-01', 'sourceUrl': 'https://example.test/source', 'sha256': hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(repair, 'fetch', lambda *args: (raw, 200))
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert package is None and 'outside signature window' in row['detail']
    assert repair.local_source(tmp_path, '2024-01-01', meta['sha256']) is None
    (tmp_path / '20240101.csv').write_bytes(raw)
    assert repair.local_source(tmp_path, '2024-01-01', meta['sha256']) == raw
    repair.check_url('https://webim.teias.gov.tr/file/test?download')
    for url in ('http://webim.teias.gov.tr/x', 'https://webim.teias.gov.tr.evil.test/x', 'https://user@webim.teias.gov.tr/x'):
        with pytest.raises(ValueError):
            repair.check_url(url)


def test_allows_only_missing_out_of_band_sample_outside_window(tmp_path, monkeypatch):
    raw = b'00:00:45\t46,000\t49,941\n00:00:46\t47,000\t49,942\n00:00:47\t48,000\t49,943\n00:00:48\t49,000\t49,944\n00:00:49\t50,000\t49,945\n00:00:50\t51,000\t49,946\n00:00:51\t52,000\t49,947\n00:00:52\t53,000\t49,948\n00:00:53\t54,000\t49,949\n00:01:40\t101,000\t48,959\n'
    old = array('h', [MISSING_SENTINEL] * 86400)
    old[45:54] = array('h', [MISSING_SENTINEL] * 3 + [-10000, 0, 10000] + [MISSING_SENTINEL] * 3)
    path = tmp_path / 'day.frequency.i16'
    write_frequency_i16(path, old)
    meta = {'localDate': '2024-01-01', 'sourceUrl': 'https://example.test/source', 'sha256': hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(repair, 'fetch', lambda *args: (raw, 200))
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert row['result'] == 'repaired' and package.encoded[100] == -10410
    assert 'second 100 = 48.9590 Hz' in row['detail']
    old[100] = -10500
    write_frequency_i16(path, old)
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert package is None and 'unsafe' in row['detail']
    raw = raw.replace(b'48,959', b'49,959')
    meta['sha256'] = hashlib.sha256(raw).hexdigest()
    old[100] = MISSING_SENTINEL
    write_frequency_i16(path, old)
    row, package = repair.prepare((path, 45, meta), 1, 1)
    assert package is None and 'unsafe' in row['detail']
