"""Pipeline step 1: download ISTAT's municipal population files and read them.

What it does, in order (SPEC section 7, ADR 0002):

1. Read the POS page on demo.istat.it to learn which years are on offer,
   open each year's page and download that year's municipal POSAS file.
2. Read the RIC page and download the 2002-2019 reconstruction (ADR 0007).
3. Store every file in the raw cache under its checksum.
4. Read every file, which also checks it (see `istat/posas.py` and
   `istat/reconstruction.py`).
5. Write two tidy tables to `data/interim/` for the next steps, plus the
   list of downloads for the manifest.

Nothing is written until every download and every check has succeeded, so
a failed run leaves the previous run's outputs in place ("keep the last
good data", SPEC section 7).

With 8 POSAS years this is 19 requests, so about 5 minutes at one request
every 15 seconds. That is deliberate.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from popmap.http import ThrottledClient
from popmap.istat import demo_site
from popmap.istat.posas import read_posas_zip
from popmap.istat.reconstruction import read_reconstruction_zip
from popmap.manifest import downloads_to_json
from popmap.raw_cache import CachedFile, DownloadRecord, store, utc_now_iso

POSAS_TABLE = "population_posas.parquet"
RECONSTRUCTION_TABLE = "population_reconstruction.parquet"
DOWNLOADS_LIST = "population_downloads.json"


@dataclass(frozen=True)
class PopulationDownloads:
    """The files downloaded by this step, and where they are in the raw cache."""

    posas: dict[int, CachedFile]  # by year
    reconstruction: CachedFile

    def records(self) -> list[DownloadRecord]:
        """The manifest records of every file, POSAS years first."""
        return [cached.record for _, cached in sorted(self.posas.items())] + [
            self.reconstruction.record
        ]


def download_population_files(
    client: ThrottledClient, cache_dir: Path, now: Callable[[], str] = utc_now_iso
) -> PopulationDownloads:
    """Find every municipal population file on demo.istat.it and download it into the cache."""
    pos_html = client.get(demo_site.POS_PAGE_URL).text
    posas: dict[int, CachedFile] = {}
    for year in demo_site.offered_years(pos_html):
        page_url = demo_site.year_page_url(pos_html, year)
        file_url = demo_site.posas_municipal_url(client.get(page_url).text, page_url, year)
        posas[year] = store(client.get(file_url).content, file_url, cache_dir, now())

    ric_html = client.get(demo_site.RIC_PAGE_URL).text
    file_url = demo_site.reconstruction_municipal_url(ric_html)
    reconstruction = store(client.get(file_url).content, file_url, cache_dir, now())
    return PopulationDownloads(posas=posas, reconstruction=reconstruction)


def read_posas_files(posas: dict[int, CachedFile]) -> pd.DataFrame:
    """Read every downloaded POSAS year into one table.

    Columns: `municipality_code` (str), `municipality_name` (str),
    `year` (int64), `population` (int64), `is_estimate` (bool).
    Each year keeps its own municipality list; the crosswalk deals with that.
    """
    frames = []
    for year, cached in sorted(posas.items()):
        parsed = read_posas_zip(cached.path.read_bytes(), year)
        frame = parsed.table.assign(year=year, is_estimate=parsed.is_estimate)
        frames.append(frame)
    table = pd.concat(frames, ignore_index=True)
    table["year"] = table["year"].astype("int64")
    columns = ["municipality_code", "municipality_name", "year", "population", "is_estimate"]
    return table[columns]


def write_outputs(
    posas: pd.DataFrame,
    reconstruction: pd.DataFrame,
    records: list[DownloadRecord],
    interim_dir: Path,
) -> None:
    """Write the step's outputs to `interim_dir` (normally `data/interim/`)."""
    interim_dir.mkdir(parents=True, exist_ok=True)
    posas.to_parquet(interim_dir / POSAS_TABLE, index=False)
    reconstruction.to_parquet(interim_dir / RECONSTRUCTION_TABLE, index=False)
    (interim_dir / DOWNLOADS_LIST).write_text(
        json.dumps(downloads_to_json(records), indent=2) + "\n", encoding="utf-8"
    )


def fetch_population(
    client: ThrottledClient, cache_dir: Path, interim_dir: Path
) -> PopulationDownloads:
    """Run the whole step: download, read and check, then write the outputs."""
    downloads = download_population_files(client, cache_dir)
    posas = read_posas_files(downloads.posas)
    reconstruction = read_reconstruction_zip(downloads.reconstruction.path.read_bytes())
    write_outputs(posas, reconstruction, downloads.records(), interim_dir)
    return downloads
