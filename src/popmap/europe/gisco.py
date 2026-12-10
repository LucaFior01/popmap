"""GISCO's NUTS boundaries: finding the newest NUTS version and reading its shapes (ADR 0022).

GISCO, Eurostat's geographic service, lists its NUTS releases in
`datasets.json` (one entry per version, such as `nuts-2024`) and, for each
release, every file in a second JSON file. The 1:20 million GeoPackage in
ETRS89-LAEA (EPSG:3035) has every level in one layer, `LEVL_CODE` 0 to 3,
which is all the Europe map needs.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd

BASE = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/"
DATASETS_URL = BASE + "datasets.json"
VERSION_KEY = re.compile(r"^nuts-(\d{4})$")
COLUMNS = ["NUTS_ID", "LEVL_CODE", "CNTR_CODE", "NAME_LATN", "NAME_ENGL", "geometry"]
LAEA = 3035
LICENCE = (
    "© EuroGeographics for the administrative boundaries; reuse with acknowledgement "
    "(https://ec.europa.eu/eurostat/web/gisco/geodata/administrative-units)"
)


class GiscoFormatError(ValueError):
    """GISCO's listings or files do not look as this module expects."""


@dataclass(frozen=True)
class NutsRelease:
    """The newest NUTS version and the URL of its file list."""

    version: str  # "2024"
    files_url: str


def newest_release(datasets_json: str) -> NutsRelease:
    """The newest `nuts-YYYY` entry of `datasets.json`."""
    try:
        datasets = json.loads(datasets_json)
    except ValueError as error:
        raise GiscoFormatError(f"{DATASETS_URL} is not JSON: {error}") from error
    versions = sorted(key for key in datasets if VERSION_KEY.match(key))
    if not versions:
        raise GiscoFormatError(f"No nuts-YYYY entry in {DATASETS_URL}")
    newest = versions[-1]
    return NutsRelease(version=newest[5:], files_url=BASE + str(datasets[newest]["files"]))


def shapes_url(files_json: str, version: str) -> str:
    """The URL of the 1:20 million GeoPackage, all levels, in EPSG:3035."""
    name = f"NUTS_RG_20M_{version}_{LAEA}.gpkg"
    try:
        path = json.loads(files_json)["gpkg"][name]
    except (ValueError, KeyError) as error:
        raise GiscoFormatError(f"{name} is not in GISCO's file list: {error}") from error
    return BASE + str(path)


def read_shapes(path: Path) -> gpd.GeoDataFrame:
    """Every NUTS region of the file, with the columns this module needs."""
    shapes = gpd.read_file(path)
    missing = set(COLUMNS) - set(shapes.columns)
    if missing:
        raise GiscoFormatError(f"Columns missing from {path.name}: {sorted(missing)}")
    if shapes.crs is None or shapes.crs.to_epsg() != LAEA:
        raise GiscoFormatError(f"Expected EPSG:{LAEA}, got {shapes.crs}")
    return shapes[COLUMNS]
