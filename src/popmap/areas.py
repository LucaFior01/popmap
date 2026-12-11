"""Pipeline step `areas`: each map unit's area in km², for the density measure (ADR 0039).

The shapes the site draws are simplified (ADR 0011), and the Europe shapes
are GISCO's 1:20 million ones: measured on them, Paris comes out at 50 km²
instead of 105, and Monaco at 12 instead of 2. So areas come from finer
sources, one per scope, and are written to `site/data/<scope>/areas.json`:

- World: WPP's own land area, population divided by WPP's population
  density (both on 1 July), so it is the area behind WPP's own densities.
  It is the same every year; 2023 is used. Areas that WPP counts apart but
  the map draws inside a country (Réunion inside France) are added to it,
  as `map_units.csv` says.
- Europe: GISCO's 1:1 million NUTS 3 regions, in the equal-area EPSG:3035;
  NUTS 2 regions and countries are the sums of their NUTS 3 regions.
- Italy: ISTAT's boundary file of the reference date (the same file as the
  `fetch-boundaries` step), in UTM 32N, for regions and UTS.

Every unit on the site's map levels must get an area, and every area must be
positive, or the step fails and writes nothing.

Not part of `build`: areas change only when the geography does, and the
step reads the reference geography from the files `build` already wrote.
"""

import io
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from popmap.europe import gisco
from popmap.http import ThrottledClient
from popmap.istat import boundaries as istat_boundaries
from popmap.raw_cache import CachedFile, store, utc_now_iso
from popmap.world import natural_earth, wpp

AREAS_FILE = "areas.json"
FORMAT = 1
WPP_AREA_YEAR = 2023  # any year gives the same area; this one is an estimate, not a projection
WPP_COLUMNS = ["ISO3_code", "LocTypeName", "Time", "TPopulation1July", "PopDensity"]
NUTS3_01M = gisco.BASE + "geojson/NUTS_RG_01M_{version}_3035_LEVL_3.geojson"


class AreasError(ValueError):
    """A source's areas do not cover the map's units, or look wrong."""


def download(client: ThrottledClient, url: str, raw_dir: Path) -> CachedFile:
    """GET `url` and keep it in the raw cache."""
    return store(client.get(url).content, url, raw_dir, utc_now_iso())


def wpp_land_areas(
    indicators: pd.DataFrame, rules: Iterable[natural_earth.MapUnitRule]
) -> dict[str, float]:
    """Each world map unit's land area in km², from WPP's population and density.

    `indicators` needs `WPP_COLUMNS`. A WPP area drawn inside another
    country (`population_into`) is added to that country, as its population is.
    """
    rows = indicators[
        (indicators["LocTypeName"] == wpp.COUNTRY) & (indicators["Time"] == WPP_AREA_YEAR)
    ]
    area = (rows["TPopulation1July"] * 1000 / rows["PopDensity"]).to_numpy()
    by_code = pd.Series(area, index=rows["ISO3_code"].astype(str).to_numpy())
    into = {r.code: r.unit for r in rules if r.kind == "population_into"}
    units = by_code.groupby(by_code.index.map(lambda code: into.get(code, code))).sum()
    return {str(code): float(value) for code, value in units.items()}


def nuts_areas(nuts3: gpd.GeoDataFrame) -> dict[str, dict[str, float]]:
    """NUTS 3 areas in km² (equal-area CRS), with their sums by NUTS 2 and country."""
    if nuts3.crs is None or nuts3.crs.to_epsg() != gisco.LAEA:
        raise AreasError(f"NUTS 3 shapes must be in EPSG:{gisco.LAEA}, not {nuts3.crs}")
    km2 = pd.Series(nuts3.geometry.area.to_numpy() / 1e6, index=nuts3["NUTS_ID"].to_numpy())
    return {
        "nuts3": _as_floats(km2),
        "nuts2": _as_floats(km2.groupby(km2.index.str[:4]).sum()),
        "country": _as_floats(km2.groupby(km2.index.str[:2]).sum()),
    }


def _as_floats(series: pd.Series) -> dict[str, float]:
    """A Series as a plain {code: km²} dict."""
    return {str(code): float(value) for code, value in series.items()}


