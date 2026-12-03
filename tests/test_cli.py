from popmap import cli
from popmap.http import SourceUnavailableError


def test_source_problem_exits_with_1_and_explains(monkeypatch, capsys):
    def fail():
        raise SourceUnavailableError("demo.istat.it answered 429")

    monkeypatch.setattr(cli, "run_fetch_population", fail)
    assert cli.main(["fetch-population"]) == 1
    error = capsys.readouterr().err
    assert "previous outputs are unchanged" in error
    assert "429" in error
