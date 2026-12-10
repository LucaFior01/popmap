"""World scope, step 1: download and read the UN's population and Natural Earth's shapes.

Four requests: WPP's file list, its indicators file (17 MB), its interim
update if there is one, and Natural Earth's countries (1 MB). Every file
goes into the raw cache under its checksum, like ISTAT's (`raw_cache.py`).
Everything is read and checked before anything is written to the scope's
interim folder, so a failed run leaves the last good files in place:

- `wpp_countries.parquet`: `iso3`, `name`, `year`, `population`, `projection`
- `wpp_world.parquet`: WPP's own World total, corrected for the update, for validation
- `natural_earth.parquet`: the country shapes (GeoParquet, longitude and latitude)
- `world_sources.json`: the WPP edition and the downloads, for the manifest
"""

import json
from dataclasses import asdict
from pathlib import Path

from popmap.http import ThrottledClient
from popmap.raw_cache import CachedFile, store, utc_now_iso
from popmap.world import natural_earth, wpp

COUNTRIES_TABLE = "wpp_countries.parquet"
WORLD_TABLE = "wpp_world.parquet"
SHAPES_TABLE = "natural_earth.parquet"
SOURCES_FILE = "world_sources.json"


def download(client: ThrottledClient, url: str, raw_dir: Path) -> CachedFile:
    """GET `url` and keep it in the raw cache."""
    return store(client.get(url).content, url, raw_dir, utc_now_iso())


def fetch_world(
    client: ThrottledClient, raw_dir: Path, interim_dir: Path, last_year: int
) -> dict[str, object]:
    """Download, read and check the world sources; write the interim files; return the sources."""
    listing = download(client, wpp.DOWNLOADS_LIST_URL, raw_dir)
    files = wpp.file_urls(listing.path.read_text(encoding="utf-8"))
    indicators = download(client, files.indicators_url, raw_dir)
    main = wpp.read_indicators(indicators.path)
    updated = main.iloc[0:0]
    downloads = [listing, indicators]
    if files.update_url is not None:
        update = download(client, files.update_url, raw_dir)
        updated = wpp.read_update(update.path)
        downloads.append(update)
    countries = wpp.countries(wpp.apply_update(main, updated), files.edition, last_year)
    world = wpp.world_total(main, updated, last_year)

    shapes_file = download(client, natural_earth.URL, raw_dir)
    shapes = natural_earth.read_countries(shapes_file.path)
    natural_earth.read_rules()  # fail now, not at harmonisation, if the table is wrong
    downloads.append(shapes_file)

    interim_dir.mkdir(parents=True, exist_ok=True)
    countries.to_parquet(interim_dir / COUNTRIES_TABLE, index=False)
    world.to_parquet(interim_dir / WORLD_TABLE, index=False)
    shapes.to_parquet(interim_dir / SHAPES_TABLE, index=False)
    sources: dict[str, object] = {
        "wpp_edition": files.edition,
        "interim_update": files.update_url is not None,
        "downloads": [asdict(d.record) for d in downloads],
    }
    (interim_dir / SOURCES_FILE).write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
    return sources
