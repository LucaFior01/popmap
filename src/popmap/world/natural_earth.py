"""Natural Earth's country shapes, and how they are matched to the UN's countries (ADR 0021).

Natural Earth's admin-0 countries at 1:50 million is a public-domain
shapefile of 242 countries and territories, detailed enough for a world map
and small enough to download in a second. Its stable address is part of
Natural Earth's own download instructions, so it is a constant here.

Each shape is matched to a WPP country by its ISO 3166 alpha-3 code
(`ISO_A3_EH`), except where `map_units.csv` says otherwise: shapes merged
into another country, shapes with no WPP population, WPP areas with no
shape, and WPP areas whose population is drawn inside another country's
shape. Every exception carries its reason in that file.
"""

import csv
import zipfile
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd

URL = "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip"
LICENCE = "Public domain (https://www.naturalearthdata.com/about/terms-of-use/)"
SHAPEFILE = "ne_50m_admin_0_countries.shp"
COLUMNS = ["ADM0_A3", "ISO_A3_EH", "NAME_EN", "NAME_IT", "geometry"]
MAP_UNITS_FILE = Path(__file__).with_name("map_units.csv")
KINDS = ("population_into", "population_not_shown", "shape_into", "shape_dropped")


class NaturalEarthFormatError(ValueError):
    """The shapefile or the matching table does not look as expected."""


@dataclass(frozen=True)
class MapUnitRule:
    """One row of `map_units.csv`."""

    kind: str  # one of KINDS
    code: str  # a WPP code (population_*) or a Natural Earth ADM0_A3 code (shape_*)
    unit: str  # the map unit it goes into; empty when it is not shown
    reason: str


def read_rules(path: Path = MAP_UNITS_FILE) -> list[MapUnitRule]:
    """The exceptions to matching by ISO code, from `map_units.csv`."""
    with path.open(encoding="utf-8", newline="") as file:
        rules = [MapUnitRule(**row) for row in csv.DictReader(file)]
    for rule in rules:
        if rule.kind not in KINDS:
            raise NaturalEarthFormatError(f"Unknown kind {rule.kind!r} in {path.name}")
        needs_unit = rule.kind in ("population_into", "shape_into")
        if bool(rule.unit) != needs_unit:
            raise NaturalEarthFormatError(f"{rule.code}: 'unit' must be set only for *_into rows")
    return rules


def read_countries(zip_path: Path) -> gpd.GeoDataFrame:
    """The shapes, in longitude and latitude, with the columns this module needs."""
    with zipfile.ZipFile(zip_path) as archive:
        if SHAPEFILE not in archive.namelist():
            raise NaturalEarthFormatError(f"{SHAPEFILE} not in {zip_path.name}")
    shapes = gpd.read_file(f"zip://{zip_path}!{SHAPEFILE}")
    missing = set(COLUMNS) - set(shapes.columns)
    if missing:
        raise NaturalEarthFormatError(f"Columns missing from {SHAPEFILE}: {sorted(missing)}")
    if shapes.crs is None or shapes.crs.to_epsg() != 4326:
        raise NaturalEarthFormatError(f"Expected longitude and latitude, got {shapes.crs}")
    return shapes[COLUMNS]


def assign_units(shapes: gpd.GeoDataFrame, rules: list[MapUnitRule]) -> gpd.GeoDataFrame:
    """Each shape with the map unit it belongs to (`unit`), dropped shapes removed.

    A shape follows its `shape_into` rule if it has one, otherwise its ISO code.
    """
    into = {r.code: r.unit for r in rules if r.kind == "shape_into"}
    dropped = {r.code for r in rules if r.kind == "shape_dropped"}
    unknown = (set(into) | dropped) - set(shapes["ADM0_A3"])
    if unknown:
        raise NaturalEarthFormatError(f"map_units.csv names shapes not in the file: {unknown}")
    kept = shapes[~shapes["ADM0_A3"].isin(dropped)].copy()
    kept["unit"] = kept["ADM0_A3"].map(into).fillna(kept["ISO_A3_EH"])
    no_code = kept.loc[kept["unit"] == "-99", "ADM0_A3"]
    if len(no_code):
        raise NaturalEarthFormatError(
            f"Shapes with no ISO code and no rule in map_units.csv: {sorted(no_code)}"
        )
    return kept
