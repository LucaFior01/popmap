import json

from popmap import cli
from popmap.http import SourceUnavailableError
from popmap.raw_cache import DownloadRecord


def test_source_problem_exits_with_1_and_explains(monkeypatch, capsys):
    def fail():
        raise SourceUnavailableError("demo.istat.it answered 429")

    monkeypatch.setitem(cli.COMMANDS, "fetch-population", (fail, "help"))
    assert cli.main(["fetch-population"]) == 1
    error = capsys.readouterr().err
    assert "previous outputs are unchanged" in error
    assert "429" in error


def test_changes_are_reported_only_for_the_steps_own_files(tmp_path, monkeypatch, capsys):
    def record(url: str, sha: str) -> dict[str, object]:
        return {"url": url, "retrieved_at": "2026-12-01T00:00:00Z", "size_bytes": 1, "sha256": sha}

    posas = "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"
    old_boundaries = "https://www.istat.it/x/Limiti01012025_g.zip"
    new_boundaries = "https://www.istat.it/x/Limiti01012026_g.zip"
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"downloads": [record(posas, "aa"), record(old_boundaries, "bb")]})
    )
    monkeypatch.setattr(cli, "MANIFEST", manifest)

    current = DownloadRecord(new_boundaries, "2026-12-04T00:00:00Z", 1, "cc")
    cli.report_changes([current], lambda url: "Limiti" in url)
    output = capsys.readouterr().out
    assert "Limiti01012026_g.zip" in output
    assert "Limiti01012025_g.zip" in output  # the boundary file it replaces is reported gone
    assert "POSAS" not in output  # another step's file is not reported as removed


def test_release_changes_count_only_bulk_files(tmp_path, monkeypatch, capsys):
    def record(url: str, sha: str) -> dict[str, object]:
        return {"url": url, "retrieved_at": "2026-12-01T00:00:00Z", "size_bytes": 1, "sha256": sha}

    posas = "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"
    situas = "https://situas-servizi.istat.it/publish/reportspooljson?pfun=129"
    previous = tmp_path / "previous.json"
    current = tmp_path / "manifest.json"
    monkeypatch.setattr(cli, "MANIFEST", current)

    previous.write_text(json.dumps({"downloads": [record(posas, "aa"), record(situas, "s1")]}))
    current.write_text(json.dumps({"downloads": [record(posas, "aa"), record(situas, "s2")]}))
    assert (
        cli.main(["release-changes", str(previous)]) == cli.NO_RELEASE
    )  # SITUAS alone is no release

    current.write_text(json.dumps({"downloads": [record(posas, "bb"), record(situas, "s2")]}))
    assert cli.main(["release-changes", str(previous)]) == 0
    assert "Revised: POSAS_2026_it_Comuni.zip" in capsys.readouterr().out
