"""Tests for the export step, on the miniature interim folder used by the adapter tests.

The end-to-end test runs the real mapshaper, which `npm ci` installs in
`site/`; it is skipped where mapshaper or Node.js is missing.
"""

import json
import shutil

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from popmap.export import (
    ExportError,
    add_corrections,
    check_topojson,
    export,
    find_mapshaper,
    population_file,
    unit_features,
)
from popmap.harmonise import harmonise
from popmap.validate import REPORT, validate
from tests.istat.test_adapter import interim, make_adapter  # noqa: F401  (interim is a fixture)
from tests.test_validate import eurostat_client


def mapshaper_available() -> bool:
    try:
        find_mapshaper()
    except ExportError:
        return False
    return shutil.which("node") is not None


def harmonised(rows):
    """A harmonised table from (unit_id, level, year, population, flags) tuples."""
    table = pd.DataFrame(rows, columns=["unit_id", "level", "year", "population", "flags"])
    table["code"] = table["unit_id"].str.rsplit(":", n=1).str[-1]
    table["ref_date"] = table["year"].astype(str) + "-01-01"
    return table.assign(concept="resident", series="test")


def test_population_file_has_one_array_per_unit_aligned_with_observations():
    table = harmonised(
        [
            ("istat:v:province:201", "province", 2025, 10, ""),
            ("istat:v:province:201", "province", 2026, 11, "estimate"),
            ("istat:v:region:01", "region", 2025, 10, ""),
            ("istat:v:region:01", "region", 2026, 11, "estimate"),
            ("istat:v:municipality:001001", "municipality", 2026, 11, "estimate"),
        ]
    )
    content = population_file(table, ["region", "province"], {"scope": "italy"})
    assert content["format"] == 2
    assert content["scope"] == "italy"
    assert content["levels"] == ["region", "province"]
    assert content["observations"] == [
        {"year": 2025, "ref_date": "2025-01-01", "concept": "resident", "series": "test",
         "flags": []},
        {"year": 2026, "ref_date": "2026-01-01", "concept": "resident", "series": "test",
         "flags": ["estimate"]},
    ]  # fmt: skip
    # Regions first (coarsest), municipalities left out; the shared flag is not repeated.
    assert content["units"] == [
        {"id": "istat:v:region:01", "level": "region", "values": [10, 11]},
        {"id": "istat:v:province:201", "level": "province", "values": [10, 11]},
    ]


def test_population_file_writes_gaps_as_null_and_unit_flags_by_position():
    table = harmonised(
        [
            ("nuts:2024:nuts3:A", "nuts3", 2024, 5, "break"),
            ("nuts:2024:nuts3:A", "nuts3", 2025, 6, ""),
            ("nuts:2024:nuts3:B", "nuts3", 2025, 7, "estimate"),
        ]
    )
    content = population_file(table, ["nuts3"], {})
    assert [o["flags"] for o in content["observations"]] == [[], []]
    assert content["units"] == [
        {"id": "nuts:2024:nuts3:A", "level": "nuts3", "values": [5, 6], "flags": {"0": ["break"]}},
        {"id": "nuts:2024:nuts3:B", "level": "nuts3", "values": [None, 7],
         "flags": {"1": ["estimate"]}},
    ]  # fmt: skip


def test_corrections_are_written_cumulated_at_each_observation():
    table = harmonised(
        [("istat:v:province:201", "province", year, 100, "") for year in (2019, 2020, 2021, 2022)]
        + [("istat:v:province:202", "province", year, 50, "") for year in (2019, 2020, 2021, 2022)]
    )
    content = population_file(table, ["province"], {})
    corrections = harmonised(
        [
            ("istat:v:province:201", "province", 2020, -3, ""),
            ("istat:v:province:201", "province", 2022, 2, ""),
            ("istat:v:province:202", "province", 2020, 0, ""),
        ]
    )
    add_corrections(content, corrections)
    by_id = {unit["id"]: unit for unit in content["units"]}
    assert by_id["istat:v:province:201"]["corrections"] == [0, -3, -3, -1]
    assert "corrections" not in by_id["istat:v:province:202"]  # all zero: left out


