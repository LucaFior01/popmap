"""Tests for the World adapter and the Natural Earth matching, on a miniature interim folder.

Four shapes: France (which in Natural Earth includes Réunion), Italy,
Somalia and Somaliland (no ISO code, merged into Somalia), plus Antarctica
(dropped). WPP has France, Réunion, Italy, Somalia and Gibraltar (no shape).
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from popmap.harmonise import harmonise_adapter
from popmap.world import fetch, natural_earth
from popmap.world.adapter import WorldAdapter, WorldAdapterError
from popmap.world.natural_earth import MapUnitRule

RULES = [
    MapUnitRule("population_into", "REU", "FRA", "drawn inside France"),
    MapUnitRule("population_not_shown", "GIB", "", "no shape"),
    MapUnitRule("shape_into", "SOL", "SOM", "counted in Somalia"),
    MapUnitRule("shape_dropped", "ATA", "", "no population"),
]


def adapter(folder: Path) -> WorldAdapter:
    return WorldAdapter(folder, RULES)


def shapes() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "ADM0_A3": ["FRA", "ITA", "SOM", "SOL", "ATA"],
            "ISO_A3_EH": ["FRA", "ITA", "SOM", "-99", "ATA"],
            "NAME_EN": ["France", "Italy", "Somalia", "Somaliland", "Antarctica"],
            "NAME_IT": ["Francia", "Italia", "Somalia", "Somaliland", "Antartide"],
        },
        geometry=[box(0, 43, 7, 50), box(7, 37, 18, 47), box(41, -2, 51, 8),
                  box(43, 8, 49, 11), box(-180, -90, 180, -70)],
        crs=4326,
    )  # fmt: skip


@pytest.fixture
def interim(tmp_path: Path) -> Path:
    folder = tmp_path / "world"
    folder.mkdir()
    shapes().to_parquet(folder / fetch.SHAPES_TABLE)
    rows = [
        (iso, name, year, population, year >= 2024)
        for iso, name, base in [
            ("FRA", "France", 66_000_000),
            ("REU", "Réunion", 900_000),
            ("ITA", "Italy", 59_000_000),
            ("SOM", "Somalia", 18_000_000),
            ("GIB", "Gibraltar", 39_000),
        ]
        for year, population in [(2023, base), (2024, base + 1000)]
    ]
    pd.DataFrame(rows, columns=["iso3", "name", "year", "population", "projection"]).to_parquet(
        folder / fetch.COUNTRIES_TABLE
    )
    (folder / fetch.SOURCES_FILE).write_text(json.dumps({"wpp_edition": 2024, "downloads": []}))
    return folder


def test_units_are_the_countries_with_shapes_named_after_their_main_shape(interim):
    units = adapter(interim).units().set_index(["level", "code"])
    assert sorted(units.loc["country"].index) == ["FRA", "ITA", "SOM"]
    assert units.loc[("country", "SOM"), "name"] == "Somalia"  # not Somaliland, the smaller shape
    assert units.loc[("country", "ITA"), "name_it"] == "Italia"
    assert units.loc[("country", "ITA"), "parent_code"] == "WORLD"


def test_population_is_drawn_where_natural_earth_draws_it(interim):
    table = harmonise_adapter(adapter(interim))
    france = table[(table["code"] == "FRA")].set_index("year")["population"]
    assert france[2023] == 66_900_000  # France plus Réunion
    world = table[table["level"] == "world"].set_index("year")
    assert world.loc[2023, "population"] == 66_900_000 + 59_000_000 + 18_000_000  # no Gibraltar
    assert world.loc[2024, "flags"] == "projection"
    assert world.loc[2023, "flags"] == ""


def test_somaliland_is_merged_into_somalia_and_antarctica_dropped(interim):
    shapes = adapter(interim).boundaries()["country"]
    assert sorted(shapes["code"]) == ["FRA", "ITA", "SOM"]
    assert shapes.crs.to_epsg() == 8857
    somalia = shapes.set_index("code").loc["SOM", "geometry"]
    assert somalia.bounds[3] > 1_000_000  # reaches north of 8° N, so it includes Somaliland


def test_crosswalk_maps_reunion_into_france(interim):
    crosswalk = adapter(interim).crosswalk().set_index("source_code")
    assert crosswalk.loc["REU", "ref_code"] == "FRA"
    assert crosswalk.loc["REU", "method"] == "merge"
    assert "GIB" not in crosswalk.index


def test_gibraltar_is_listed_as_not_shown(interim):
    metadata = adapter(interim).metadata()
    assert [entry["code"] for entry in metadata.not_shown] == ["GIB"]
    assert metadata.not_shown[0]["name"] == "Gibraltar"


def test_a_country_with_neither_shape_nor_rule_is_refused(interim):
    countries = pd.read_parquet(interim / fetch.COUNTRIES_TABLE)
    extra = countries.iloc[[0]].assign(iso3="ZZZ", name="Nowhere")
    pd.concat([countries, extra]).to_parquet(interim / fetch.COUNTRIES_TABLE)
    with pytest.raises(WorldAdapterError, match="ZZZ"):
        adapter(interim).population()


def test_rules_need_a_unit_exactly_for_into_rows(tmp_path):
    path = tmp_path / "rules.csv"
    path.write_text("kind,code,unit,reason\nshape_dropped,ATA,FRA,wrong\n")
    with pytest.raises(natural_earth.NaturalEarthFormatError, match="unit"):
        natural_earth.read_rules(path)
    assert len(natural_earth.read_rules()) > 10  # the real table is valid


def test_shapes_without_iso_code_need_a_rule():
    unnamed = shapes()
    unnamed.loc[1, "ISO_A3_EH"] = "-99"
    with pytest.raises(natural_earth.NaturalEarthFormatError, match="no ISO code"):
        natural_earth.assign_units(unnamed, RULES)


def test_validation_compares_the_map_with_the_wpp_world_total(interim):
    from popmap.harmonise import harmonise
    from popmap.validate import ValidationError
    from popmap.world.validate import validate_world

    harmonise(adapter(interim), interim)
    countries = pd.read_parquet(interim / fetch.COUNTRIES_TABLE)
    total = countries.groupby("year", as_index=False)["population"].sum()  # Gibraltar included
    total.to_parquet(interim / fetch.WORLD_TABLE)
    report = validate_world(interim, RULES)
    assert [c["name"] for c in report["checks"]] == ["hierarchy", "complete", "wpp_world_total"]
    assert report["passed"]

    total.assign(population=total["population"] + 10_000).to_parquet(interim / fetch.WORLD_TABLE)
    with pytest.raises(ValidationError, match="wpp_world_total"):
        validate_world(interim, RULES)
