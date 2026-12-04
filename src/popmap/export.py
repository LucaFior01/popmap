"""Pipeline step 6: write the files the website reads (SPEC section 7, ADR 0011).

Writes to `site/data/`:

- `population.json`: one tidy row per unit and year, at the levels shown on
  the map plus Italy (for the "relative to Italy" toggle), with the list of
  known series breaks.
- `region.topo.json`, `province.topo.json`: the shapes, simplified with
  mapshaper so neighbours keep sharing borders. Each shape carries its
  `unit_id`, `code`, `name` and its area centroid, computed in UTM 32N on
  ISTAT's unsimplified shape and then converted to longitude and latitude.
- `manifest.json`: sources, licences, every downloaded file, versions,
  the reference geography and a checksum of each exported file.

It refuses to run unless the validation report says every check passed, so
a site is never built from data that failed validation. It also checks that
each TopoJSON file holds exactly the units of its level in the population
table (SPEC section 9).
"""

import hashlib
import json
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from popmap import validate as step5
from popmap.adapter import GeographyAdapter
from popmap.harmonise import HARMONISED_TABLE
from popmap.manifest import downloads_to_json
from popmap.raw_cache import DownloadRecord, utc_now_iso

MAP_LEVELS = ["region", "province"]  # levels drawn on the map
EXPORT_LEVELS = ["country", *MAP_LEVELS]
WGS84 = "EPSG:4326"
SIMPLIFY = "15%"  # share of vertices kept by mapshaper (ADR 0011)
QUANTIZATION = "1e5"  # TopoJSON grid: about 10 m across Italy (ADR 0011)
MAX_TOPOJSON_BYTES = 500_000  # SPEC section 5.3
LAYER = "units"  # object name inside each TopoJSON file
MAPSHAPER_IN_SITE = Path("site/node_modules/.bin/mapshaper")

# The method change between the reconstruction (to 2018) and POSAS (from 2019),
# SPEC section 5.1. `before` and `after` are the two years either side.
SERIES_BREAKS = [
    {
        "before": 2018,
        "after": 2019,
        "en": "From 2019 figures come from the permanent census; up to 2018 from ISTAT's "
        "intercensal reconstruction.",
        "it": "Dal 2019 i dati provengono dal censimento permanente; fino al 2018 dalla "
        "ricostruzione intercensuaria dell'ISTAT.",
    }
]

EUROSTAT_SOURCE = {
    "name": "Eurostat demo_r_pjanaggr3 (validation only)",
    "url": "https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table",
    "licence": "Reuse authorised with acknowledgement of the source, Commission Decision "
    "2011/833/EU (https://ec.europa.eu/eurostat/web/main/help/copyright-notice)",
}


class ExportError(RuntimeError):
    """The data cannot be exported: validation failed, a tool is missing, or a check broke."""


def population_rows(table: pd.DataFrame) -> list[dict[str, Any]]:
    """The tidy rows of `population.json`: unit_id, level, year, population, flags."""
    rows = table[table["level"].isin(EXPORT_LEVELS)].sort_values(["level", "code", "year"])
    return [
        {
            "unit_id": str(unit_id),
            "level": str(level),
            "year": int(year),
            "population": int(population),
            "flags": ["estimate"] if is_estimate else [],
        }
        for unit_id, level, year, population, is_estimate in zip(
            rows["unit_id"],
            rows["level"],
            rows["year"].astype("int64"),
            rows["population"].astype("int64"),
            rows["is_estimate"].astype(bool),
            strict=True,
        )
    ]


def unit_features(
    shapes: gpd.GeoDataFrame, units: pd.DataFrame, level: str, scheme: str, version: str
) -> gpd.GeoDataFrame:
    """One level's shapes in WGS84, with id, name, parent and UTM area centroid as properties."""
    if shapes.crs is None or not shapes.crs.is_projected:
        raise ExportError(f"{level} shapes must be in a projected CRS to compute centroids")
    names = units[units["level"] == level].set_index("code")[["name", "parent_code"]]
    centroids = gpd.GeoSeries(shapes.geometry.centroid, crs=shapes.crs).to_crs(WGS84)
    features = gpd.GeoDataFrame(
        {
            "unit_id": f"{scheme}:{version}:{level}:" + shapes["code"],
            "code": shapes["code"].to_numpy(),
            "name": shapes["code"].map(names["name"]).to_numpy(),
            "parent": shapes["code"].map(names["parent_code"]).to_numpy(),
            "cx": centroids.x.round(5).to_numpy(),
            "cy": centroids.y.round(5).to_numpy(),
        },
        geometry=shapes.geometry.to_crs(WGS84).to_numpy(),
        crs=WGS84,
    )
    if features["name"].isna().any():
        raise ExportError(
            f"{level} shapes with no unit: {list(features.loc[features['name'].isna(), 'code'])}"
        )
    return features


