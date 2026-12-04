# Study guide

A suggested order for reading the code, from data in to pixels out. One paragraph per module. Read SPEC.md and the accepted ADRs in `docs/decisions/` first: they explain why the code is shaped the way it is.

This guide grows with the code. Modules not yet written are not listed.

## 1. Getting files from the internet

**`http.py`.** Every request to ISTAT goes through `ThrottledClient.get`. It waits so that requests are at least 15 seconds apart, retries a server error up to four times with pauses of 30, 60 and 120 seconds, and gives up straight away on HTTP 429 ("too many requests"), because retrying that is what gets an IP blocked for days. The tests replace the network and the clock with fakes, so they check the waiting without waiting.

**`raw_cache.py`.** Every downloaded file is saved in `data/raw/` under its SHA-256 checksum, a 64-character fingerprint of its content. Two downloads with identical content share one file; a revised file gets a new name even if ISTAT kept the old one. `DownloadRecord` is the line the manifest keeps for each file: URL, time retrieved, size and checksum (ADR 0002).

## 2. Finding ISTAT's population files

**`istat/demo_site.py`.** ISTAT publishes the population files on demo.istat.it, linked from two ordinary web pages. This module reads those pages like a browser would: it lists the years in the POS page's drop-down, opens the page for each year, and picks out the one link ending in `_it_Comuni.zip`. From the RIC page it picks the 2002–2018 reconstruction file. If a page stops looking as expected (no drop-down, no link, two candidate links) it raises `DiscoveryError` with a message saying so, rather than guessing. The tests run on trimmed copies of the real pages, saved in `tests/istat/fixtures/`.

## 3. Reading the yearly population files (2019 onward)

**`istat/posas.py`.** Turns one year's POSAS file into a table with one row per municipality: code, name and total population. The file has one row per municipality and age, plus a total row with age 999; only the total is kept. Before trusting the file, the reader checks that it is for the expected year, that the header is unchanged, that males plus females equal the total on every row, and that every municipality's ages add up to its total row. Any surprise raises `PosasFormatError`. It also records whether the year is a provisional estimate: ISTAT writes "(stima)" in the file's title, and the map will mark that year as provisional.

## 4. Reading the reconstruction (2002–2019)

**`istat/reconstruction.py`.** ISTAT revised the yearly population for 2002–2019 so it joins the census figures without a jump, and publishes it as one zip holding one small CSV per municipality (ADR 0007). Each CSV is a grid: ages down the side, years across the top, a `Totale` row at the bottom, repeated for males, females, Italians and foreigners. The reader takes only the first grid (everyone) and checks that its ages add up to its `Totale`, that the municipality code in the title matches the file name, and that every file covers the same years. One thing to remember when reading later modules: all files use a single, later municipality list, that of 1 January 2020. Mappano, created in 2017, has zeros before 2017, because its people were still counted in the municipalities it was carved out of.

## 5. What changed since last time

**`manifest.py`.** The published `manifest.json` lists every file the pipeline downloaded, with its checksum. `compare_downloads` puts last run's list next to this run's and reports what is new (a URL never seen, such as next year's file), revised (same URL, different checksum) or gone. The monthly scheduled run uses this to decide whether there is anything to rebuild.

## 6. Pipeline step 1: `fetch_population`

**`istat/sdmx_check.py`.** A second opinion. ISTAT also serves its database through SDMX, a query service that is slow and sometimes does not answer. Two queries ask it for Roma's whole series in both dataflows, and every year is compared with the bulk files, including the "estimate" flag. If SDMX does not answer, the check is skipped and the run says so. If it answers with different numbers, the run fails (ADR 0008).

**`fetch_population.py`.** Puts sections 1–4 together. It downloads every POSAS year on offer and the reconstruction, reads and checks them all, runs the SDMX cross-check, and only then writes four files to `data/interim/`: `population_posas.parquet` (one row per municipality and year from 2019, each year on its own municipality list, with an `is_estimate` column), `population_reconstruction.parquet` (2002–2019, all on the 1 January 2020 list), `population_downloads.json` (the manifest records) and `population_sdmx_check.json` (the cross-check report). Writing nothing until everything has succeeded is what keeps the last good data when ISTAT is unreachable. Run it with `uv run popmap fetch-population`; it takes about five minutes because of the throttle. `cli.py` turns source problems into a one-paragraph error and exit code 1.

## 7. Reading the boundaries

**`istat/boundaries.py`.** ISTAT's boundary files are shapefiles: map shapes plus a table of attributes. `newest_generalised_url` finds the newest 1 January file on ISTAT's boundaries page; its date becomes the reference geography (ADR 0001). `read_boundaries` reads three layers out of the zip: regions, provinces (UTS) and municipalities. It insists on UTM zone 32N coordinates, in metres, so areas come out in square metres. It reads names as UTF-8, because nothing in the file says so and a guess garbles accents. It also turns codes stored as numbers back into fixed-width strings (`1` becomes `"001001"`-style codes). `check_boundaries` then checks that the layers agree: every province and region code is used by some municipality, and the municipalities' areas add up to the official shape's area within 0.2% (ADR 0004 as amended by ADR 0009). ISTAT simplified each layer separately, so on the 2026 file the smallest provinces differ by up to 0.13%. The tests build miniature shapefiles with the same layout as ISTAT's.

## 8. Pipeline step 2: `fetch_boundaries`

**`fetch_boundaries.py`.** Two requests: the boundaries page, then the newest zip (about 10 MB). The zip goes into the raw cache like the population files. It is read and checked with section 7's reader, and only then written to `data/interim/`: one GeoParquet file per layer (`boundaries_regions.parquet`, `boundaries_provinces.parquet`, `boundaries_municipalities.parquet`), `boundaries_reference.json` (the reference date and unit counts) and `boundaries_downloads.json`. GeoParquet is Parquet with the shapes and the projection stored alongside the attributes, so later steps read it back with `geopandas.read_parquet`. Run it with `uv run popmap fetch-boundaries`. When reporting what changed, each step compares only its own files with the manifest, so a step never reports another step's files as gone.

Something the next step must handle: the 2026 boundaries and the 2026 population estimate have the same 7,896 municipalities, but not the same codes. In the boundaries, Sardinia's 377 municipalities already carry the codes of its 2026 reorganisation (`112xxx` to `119xxx`). The population file still uses the old ones (`090xxx`, `091xxx`, `092xxx`, `095xxx`, `111xxx`). The names match one to one. Mapping old codes to new is the crosswalk's job (ADR 0005).
