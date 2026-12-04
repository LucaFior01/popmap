"""Pipeline step 2: download ISTAT's newest boundary file and read it.

What it does, in order (SPEC section 7, ADR 0004):

1. Read ISTAT's boundaries page and pick the newest generalised 1 January
   file, `Limiti0101<YYYY>_g.zip`. Its date is the reference geography
   (ADR 0001): every later step maps the data onto these units.
2. Store the zip in the raw cache under its checksum.
3. Read the region, UTS and municipality layers, which also checks them
   (projection, codes, areas; see `istat/boundaries.py`).
4. Write the three layers as GeoParquet to `data/interim/`, plus a small
   JSON file giving the reference date and the list of downloads for the
   manifest.

As in step 1, nothing is written until the file has been read and checked,
so a failed run leaves the previous outputs in place.

Two requests (the page and a zip of about 10 MB), so about 15 seconds of
throttle plus the download.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from popmap.http import ThrottledClient
from popmap.istat.boundaries import (
    BOUNDARIES_PAGE_URL,
    Boundaries,
    newest_generalised_url,
    read_boundaries,
)
from popmap.manifest import downloads_to_json
from popmap.raw_cache import CachedFile, store, utc_now_iso

LAYER_FILES = {
    "regions": "boundaries_regions.parquet",
    "provinces": "boundaries_provinces.parquet",
    "municipalities": "boundaries_municipalities.parquet",
}
REFERENCE = "boundaries_reference.json"
DOWNLOADS_LIST = "boundaries_downloads.json"


@dataclass(frozen=True)
class BoundariesResult:
    """What one run of the step downloaded and read."""

    download: CachedFile
    boundaries: Boundaries


def write_outputs(boundaries: Boundaries, download: CachedFile, interim_dir: Path) -> None:
    """Write the three layers, the reference date and the download record to `interim_dir`."""
    interim_dir.mkdir(parents=True, exist_ok=True)
    for layer, file_name in LAYER_FILES.items():
        getattr(boundaries, layer).to_parquet(interim_dir / file_name, index=False)
    reference = {
        "year": boundaries.year,
        "reference_date": boundaries.reference_date,
        "units": {layer: len(getattr(boundaries, layer)) for layer in LAYER_FILES},
    }
    (interim_dir / REFERENCE).write_text(json.dumps(reference, indent=2) + "\n", encoding="utf-8")
    (interim_dir / DOWNLOADS_LIST).write_text(
        json.dumps(downloads_to_json([download.record]), indent=2) + "\n", encoding="utf-8"
    )


def fetch_boundaries(
    client: ThrottledClient,
    cache_dir: Path,
    interim_dir: Path,
    now: Callable[[], str] = utc_now_iso,
) -> BoundariesResult:
    """Run the whole step: find, download, read and check, then write the outputs."""
    year, url = newest_generalised_url(client.get(BOUNDARIES_PAGE_URL).text)
    download = store(client.get(url).content, url, cache_dir, now())
    boundaries = read_boundaries(download.path, year)
    write_outputs(boundaries, download, interim_dir)
    return BoundariesResult(download=download, boundaries=boundaries)
