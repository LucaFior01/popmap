"""Europe scope, step 1: download and read Eurostat's population and GISCO's NUTS shapes.

Four requests: Eurostat's population table for every NUTS level (1 MB of
JSON-stat), GISCO's list of NUTS versions, the newest version's file list,
and its GeoPackage (1.5 MB). As for the other scopes, every file goes into
the raw cache, and nothing is written until everything has been read:

- `eurostat_population.parquet`: `geo`, `year`, `population`, `status`
- `nuts_shapes.parquet`: every NUTS region at every level (GeoParquet, EPSG:3035)
- `europe_sources.json`: NUTS version, Eurostat's update time, downloads
"""

import json
from dataclasses import asdict
from pathlib import Path

from popmap import eurostat
from popmap.europe import gisco
from popmap.http import ThrottledClient
from popmap.raw_cache import CachedFile, store, utc_now_iso

# Population on 1 January, both sexes, all ages, every NUTS level (ADR 0022).
POPULATION_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_r_pjanaggr3"
    "?format=JSON&lang=EN&sex=T&age=TOTAL&unit=NR"
)
POPULATION_TABLE = "eurostat_population.parquet"
SHAPES_TABLE = "nuts_shapes.parquet"
SOURCES_FILE = "europe_sources.json"


def download(client: ThrottledClient, url: str, raw_dir: Path) -> CachedFile:
    """GET `url` and keep it in the raw cache."""
    return store(client.get(url).content, url, raw_dir, utc_now_iso())


def fetch_europe(client: ThrottledClient, raw_dir: Path, interim_dir: Path) -> dict[str, object]:
    """Download, read and check the Europe sources; write the interim files; return the sources."""
    population_file = download(client, POPULATION_URL, raw_dir)
    updated, population = eurostat.parse_jsonstat(population_file.path.read_text(encoding="utf-8"))

    datasets = download(client, gisco.DATASETS_URL, raw_dir)
    release = gisco.newest_release(datasets.path.read_text(encoding="utf-8"))
    files = download(client, release.files_url, raw_dir)
    url = gisco.shapes_url(files.path.read_text(encoding="utf-8"), release.version)
    shapes_file = download(client, url, raw_dir)
    shapes = gisco.read_shapes(shapes_file.path)

    interim_dir.mkdir(parents=True, exist_ok=True)
    population.to_parquet(interim_dir / POPULATION_TABLE, index=False)
    shapes.to_parquet(interim_dir / SHAPES_TABLE, index=False)
    sources: dict[str, object] = {
        "nuts_version": release.version,
        "eurostat_updated": updated,
        "downloads": [asdict(d.record) for d in (population_file, datasets, files, shapes_file)],
    }
    (interim_dir / SOURCES_FILE).write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
    return sources
