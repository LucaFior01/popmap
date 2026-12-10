"""Tests for reading the UN's World Population Prospects files."""

import io
import json
import zipfile

import pandas as pd
import pytest

from popmap.world import wpp

HEADER = "SortOrder,LocID,Notes,ISO3_code,ISO2_code,LocTypeName,Location,Time,TPopulation1Jan\n"


def listing(*paths):
    """A downloads.json nested like the real one, holding `paths`."""
    files = [{"Path": p, "Name": p.rsplit("/", 1)[-1]} for p in paths]
    return json.dumps({"Folders": [{"MajorGroup": [{"SubGroup": [{"Item": [{"File": files}]}]}]}]})


def indicators(rows):
    return pd.read_csv(io.StringIO(HEADER + "\n".join(rows)))


MAIN = indicators(
    [
        ",900,,,,World,World,2023,8000.0",
        ",900,,,,World,World,2024,8100.0",
        ",380,,ITA,IT,Country/Area,Italy,2023,59000.4996",
        ",380,,ITA,IT,Country/Area,Italy,2024,58900.5004",
        ",768,,TGO,TG,Country/Area,Togo,2023,9000",
        ",768,,TGO,TG,Country/Area,Togo,2024,9100",
    ]
)
UPDATE = indicators(
    [",768,,TGO,TG,Country/Area,Togo,2023,8000", ",768,,TGO,TG,Country/Area,Togo,2024,8100"]
)


CSV_DIR = "assets/Excel Files/1_Indicator (Standard)/CSV_FILES/"


def test_file_urls_find_the_indicators_and_the_update_of_the_same_edition():
    found = wpp.file_urls(
        listing(
            CSV_DIR + "WPP2024_Demographic_Indicators_Medium.csv.gz",
            CSV_DIR + "WPP2024_TotalPopulationBySex.csv.gz",
            "assets/Excel Files/1_Indicator (Standard)/WPP2024_CSV_files_update.zip",
            "assets/old/WPP2022_CSV_files_update.zip",
        )
    )
    assert found.edition == 2024
    assert found.indicators_url == (
        "https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20%28Standard%29/"
        "CSV_FILES/WPP2024_Demographic_Indicators_Medium.csv.gz"
    )
    assert found.update_url is not None and found.update_url.endswith(
        "WPP2024_CSV_files_update.zip"
    )


def test_file_urls_refuse_a_listing_without_one_indicators_file():
    with pytest.raises(wpp.WppFormatError, match="Expected one"):
        wpp.file_urls(listing("assets/WPP2024_TotalPopulationBySex.csv.gz"))


def test_countries_are_in_persons_with_projections_flagged_from_the_edition_year():
    table = wpp.countries(MAIN, edition=2024, last_year=2024)
    italy = table[table["iso3"] == "ITA"]
    assert list(italy["population"]) == [59_000_500, 58_900_500]  # rounded, not truncated
    assert list(italy["projection"]) == [False, True]
    assert set(table["iso3"]) == {"ITA", "TGO"}  # the World row is not a country
    assert wpp.countries(MAIN, 2024, last_year=2023)["year"].max() == 2023


def test_update_replaces_a_country_and_corrects_the_world_total():
    updated = wpp.apply_update(MAIN, UPDATE)
    togo = wpp.countries(updated, 2024, 2024).query("iso3 == 'TGO'")
    assert list(togo["population"]) == [8_000_000, 8_100_000]
    world = wpp.world_total(MAIN, UPDATE, 2024)
    assert list(world["population"]) == [
        7_000_000,
        7_100_000,
    ]  # 8.0 and 8.1 million, minus Togo's million


def test_read_update_takes_the_indicators_member_of_the_zip(tmp_path):
    path = tmp_path / "WPP2024_CSV_files_update.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "WPP2024_Demographic_Indicators_Medium_Update.csv",
            HEADER + ",768,,TGO,TG,Country/Area,Togo,2023,8000\n",
        )
        archive.writestr("WPP2024_TotalPopulationBySex_Medium_Update.csv", "x\n")
    assert list(wpp.read_update(path)["TPopulation1Jan"]) == [8000]
