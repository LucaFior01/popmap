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
    check_topojson,
    export,
    find_mapshaper,
    population_rows,
    unit_features,
)
from popmap.harmonise import harmonise
from popmap.istat.adapter import IstatAdapter
from popmap.validate import REPORT, validate
from tests.istat.test_adapter import interim  # noqa: F401  (a pytest fixture)
from tests.test_validate import eurostat_client


def mapshaper_available() -> bool:
    try:
        find_mapshaper()
    except ExportError:
        return False
    return shutil.which("node") is not None


def test_population_rows_are_tidy_and_flag_estimates():
    table = pd.DataFrame(
        {
            "unit_id": ["istat:v:province:201", "istat:v:municipality:001001"],
            "level": ["province", "municipality"],
            "code": ["201", "001001"],
            "year": [2026, 2026],
            "population": [10, 10],
            "is_estimate": [True, True],
        }
    )
    # Municipalities are not exported.
    assert population_rows(table) == [
        {
            "unit_id": "istat:v:province:201",
            "level": "province",
            "year": 2026,
            "population": 10,
            "flags": ["estimate"],
        }
    ]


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
    check_topojson(path, [{"unit_id": "a", "level": "province"}], "province")
    with pytest.raises(ExportError, match="only in the table"):
        check_topojson(
            path,
            [{"unit_id": "a", "level": "province"}, {"unit_id": "b", "level": "province"}],
            "province",
        )


def test_export_refuses_data_that_failed_validation(interim, tmp_path):  # noqa: F811
    (interim / REPORT).write_text(json.dumps({"passed": False}))
    with pytest.raises(ExportError, match="validation failed"):
        export(IstatAdapter(interim), interim, tmp_path / "site", mapshaper=lambda: "unused")


@pytest.mark.skipif(not mapshaper_available(), reason="needs `npm ci` in site/ and Node.js")
def test_export_end_to_end(interim, tmp_path):  # noqa: F811
    adapter = IstatAdapter(interim)
    harmonise(adapter, interim)
    validate(eurostat_client(3000), tmp_path / "raw", interim)
    out = tmp_path / "site"
    manifest = export(adapter, interim, out, now=lambda: "2026-12-04T00:00:00Z")

    population = json.loads((out / "population.json").read_text(encoding="utf-8"))
    levels = {row["level"] for row in population["rows"]}
    assert levels == {"country", "region", "province"}
    assert population["breaks"][0]["before"] == 2018
    for level in ("region", "province"):
        topology = json.loads((out / f"{level}.topo.json").read_text(encoding="utf-8"))
        ids = {g["properties"]["unit_id"] for g in topology["objects"]["units"]["geometries"]}
        assert ids == {row["unit_id"] for row in population["rows"] if row["level"] == level}
    assert set(manifest["artefacts"]) == {
        "population.json",
        "region.topo.json",
        "province.topo.json",
    }
    assert all(source["licence"] for source in manifest["sources"])
    assert any(d["url"].endswith("Limiti01012026_g.zip") for d in manifest["downloads"])