def find_mapshaper() -> str:
    """The mapshaper command: the one installed in `site/` by `npm ci`, else one on PATH."""
    if MAPSHAPER_IN_SITE.exists():
        return str(MAPSHAPER_IN_SITE)
    found = shutil.which("mapshaper")
    if found is None:
        raise ExportError("mapshaper not found: run `npm ci` in site/ (needs Node.js on PATH)")
    return found


def run_mapshaper(features: gpd.GeoDataFrame, output: Path, mapshaper: str) -> None:
    """Simplify `features` and write them as TopoJSON, keeping shared borders shared."""
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "units.geojson"
        features.to_file(source, driver="GeoJSON")
        command = [
            mapshaper,
            "-i", str(source),
            "-simplify", SIMPLIFY, "weighted", "keep-shapes",
            "-rename-layers", LAYER,
            "-o", str(output), "format=topojson", f"quantization={QUANTIZATION}",
        ]  # fmt: skip
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise ExportError(f"mapshaper failed:\n{result.stderr.strip()}")


def topojson_unit_ids(path: Path) -> set[str]:
    """The `unit_id` of every shape in a TopoJSON file written by `run_mapshaper`."""
    topology = json.loads(path.read_text(encoding="utf-8"))
    return {g["properties"]["unit_id"] for g in topology["objects"][LAYER]["geometries"]}


def check_topojson(path: Path, rows: list[dict[str, Any]], level: str) -> None:
    """The file holds exactly the level's units in the population table, and is small enough."""
    in_table = {row["unit_id"] for row in rows if row["level"] == level}
    in_file = topojson_unit_ids(path)
    if in_table != in_file:
        raise ExportError(
            f"{path.name} and population.json disagree: only in the map "
            f"{sorted(in_file - in_table)[:5]}, only in the table {sorted(in_table - in_file)[:5]}"
        )
    size = path.stat().st_size
    if size > MAX_TOPOJSON_BYTES:
        raise ExportError(f"{path.name} is {size:,} bytes, over {MAX_TOPOJSON_BYTES:,} (ADR 0011)")


def file_record(path: Path) -> dict[str, Any]:
    """Size and SHA-256 checksum of an exported file, for the manifest."""
    content = path.read_bytes()
    return {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def read_validation(interim_dir: Path) -> dict[str, Any]:
    """The validation report, if it says every check passed; otherwise `ExportError`."""
    path = interim_dir / step5.REPORT
    if not path.exists():
        raise ExportError(f"{path} is missing: run `popmap validate` first")
    report: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if not report.get("passed"):
        raise ExportError(f"The last validation failed (see {path}); nothing is exported")
    return report


def export(
    adapter: GeographyAdapter,
    interim_dir: Path,
    site_data_dir: Path,
    mapshaper: Callable[[], str] = find_mapshaper,
    now: Callable[[], str] = utc_now_iso,
) -> dict[str, Any]:
    """Write every site data file and return the manifest."""
    validation = read_validation(interim_dir)
    table = pd.read_parquet(interim_dir / HARMONISED_TABLE)
    units = adapter.units()
    scheme, version = adapter.scheme, adapter.reference_version()
    rows = population_rows(table)
    years = sorted({row["year"] for row in rows})
    estimates = sorted({row["year"] for row in rows if "estimate" in row["flags"]})

    command = mapshaper()
    site_data_dir.mkdir(parents=True, exist_ok=True)
    population_path = site_data_dir / "population.json"
    population = {
        "reference_version": version,
        "years": years,
        "estimate_years": estimates,
        "breaks": SERIES_BREAKS,
        "rows": rows,
    }
    population_path.write_text(
        json.dumps(population, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    shapes = adapter.boundaries()
    artefacts = {"population.json": file_record(population_path)}
    for level in MAP_LEVELS:
        path = site_data_dir / f"{level}.topo.json"
        run_mapshaper(unit_features(shapes[level], units, level, scheme, version), path, command)
        check_topojson(path, rows, level)
        artefacts[path.name] = file_record(path)

    metadata = adapter.metadata()
    validation_downloads = json.loads(
        (interim_dir / step5.DOWNLOADS_LIST).read_text(encoding="utf-8")
    )
    downloads = [*metadata.downloads, *(DownloadRecord(**e) for e in validation_downloads)]
    manifest = {
        "generated": now(),
        "reference_geography": {
            "scheme": scheme,
            "version": version,
            "levels": MAP_LEVELS,
            "nuts_version": metadata.nuts_version,
        },
        "population_concept": metadata.population_concept,
        "date_convention": metadata.date_convention,
        "years": {"first": years[0], "last": years[-1], "estimates": estimates},
        "breaks": SERIES_BREAKS,
        "sources": [*metadata.sources, EUROSTAT_SOURCE],
        "validation": {
            "passed": True,
            "eurostat_updated": validation["eurostat_updated"],
            "eurostat_years": validation["eurostat_years"],
        },
        "artefacts": artefacts,
        "downloads": downloads_to_json(downloads),
    }
    (site_data_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest
