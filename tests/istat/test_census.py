"""Tests for the census series 1951-2001 (ADR 0014).

The fixture is a real SDMX-CSV response (10 December 2026) for Valsamoggia
(037061, created in 2014 from five municipalities, yet with a 1951 figure:
the series is on today's boundaries) and Italy, every year ISTAT has,
1951-2024.
"""

from pathlib import Path

import httpx
import pandas as pd
import pytest

from popmap.http import ThrottledClient
from popmap.istat.census import (
    CENSUS_DATES,
    CENSUS_FLOW,
    CensusFormatError,
    census_url,
    fetch_census,
    parse_census_csv,
    read_census,
)

FIXTURES = Path(__file__).parent / "fixtures"
RESPONSE = (FIXTURES / "sdmx_census_valsamoggia_italy.csv").read_text(encoding="utf-8")
VALSAMOGGIA = "037061"
VALSAMOGGIA_1951 = 23723
ITALY_1951 = 47515537


def only_valsamoggia_in_italy(text: str = RESPONSE) -> str:
    """The real response with Italy's figures replaced by Valsamoggia's, so the totals agree."""
    lines = text.splitlines()
    ours = {
        line.split(",")[10]: line.split(",")[11]
        for line in lines[1:]
        if line.split(",")[2] == VALSAMOGGIA
    }
    fixed = [lines[0]]
    for line in lines[1:]:
        fields = line.split(",")
        if fields[2] == "IT":
            fields[11] = ours[fields[10]]
        fixed.append(",".join(fields))
    return "\n".join(fixed) + "\n"


def with_extra_municipality(text: str, code: str, years: list[int], value: int) -> str:
    """Add a municipality with `value` in `years`, and add it to Italy too."""
    lines = text.splitlines()
    template = next(line for line in lines[1:] if line.split(",")[2] == VALSAMOGGIA)
    out = [lines[0]]
    for line in lines[1:]:
        fields = line.split(",")
        if fields[2] == "IT" and int(fields[10]) in years:
            fields[11] = str(int(fields[11]) + value)
        out.append(",".join(fields))
    for year in years:
        fields = template.split(",")
        fields[2], fields[10], fields[11] = code, str(year), str(value)
        out.append(",".join(fields))
    return "\n".join(out) + "\n"


def test_url_asks_every_area_and_every_year() -> None:
    url = census_url()
    assert url.endswith(f"/{CENSUS_FLOW}/A..RESPOP_AV.T.TOTAL.ALL.TOTAL.ALL.ALL")


def test_keeps_municipalities_and_census_years_before_2002() -> None:
    table = parse_census_csv(only_valsamoggia_in_italy())
    assert list(table.columns) == ["municipality_code", "year", "population"]
    assert set(table["municipality_code"]) == {VALSAMOGGIA}  # Italy's row is a check only
    assert sorted(table["year"]) == sorted(CENSUS_DATES)  # 2011 and 2018-2024 are dropped
    first = table[table["year"] == 1951]["population"].item()
    assert first == VALSAMOGGIA_1951


def test_municipalities_must_add_up_to_italy() -> None:
    # The real response: one municipality is far from Italy's 47.5 million.
    with pytest.raises(CensusFormatError, match="47,515,537"):
        parse_census_csv(RESPONSE)


def test_a_municipality_missing_from_early_censuses_is_refused() -> None:
    text = with_extra_municipality(only_valsamoggia_in_italy(), "099999", [1971, 1981], 10)
    with pytest.raises(CensusFormatError, match="EMPTY_BEFORE_CREATION"):
        parse_census_csv(text)


def test_vajont_gets_zero_before_it_existed() -> None:
    years = [1971, 1981, 1991, 2001]
    text = with_extra_municipality(only_valsamoggia_in_italy(), "093052", years, 1000)
    table = parse_census_csv(text)
    vajont = table[table["municipality_code"] == "093052"].set_index("year")["population"]
    assert vajont.to_dict() == {1951: 0, 1961: 0, 1971: 1000, 1981: 1000, 1991: 1000, 2001: 1000}


def test_written_table_reads_back_the_same(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Accept"].startswith("application/vnd.sdmx.data+csv")
        return httpx.Response(200, text=only_valsamoggia_in_italy())

    client = ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)
    fetched = fetch_census(client, tmp_path)
    table, record = read_census(tmp_path)
    pd.testing.assert_frame_equal(
        table.sort_values(["year", "municipality_code"], ignore_index=True), fetched
    )
    assert record.url == census_url()
    assert len(record.sha256) == 64
    header = (tmp_path / "istat_census.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header == "municipality_code,1951,1961,1971,1981,1991,2001"
