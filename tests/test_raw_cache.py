import hashlib

from popmap.raw_cache import sha256_hex, store

URL = "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"
WHEN = "2026-12-04T10:00:00+00:00"


def test_checksum_matches_hashlib():
    assert sha256_hex(b"abc") == hashlib.sha256(b"abc").hexdigest()


def test_store_writes_file_named_by_checksum_and_records_it(tmp_path):
    cached = store(b"zip bytes", URL, tmp_path, WHEN)
    checksum = sha256_hex(b"zip bytes")
    assert cached.path == tmp_path / f"{checksum}-POSAS_2026_it_Comuni.zip"
    assert cached.path.read_bytes() == b"zip bytes"
    assert cached.record.url == URL
    assert cached.record.retrieved_at == WHEN
    assert cached.record.size_bytes == 9
    assert cached.record.sha256 == checksum


def test_identical_content_is_stored_once(tmp_path):
    first = store(b"same", URL, tmp_path, WHEN)
    second = store(b"same", URL, tmp_path, "2027-01-04T10:00:00+00:00")
    assert first.path == second.path
    assert len(list(tmp_path.iterdir())) == 1
    assert second.record.retrieved_at == "2027-01-04T10:00:00+00:00"


def test_revised_content_under_same_url_is_a_new_file(tmp_path):
    old = store(b"version 1", URL, tmp_path, WHEN)
    new = store(b"version 2", URL, tmp_path, WHEN)
    assert old.path != new.path
    assert old.record.sha256 != new.record.sha256
    assert old.path.read_bytes() == b"version 1"  # the old version is kept


def test_no_partial_file_left_behind(tmp_path):
    store(b"data", URL, tmp_path, WHEN)
    assert not any(p.name.endswith(".partial") for p in tmp_path.iterdir())