def italy_areas(layers: istat_boundaries.Boundaries) -> dict[str, dict[str, float]]:
    """Areas of Italy's regions and UTS in km², measured in UTM 32N."""

    def km2(frame: gpd.GeoDataFrame, code: str) -> dict[str, float]:
        return dict(zip(frame[code], frame.geometry.area / 1e6, strict=True))

    return {"region": km2(layers.regions, "COD_REG"), "province": km2(layers.provinces, "COD_UTS")}


def map_codes(site_dir: Path, level: str) -> set[str]:
    """The codes of one level's units on the site's map, from its TopoJSON file."""
    topology = json.loads((site_dir / f"{level}.topo.json").read_text(encoding="utf-8"))
    (layer,) = topology["objects"].values()
    return {geometry["properties"]["code"] for geometry in layer["geometries"]}


def areas_file(
    areas: dict[str, dict[str, float]], levels: dict[str, set[str]], source: dict[str, Any]
) -> dict[str, Any]:
    """The content of `areas.json`: km², rounded to 0.01, for exactly the map's units of each level.

    Raises `AreasError` if a unit has no area or a non-positive one.
    """
    out: dict[str, dict[str, float]] = {}
    for level, codes in levels.items():
        known = areas.get(level, {})
        missing = sorted(codes - set(known))
        if missing:
            raise AreasError(f"No area for {len(missing)} {level} units: {missing[:10]}")
        values = {code: round(known[code], 2) for code in sorted(codes)}
        bad = [code for code, value in values.items() if not value > 0]
        if bad:
            raise AreasError(f"Non-positive areas for {level}: {bad[:10]}")
        out[level] = values
    return {"format": FORMAT, "unit": "km2", "source": source, "levels": out}


def write_areas(site_root: Path, raw_dir: Path) -> dict[str, Path]:
    """Download area sources, check them against the site's units, write each scope's file."""
    client = ThrottledClient(1.0)
    written: dict[str, Path] = {}

    def reference(scope: str) -> str:
        population = json.loads((site_root / scope / "population.json").read_text(encoding="utf-8"))
        return str(population["reference_version"])

    def finish(scope: str, content: dict[str, Any]) -> None:
        path = site_root / scope / AREAS_FILE
        path.write_text(json.dumps(content, separators=(",", ":")) + "\n", encoding="utf-8")
        written[scope] = path

    # World
    listing = download(client, wpp.DOWNLOADS_LIST_URL, raw_dir)
    files = wpp.file_urls(listing.path.read_text(encoding="utf-8"))
    indicators_file = download(client, files.indicators_url, raw_dir)
    indicators = pd.read_csv(
        indicators_file.path,
        usecols=WPP_COLUMNS,
        compression="gzip",
        low_memory=False,
        dtype={"ISO3_code": "string", "LocTypeName": "string"},
    )
    world = {"country": wpp_land_areas(indicators, natural_earth.read_rules())}
    world_content = areas_file(
        world,
        {"country": map_codes(site_root / "world", "country")},
        {
            "name": f"UN WPP {files.edition}: land area, population over population density",
            "url": files.indicators_url,
        },
    )

    # Europe
    version = reference("europe")
    nuts_url = NUTS3_01M.format(version=version)
    nuts_file = download(client, nuts_url, raw_dir)
    nuts3 = gpd.read_file(io.BytesIO(nuts_file.path.read_bytes())).set_crs(
        gisco.LAEA, allow_override=True
    )
    europe_levels = ["nuts2", "nuts3"]
    europe_content = areas_file(
        nuts_areas(nuts3),
        {level: map_codes(site_root / "europe", level) for level in europe_levels},
        {"name": f"GISCO NUTS {version}, 1:1 million, EPSG:3035", "url": nuts_url},
    )

    # Italy
    year = int(reference("italy")[:4])
    page = ThrottledClient().get(istat_boundaries.BOUNDARIES_PAGE_URL).text
    newest, url = istat_boundaries.newest_generalised_url(page)
    if newest != year:
        raise AreasError(
            f"ISTAT's newest boundaries are for {newest}, the site's geography is {year}"
        )
    zip_file = download(ThrottledClient(), url, raw_dir)
    layers = istat_boundaries.read_boundaries(zip_file.path, year)
    italy_content = areas_file(
        italy_areas(layers),
        {level: map_codes(site_root / "italy", level) for level in ["region", "province"]},
        {"name": f"ISTAT boundaries, 1 January {year}, UTM 32N", "url": url},
    )

    # Written only once every scope has passed its checks.
    finish("world", world_content)
    finish("europe", europe_content)
    finish("italy", italy_content)
    return written
