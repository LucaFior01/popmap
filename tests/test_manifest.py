import json

from popmap.manifest import (
    FileChange,
    compare_downloads,
    downloads_to_json,
    load_previous_downloads,
)
from popmap.raw_cache import DownloadRecord

BASE = "https://demo.istat.it/data/posas/"


def record(name: str, sha: str, when: str = "2026-11-01T00:00:00+00:00") -> DownloadRecord:
    return DownloadRecord(url=BASE + name, retrieved_at=when, size_bytes=10, sha256=sha)


def test_nothing_changed_even_if_downloaded_again_later():
    previous = [record("POSAS_2025_it_Comuni.zip", "aa")]
    current = [record("POSAS_2025_it_Comuni.zip", "aa", when="2026-12-01T00:00:00+00:00")]
    assert compare_downloads(previous, current) == []


def test_new_year_is_reported_as_new():
    previous = [record("POSAS_2025_it_Comuni.zip", "aa")]
    current = [*previous, record("POSAS_2026_it_Comuni.zip", "bb")]
    assert compare_downloads(previous, current) == [
        FileChange("new", BASE + "POSAS_2026_it_Comuni.zip", None, "bb")
    ]


def test_changed_checksum_is_a_revision():
    changes = compare_downloads(
        [record("POSAS_2025_it_Comuni.zip", "aa")], [record("POSAS_2025_it_Comuni.zip", "cc")]
    )
    assert changes == [FileChange("revised", BASE + "POSAS_2025_it_Comuni.zip", "aa", "cc")]


def test_file_no_longer_offered_is_reported():
    changes = compare_downloads([record("POSAS_2019_it_Comuni.zip", "aa")], [])
    assert [change.kind for change in changes] == ["removed"]


def test_first_run_reports_every_file_as_new():
    current = [record("POSAS_2026_it_Comuni.zip", "bb"), record("POSAS_2025_it_Comuni.zip", "aa")]
    changes = compare_downloads([], current)
    assert [change.kind for change in changes] == ["new", "new"]
    assert [change.url for change in changes] == sorted(r.url for r in current)  # sorted


def test_descriptions_name_the_file():
    revised = FileChange("revised", BASE + "POSAS_2025_it_Comuni.zip", "a" * 64, "b" * 64)
    assert revised.describe() == (
        "Revised: POSAS_2025_it_Comuni.zip (checksum aaaaaaaaaaaa -> bbbbbbbbbbbb)"
    )
    assert FileChange("new", BASE + "x.zip", None, "b").describe() == "New file: x.zip"


def test_manifest_round_trip(tmp_path):
    records = [record("POSAS_2026_it_Comuni.zip", "bb"), record("POSAS_2025_it_Comuni.zip", "aa")]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"downloads": downloads_to_json(records)}))
    assert load_previous_downloads(path) == sorted(records, key=lambda r: r.url)


def test_missing_manifest_means_no_previous_downloads(tmp_path):
    assert load_previous_downloads(tmp_path / "manifest.json") == []