def test_centroid_is_computed_in_utm_and_exported_in_degrees():
    # A 10 km square around (500,000 m, 5,000,000 m) in UTM 32N, the zone's central meridian.
    shapes = gpd.GeoDataFrame(
        {"code": ["201"]}, geometry=[box(495_000, 4_995_000, 505_000, 5_005_000)], crs=32632
    )
    units = pd.DataFrame(
        {"level": ["province"], "code": ["201"], "name": ["T"], "parent_code": ["01"]}
    )
    features = unit_features(shapes, units, "province", "istat", "2026-01-01")
    row = features.iloc[0]
    assert row["unit_id"] == "istat:2026-01-01:province:201"
    assert row["cx"] == pytest.approx(9.0, abs=1e-4)  # central meridian of zone 32
    assert row["cy"] == pytest.approx(45.15, abs=0.01)
    assert features.crs.to_epsg() == 4326


def test_shapes_must_be_projected():
    shapes = gpd.GeoDataFrame({"code": ["201"]}, geometry=[box(7, 45, 8, 46)], crs=4326)
    units = pd.DataFrame(
        {"level": ["province"], "code": ["201"], "name": ["T"], "parent_code": ["01"]}
    )
    with pytest.raises(ExportError, match="projected"):
        unit_features(shapes, units, "province", "istat", "v")


def test_topojson_must_hold_exactly_the_table_units(tmp_path):
    path = tmp_path / "province.topo.json"
    geometries = [{"type": "Polygon", "arcs": [], "properties": {"unit_id": "a"}}]
    path.write_text(json.dumps({"objects": {"units": {"geometries": geometries}}}))
    check_topojson(path, {"units": [{"id": "a", "level": "province"}]}, "province")
    with pytest.raises(ExportError, match="only in the table"):
        check_topojson(
            path,
            {"units": [{"id": "a", "level": "province"}, {"id": "b", "level": "province"}]},
            "province",
        )


def test_export_refuses_data_that_failed_validation(interim, tmp_path):  # noqa: F811
    (interim / REPORT).write_text(json.dumps({"passed": False}))
    with pytest.raises(ExportError, match="validation failed"):
        export(make_adapter(interim), interim, tmp_path / "site", mapshaper=lambda: "unused")


@pytest.mark.skipif(not mapshaper_available(), reason="needs `npm ci` in site/ and Node.js")
def test_export_end_to_end(interim, tmp_path):  # noqa: F811
    adapter = make_adapter(interim)
    harmonise(adapter, interim)
    validate(eurostat_client(3000), tmp_path / "raw", interim, adapter=adapter)
    out = tmp_path / "site"
    manifest = export(adapter, interim, out, now=lambda: "2026-12-04T00:00:00Z")

    population = json.loads((out / "population.json").read_text(encoding="utf-8"))
    assert population["levels"] == ["region", "province"]
    assert {unit["level"] for unit in population["units"]} == {"region", "province"}
    assert [b["before"] for b in population["breaks"]] == [1981, 1991, 2018]
    census_years = [1951, 1961, 1971, 1981]
    years = [o["year"] for o in population["observations"]]
    assert years == [*census_years, *range(1982, 2002), 2018, 2019, 2021]
    assert population["observations"][0]["ref_date"] == "1951-11-04"
    assert population["observations"][0]["series"] == "census"
    assert population["observations"][-1]["flags"] == ["estimate"]
    for level in ("region", "province"):
        topology = json.loads((out / f"{level}.topo.json").read_text(encoding="utf-8"))
        ids = {g["properties"]["unit_id"] for g in topology["objects"]["units"]["geometries"]}
        assert ids == {unit["id"] for unit in population["units"] if unit["level"] == level}
    assert manifest["scope"] == "italy"
    assert manifest["years"]["estimate"] == [2021]
    assert [c["name"] for c in manifest["validation"]["checks"]][0] == "hierarchy"
    assert set(manifest["artefacts"]) == {
        "population.json",
        "region.topo.json",
        "province.topo.json",
    }
    assert all(source["licence"] for source in manifest["sources"])
    assert any(d["url"].endswith("Limiti01012026_g.zip") for d in manifest["downloads"])
