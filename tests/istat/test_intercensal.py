"""Tests for the yearly reconstructions 1982-2001 (ADR 0016).

Fixtures are real excerpts, taken 11 December 2026:

- `ricostruzione_1982_1991_affile_excerpt.csv`: five rows of the Roma file
  in `RICOSTRUZIONE_1982_1991_TUTTO.zip` for Affile (058001): ages 0, 85
  ("85 and over") and 99 (all ages) for both sexes, and all ages for each sex.
- `ricostruzione_1982_1991_italy_excerpt.csv`: the national all-ages row of
  the aggregates file.
- `sdmx_ricpopres2001_fiumicino_italy.csv`: the SDMX-CSV rows of dataflow
  164_305 for Fiumicino (058120, split from Roma in 1992: 0 before it
  existed) and Italy, 1991-2001.
"""

import io
import zipfile
from pathlib import Path

import httpx
import pandas as pd
import pytest

from popmap.http import ThrottledClient
from popmap.istat import demo_site
from popmap.istat.intercensal import (
    NOT_RECONSTRUCTED,
    PERIOD_1982_1991,
    PERIOD_1992_2001,
    IntercensalFormatError,
    fetch_intercensal,
    parse_1982_1991_zip,
    parse_1992_2001_csv,
    read_downloads,
    read_period,
    url_1992_2001,
)

FIXTURES = Path(__file__).parent / "fixtures"
AFFILE = (FIXTURES / "ricostruzione_1982_1991_affile_excerpt.csv").read_text(encoding="utf-8")
ITALY_82 = (FIXTURES / "ricostruzione_1982_1991_italy_excerpt.csv").read_text(encoding="utf-8")
SDMX_92 = (FIXTURES / "sdmx_ricpopres2001_fiumicino_italy.csv").read_text(encoding="utf-8")
AFFILE_1982, AFFILE_1991 = 1537, 1547  # the all-ages, both-sexes row
FIUMICINO = "058120"


def italy_row_equal_to_affile() -> str:
    """The aggregates file with Italy's figures replaced by Affile's, so the totals agree."""
    header = ITALY_82.splitlines()[0]
    affile = next(line for line in AFFILE.splitlines() if ";T;99;" in line)
    values = affile.split(";")[6:]
    return header + "\n" + ";".join(["Totale", "000", "ITALIA", "T", "99", *values]) + "\n"


def zip_of(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text.encode("utf-8"))
    return buffer.getvalue()


def affile_zip(aggregates: str | None = None) -> bytes:
    return zip_of(
        {
            "RICOSTRUZIONE_1982_1991_PROVINCIA_058_ROMA.csv": AFFILE,
            "RICOSTRUZIONE_1982_1991_AGGREGAZIONI_TERRITORIALI.csv": aggregates
            or italy_row_equal_to_affile(),
        }
    )


def sdmx_with_italy_equal_to_fiumicino() -> str:
    """The real response with Italy's figures replaced by Fiumicino's."""
    lines = SDMX_92.splitlines()
    ours = {f[6]: f[7] for f in (line.split(",") for line in lines[1:]) if f[2] == FIUMICINO}
    out = [lines[0]]
    for line in lines[1:]:
        fields = line.split(",")
        if fields[2] == "IT":
            fields[7] = ours[fields[6]]
        out.append(",".join(fields))
    return "\n".join(out) + "\n"


def test_1982_file_keeps_the_all_ages_both_sexes_row():
    table = parse_1982_1991_zip(affile_zip())
    affile = table[table["municipality_code"] == "058001"].set_index("year")["population"]
    assert affile[1982] == AFFILE_1982  # not the sum of every row, which counts people twice
    assert affile[1991] == AFFILE_1991
    assert list(affile.index) == list(PERIOD_1982_1991.years)


def test_1982_file_gives_municipalities_created_in_the_decade_zero():
    table = parse_1982_1991_zip(affile_zip())
    created = table[table["municipality_code"].isin(NOT_RECONSTRUCTED)]
    assert len(created) == len(NOT_RECONSTRUCTED) * len(PERIOD_1982_1991.years)
    assert (created["population"] == 0).all()


def test_1982_file_must_add_up_to_italy():
    # The real national row: one municipality is far from Italy's 56.5 million.
    with pytest.raises(IntercensalFormatError, match="56,524,064"):
        parse_1982_1991_zip(affile_zip(ITALY_82))


def test_1982_file_without_aggregates_is_refused():
    content = zip_of({"RICOSTRUZIONE_1982_1991_PROVINCIA_058_ROMA.csv": AFFILE})
    with pytest.raises(IntercensalFormatError, match="aggregates"):
        parse_1982_1991_zip(content)


def test_1992_response_drops_1991_which_is_the_census_count():
    table = parse_1992_2001_csv(sdmx_with_italy_equal_to_fiumicino())
    assert sorted(table["year"].unique()) == list(PERIOD_1992_2001.years)
    fiumicino = table.set_index("year")["population"]
    assert fiumicino[1992] == 0  # still part of Roma on 1 January 1992
    assert fiumicino[1993] > 40_000


def test_1992_response_must_add_up_to_italy():
    with pytest.raises(IntercensalFormatError, match="ISTAT's figure for Italy"):
        parse_1992_2001_csv(SDMX_92)


def test_1992_url_asks_every_area_on_1_january():
    assert url_1992_2001().endswith("/164_305_DF_DCIS_RICPOPRES2001_23/A..JAN.TOTAL.9")


def test_page_link_to_the_whole_of_italy_file():
    page = (FIXTURES / "ric82.html").read_text(encoding="utf-8")
    assert demo_site.reconstruction_1982_url(page) == (
        "https://demo.istat.it/data/ricostruzione8291/RICOSTRUZIONE_1982_1991_TUTTO.zip"
    )


def test_fetched_tables_read_back_the_same(tmp_path: Path):
    page = (FIXTURES / "ric82.html").read_text(encoding="utf-8")
    zip_url = demo_site.reconstruction_1982_url(page)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == demo_site.RIC82_PAGE_URL:
            return httpx.Response(200, text=page)
        if url == zip_url:
            return httpx.Response(200, content=affile_zip())
        assert url == url_1992_2001()
        assert request.headers["Accept"].startswith("application/vnd.sdmx.data+csv")
        return httpx.Response(200, text=sdmx_with_italy_equal_to_fiumicino())

    client = ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)
    fetched = fetch_intercensal(client, tmp_path)
    for period in (PERIOD_1982_1991, PERIOD_1992_2001):
        pd.testing.assert_frame_equal(
            read_period(period, tmp_path).sort_values(
                ["year", "municipality_code"], ignore_index=True
            ),
            fetched[period.name],
        )
    assert [record.url for record in read_downloads(tmp_path)] == [zip_url, url_1992_2001()]
