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

    def write(root, scope, records):
        (root / scope).mkdir(parents=True, exist_ok=True)
        (root / scope / "manifest.json").write_text(json.dumps({"downloads": records}))

    posas = "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"
    situas = "https://situas-servizi.istat.it/publish/reportspooljson?pfun=129"
    listing = "https://population.un.org/wpp/assets/downloads.json"
    previous, current = tmp_path / "previous", tmp_path / "data"
    monkeypatch.setattr(cli, "SITE_DATA_ROOT", current)

    write(previous, "italy", [record(posas, "aa"), record(situas, "s1")])
    write(current, "italy", [record(posas, "aa"), record(situas, "s2")])
    write(previous, "world", [record(listing, "l1")])
    write(current, "world", [record(listing, "l2")])
    # A new SITUAS report or UN file list alone is no release.
    assert cli.main(["release-changes", str(previous)]) == cli.NO_RELEASE

    write(current, "italy", [record(posas, "bb"), record(situas, "s2")])
    assert cli.main(["release-changes", str(previous)]) == 0
    assert "Revised: POSAS_2026_it_Comuni.zip" in capsys.readouterr().out


def test_release_files_of_every_scope_are_recognised():
    assert cli.is_release_file(cli.EUROPE_POPULATION_URL)
    assert cli.is_release_file(
        "https://population.un.org/wpp/assets/x/WPP2024_Demographic_Indicators_Medium.csv.gz"
    )
    assert cli.is_release_file(
        "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip"
    )
    assert cli.is_release_file("https://gisco-services.ec.europa.eu/x/NUTS_RG_20M_2024_3035.gpkg")
    assert not cli.is_release_file("https://gisco-services.ec.europa.eu/x/datasets.json")


def test_build_runs_only_the_scopes_asked_for(monkeypatch):
    ran = []
    monkeypatch.setitem(cli.BUILDS, "world", lambda: ran.append("world"))
    monkeypatch.setitem(cli.BUILDS, "europe", lambda: ran.append("europe"))
    monkeypatch.setattr(
        cli, "build_cartograms", lambda scope, folder: ran.append(f"{scope} cartograms") or []
    )
    assert cli.main(["build", "--scope", "world"]) == 0
    assert ran == ["world", "world cartograms"]
