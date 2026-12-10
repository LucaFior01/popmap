"""Tests for the Europe scope, on a miniature interim folder.

Country AA has one NUTS 2 region (AA1) with two NUTS 3 regions; AA12 has
no figure in 2015. Country BB has shapes but no figures at all.
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from popmap.europe import fetch, gisco
from popmap.europe.adapter import EuropeAdapter, EuropeAdapterError, status_flags
from popmap.europe.validate import validate_europe
from popmap.harmonise import harmonise, harmonise_adapter
from popmap.validate import ValidationError


def shapes() -> gpd.GeoDataFrame:
    rows = [
        ("AA", 0, "AA", "Aland", "Country A", box(0, 0, 2, 1)),
        ("AA1", 2, "AA", "Region", "Country A", box(0, 0, 2, 1)),
        ("AA11", 3, "AA", "North", "Country A", box(0, 0, 1, 1)),
        ("AA12", 3, "AA", "South", "Country A", box(1, 0, 2, 1)),
        ("BB", 0, "BB", "Beland", "Country B", box(3, 0, 4, 1)),
        ("BB1", 2, "BB", "B region", "Country B", box(3, 0, 4, 1)),
        ("BB11", 3, "BB", "B area", "Country B", box(3, 0, 4, 1)),
    ]
    columns = ["NUTS_ID", "LEVL_CODE", "CNTR_CODE", "NAME_LATN", "NAME_ENGL", "geometry"]
    frame = pd.DataFrame(rows, columns=columns)
    frame["geometry"] = [box(*(1_000_000 * x for x in g.bounds)) for g in frame["geometry"]]
    return gpd.GeoDataFrame(frame, geometry="geometry", crs=3035)


@pytest.fixture
def interim(tmp_path: Path) -> Path:
    folder = tmp_path / "europe"
    folder.mkdir()
    shapes().to_parquet(folder / fetch.SHAPES_TABLE)
    rows = [
        ("AA11", 2013, 90, ""),  # before FIRST_YEAR: ignored
        ("AA11", 2014, 100, ""),
        ("AA12", 2014, 50, "b"),
        ("AA11", 2015, 101, "p"),
        ("AA1", 2014, 150, ""),
        ("AA", 2014, 150, ""),
        ("AA1", 2015, 152, ""),
    ]
    pd.DataFrame(rows, columns=["geo", "year", "population", "status"]).to_parquet(
        folder / fetch.POPULATION_TABLE
    )
    sources = {"nuts_version": "2024", "eurostat_updated": "2026-11-19", "downloads": []}
    (folder / fetch.SOURCES_FILE).write_text(json.dumps(sources))
    return folder


def test_status_letters_become_flags():
    assert status_flags("") == ""
    assert status_flags("bep") == "break;estimate"
    with pytest.raises(EuropeAdapterError, match="Unknown"):
        status_flags("z")


def test_units_nest_by_code_and_leave_out_countries_without_figures(interim):
    adapter = EuropeAdapter(interim)
    units = adapter.units().set_index(["level", "code"])
    assert sorted(units.index.get_level_values("code")) == ["AA", "AA1", "AA11", "AA12", "EUROPE"]
    assert units.loc[("nuts3", "AA12"), "parent_code"] == "AA1"
    assert units.loc[("nuts2", "AA1"), "parent_code"] == "AA"
    assert units.loc[("country", "AA"), "name_en"] == "Country A"
    assert [e["code"] for e in adapter.metadata().not_shown] == ["BB"]
    assert set(adapter.boundaries()["nuts3"]["code"]) == {"AA11", "AA12"}


def test_a_gap_leaves_the_parents_without_a_figure(interim):
    table = harmonise_adapter(EuropeAdapter(interim))
    by_level = table.groupby("level")["year"].apply(sorted).to_dict()
    assert by_level["nuts3"] == [2014, 2014, 2015]
    assert by_level["nuts2"] == by_level["country"] == by_level["europe"] == [2014]
    flags = table.set_index(["code", "year"])["flags"]
    assert flags[("AA12", 2014)] == "break"
    assert flags[("AA1", 2014)] == "break"  # a sum that includes a break is flagged too
    assert flags[("AA11", 2015)] == "estimate"


def test_validation_compares_sums_with_eurostat(interim):
    adapter = EuropeAdapter(interim)
    harmonise(adapter, interim)
    report = validate_europe(interim)
    assert report["passed"]
    assert report["eurostat_updated"] == "2026-11-19"

    population = pd.read_parquet(interim / fetch.POPULATION_TABLE)
    population.loc[population["geo"] == "AA1", "population"] += 10
    population.to_parquet(interim / fetch.POPULATION_TABLE)
    with pytest.raises(ValidationError, match="eurostat_nuts2"):
        validate_europe(interim)


def test_gisco_finds_the_newest_release_and_its_geopackage():
    datasets = json.dumps(
        {
            "nuts-2021": {"files": "nuts-2021-files.json"},
            "nuts-2024": {"files": "nuts-2024-files.json"},
        }
    )
    release = gisco.newest_release(datasets)
    assert release.version == "2024"
    assert release.files_url.endswith("/nuts/nuts-2024-files.json")
    files = json.dumps({"gpkg": {"NUTS_RG_20M_2024_3035.gpkg": "gpkg/NUTS_RG_20M_2024_3035.gpkg"}})
    assert gisco.shapes_url(files, "2024").endswith("/nuts/gpkg/NUTS_RG_20M_2024_3035.gpkg")
    with pytest.raises(gisco.GiscoFormatError):
        gisco.shapes_url(files, "2027")
