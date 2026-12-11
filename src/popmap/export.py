"""Pipeline step 6: write the files the website reads (SPEC section 7, ADRs 0011, 0020, 0024).

Writes to the scope's folder, `site/data/<scope>/`:

- `population.json`, format 2 (ADR 0024): the list of observations (dates,
  concept, flags), and for every unit on the map one array of populations
  aligned with that list, `null` where there is no figure. Where the source
  reports census and registry corrections (ISTAT, ADR 0036), a unit also
  gets `corrections`: the corrections made since the first observation, at
  each observation, so those of any period are one subtraction.
- `<level>.topo.json` for each map level: the shapes, simplified with
  mapshaper so neighbours keep sharing borders. Each shape carries its
  `unit_id`, `code`, names and its area centroid, computed in the adapter's
  projected (equal-area or UTM) system on the unsimplified shape and then
  converted to longitude and latitude.
- `manifest.json`: sources, licences, every downloaded file, versions,
  the reference geography and a checksum of each exported file.

It refuses to run unless the scope's validation report says every check
passed, so a site is never built from data that failed validation. It also
checks that each TopoJSON file holds exactly the units of its level in the
population file (SPEC section 9).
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

from popmap.adapter import GeographyAdapter, split_flags
from popmap.corrections import CORRECTIONS_TABLE
from popmap.harmonise import HARMONISED_TABLE
from popmap.manifest import downloads_to_json
from popmap.raw_cache import DownloadRecord, utc_now_iso

FORMAT = 2  # of population.json (ADR 0024)
REPORT = "validation_report.json"  # written by each scope's validation step
VALIDATION_DOWNLOADS = "validation_downloads.json"
WGS84 = "EPSG:4326"
SIMPLIFY = "15%"  # share of vertices kept by mapshaper (ADR 0011)
QUANTIZATION = "1e5"  # TopoJSON grid: about 10 m across Italy (ADR 0011)
MAX_TOPOJSON_BYTES = 500_000  # SPEC section 5.3
LAYER = "units"  # object name inside each TopoJSON file
MAPSHAPER_IN_SITE = Path("site/node_modules/.bin/mapshaper")


class ExportError(RuntimeError):
    """The data cannot be exported: validation failed, a tool is missing, or a check broke."""


def population_file(
    table: pd.DataFrame, map_levels: list[str], header: dict[str, Any]
) -> dict[str, Any]:
    """The content of `population.json`, format 2 (ADR 0024), for the map levels of `table`.

    A flag shared by every unit of a date (ISTAT's estimate year, the UN's
    projections) is written once on the observation; any other flag is
    written on the unit, keyed by the observation's position.
    """
    rows = table[table["level"].isin(map_levels)]
    dates = (
        rows.groupby("ref_date")
        .agg(year=("year", "first"), concept=("concept", "first"), series=("series", "first"))
        .sort_index()
    )
    position = {str(date): i for i, date in enumerate(dates.index)}
    units_per_level = rows.groupby("level")["code"].nunique()

    observations = []
    shared: dict[str, set[str]] = {}
    for date, row in dates.iterrows():
        on_date = rows[rows["ref_date"] == date]
        flag_sets = [set(split_flags(f)) for f in on_date["flags"]]
        # A flag is shared when every map unit (not only those with a figure) carries it.
        complete = len(on_date) == int(units_per_level.sum())
        common = set.intersection(*flag_sets) if flag_sets and complete else set()
        shared[str(date)] = common
        observations.append(
            {
                "year": int(row["year"]),
                "ref_date": str(date),
                "concept": str(row["concept"]),
                "series": str(row["series"]),
                "flags": sorted(common),
            }
        )

    units = []
    for level in map_levels:
        units += [
            unit_entry(str(unit_id), level, group, position, shared)
            for unit_id, group in rows[rows["level"] == level].groupby("unit_id", sort=True)
        ]
    return {"format": FORMAT, **header, "levels": map_levels, "observations": observations} | {
        "units": units
    }


def unit_entry(
    unit_id: str,
    level: str,
    group: pd.DataFrame,
    position: dict[str, int],
    shared: dict[str, set[str]],
) -> dict[str, Any]:
    """One unit of `population.json`: its values aligned with the observations, and own flags."""
    values: list[int | None] = [None] * len(position)
    flags: dict[str, list[str]] = {}
    for date, population, unit_flags in zip(
        group["ref_date"], group["population"], group["flags"], strict=True
    ):
        i = position[str(date)]
        values[i] = int(population)
        own = sorted(set(split_flags(str(unit_flags))) - shared[str(date)])
        if own:
            flags[str(i)] = own
    unit: dict[str, Any] = {"id": unit_id, "level": level, "values": values}
    if flags:
        unit["flags"] = flags
    return unit


def add_corrections(population: dict[str, Any], corrections: pd.DataFrame) -> None:
    """Give each unit of `population` its cumulative corrections at every observation (ADR 0036).

    `corrections[i]` is the sum of the unit's corrections dated on or before
    observation i. Units whose corrections are all zero get no array.
    """
    dates = [o["ref_date"] for o in population["observations"]]
    by_unit = corrections.groupby("unit_id")
    for unit in population["units"]:
        if unit["id"] not in by_unit.groups:
            continue
        rows = by_unit.get_group(unit["id"])
        cumulative = [int(rows.loc[rows["ref_date"] <= date, "population"].sum()) for date in dates]
        if any(cumulative):
            unit["corrections"] = cumulative


def unit_features(
    shapes: gpd.GeoDataFrame, units: pd.DataFrame, level: str, scheme: str, version: str
) -> gpd.GeoDataFrame:
    """One level's shapes in WGS84, with id, names, parent and area centroid as properties.

    The centroid is computed in the shapes' own projected system (UTM 32N for
    Italy, an equal-area projection for the world and Europe, ADR 0023).
    `name_en` and `name_it` are written only for levels where some unit has them.
    """
    if shapes.crs is None or not shapes.crs.is_projected:
        raise ExportError(f"{level} shapes must be in a projected CRS to compute centroids")
    names = units[units["level"] == level].set_index("code")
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
    for column in ("name_en", "name_it"):
        if column in names and names[column].notna().any():
            features[column] = shapes["code"].map(names[column]).to_numpy()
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


def check_topojson(path: Path, population: dict[str, Any], level: str) -> None:
    """The file holds exactly the level's units in the population file, and is small enough."""
    in_table = {unit["id"] for unit in population["units"] if unit["level"] == level}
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
    """The scope's validation report, if it says every check passed; otherwise `ExportError`."""
    path = interim_dir / REPORT
    if not path.exists():
        raise ExportError(f"{path} is missing: run the validation step first")
    report: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if not report.get("passed"):
        raise ExportError(f"The last validation failed (see {path}); nothing is exported")
    return report


def validation_summary(report: dict[str, Any]) -> dict[str, Any]:
    """What the manifest says about the validation: one line per check, and its source dates."""
    summary = {
        "passed": True,
        "checks": [
            {"name": check["name"], "summary": check["summary"]} for check in report["checks"]
        ],
    }
    for key in ("eurostat_updated", "eurostat_years"):
        if key in report:
            summary[key] = report[key]
    return summary


def write_json(path: Path, content: object, compact: bool) -> None:
    """Write `content` as UTF-8 JSON: compact for the site's data, indented for people."""
    text = (
        json.dumps(content, ensure_ascii=False, separators=(",", ":"))
        if compact
        else json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    )
    path.write_text(text, encoding="utf-8")


def export(
    adapter: GeographyAdapter,
    interim_dir: Path,
    site_data_dir: Path,
    mapshaper: Callable[[], str] = find_mapshaper,
    now: Callable[[], str] = utc_now_iso,
) -> dict[str, Any]:
    """Write every data file of the adapter's scope to `site_data_dir` and return the manifest."""
    validation = read_validation(interim_dir)
    table = pd.read_parquet(interim_dir / HARMONISED_TABLE)
    units = adapter.units()
    metadata = adapter.metadata()
    scheme, version = adapter.scheme, adapter.reference_version()
    population = population_file(
        table,
        adapter.map_levels,
        {
            "scope": adapter.scope,
            "scheme": scheme,
            "reference_version": version,
            "breaks": metadata.breaks,
        },
    )
    if (interim_dir / CORRECTIONS_TABLE).exists():
        add_corrections(population, pd.read_parquet(interim_dir / CORRECTIONS_TABLE))
    observations = population["observations"]
    years = [o["year"] for o in observations]
    flagged = {
        flag: [o["year"] for o in observations if flag in o["flags"]]
        for flag in ("estimate", "projection")
    }

    command = mapshaper()
    site_data_dir.mkdir(parents=True, exist_ok=True)
    population_path = site_data_dir / "population.json"
    write_json(population_path, population, compact=True)

    shapes = adapter.boundaries()
    artefacts = {"population.json": file_record(population_path)}
    for level in adapter.map_levels:
        path = site_data_dir / f"{level}.topo.json"
        run_mapshaper(unit_features(shapes[level], units, level, scheme, version), path, command)
        check_topojson(path, population, level)
        artefacts[path.name] = file_record(path)

    validation_downloads = json.loads(
        (interim_dir / VALIDATION_DOWNLOADS).read_text(encoding="utf-8")
    )
    downloads = [*metadata.downloads, *(DownloadRecord(**e) for e in validation_downloads)]
    manifest = {
        "generated": now(),
        "scope": adapter.scope,
        "reference_geography": {
            "scheme": scheme,
            "version": version,
            "levels": adapter.map_levels,
            "nuts_version": metadata.nuts_version,
        },
        "population_concept": metadata.population_concept,
        "date_convention": metadata.date_convention,
        "years": {"first": years[0], "last": years[-1], **flagged},
        "breaks": metadata.breaks,
        "sources": [*metadata.sources, *validation.get("sources", [])],
        "not_shown": metadata.not_shown,
        "validation": validation_summary(validation),
        "artefacts": artefacts,
        "downloads": downloads_to_json(downloads),
    }
    write_json(site_data_dir / "manifest.json", manifest, compact=False)
    return manifest
