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

## 4a. Reading the censuses (1951–2001)

**`istat/census.py`.** The map's history before 2002 (ADRs 0014 and 0015). ISTAT publishes the resident population of every municipality at each census since 1951, already moved onto today's municipalities: Valsamoggia, created in 2014, has a 1951 figure. The module asks ISTAT's SDMX service for it in one request, keeps the six census years before 2002, and checks that every year lists the same municipalities and that they add up exactly to ISTAT's own figure for Italy. Vajont, founded in 1971, has no figure for 1951 and 1961 and gets 0. Because census figures never change and the request takes minutes, this runs only when you ask for it (`uv run popmap fetch-census`), and the result is kept in the repository as `data/census/istat_census.csv`, one row per municipality and one column per census, next to a JSON file that records where it came from. `CENSUS_DATES` holds each census day: the figures count people on that day, not on 1 January, and the adapter (section 10) dates them that way.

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

## 9. The crosswalk

**`istat/situas.py`.** SITUAS is ISTAT's register of territorial units, with a JSON service that answers one report at a time. Two reports are used. Report 129 lists every event that changed a municipality since 1991, each as a pair of codes: for an extinction (ES), renumbering (RN) or change of province (AP) the pair runs from the old code to the new one; a creation (CS) runs from the new code back to each municipality it came from. Report 61 lists the municipalities in force on a date. The readers check the columns and the event types they know, so a changed report fails instead of silently producing a wrong map.

**`crosswalk.py`.** For every code that ever held population, which municipality of the reference date are its people in now? A code alone does not answer that, because ISTAT has reused 48 codes: Aggius was 090001 until 2006, 104001 until 2016, 090001 again until 2026 and is 113001 now. So each row of the crosswalk is one *lifetime* of a code, from `valid_from` (inclusive) to `valid_to` (exclusive). Its reference code is found by following the events forward, one move at a time, up to the reference date. Events after the reference date (nine on 4 December 2026, such as the Castegnero Nanto merger) are ignored. Every weight is 1 (ADR 0005), and `method` says how exact that is. `partial_ignored` means that part of the territory changed hands since 2002 and the people in it stay where ISTAT counted them; then come `merge`, `recode` and `identity`.

Which list is a population table on? A table "on 1 January Y" might leave out that day's events or include them, and ISTAT does both. POSAS 2019, 2020, 2024 and 2026 leave them out (so POSAS 2026 still has Sardinia's old codes). POSAS 2023 includes its 1 January merger. `match_list_date` therefore tries both lists and keeps the one that matches the file's codes exactly; if neither does, the run fails. On the real files every POSAS year and the reconstruction match one of the two.

**`build_crosswalk.py`.** Step 3. It reads the reference date written by step 2 and downloads reports 129 and 61 for that date. It checks that SITUAS's municipalities are exactly the boundary file's. It also checks ISTAT's separate Sardinian code file: its 377 old-to-new pairs must be exactly SITUAS's Sardinian recodes of 1 January 2026 (`istat/sardinia_codes.py`; the CSV is in Windows-1252). It then builds the crosswalk and writes `crosswalk.parquet`, `reference_municipalities.parquet` (report 61, kept for its NUTS 2024 codes), `crosswalk_report.json` and `crosswalk_downloads.json`. The report lists the events left out and the partial transfers that cross a UTS boundary (only Posada and Budoni, 2011). Run it with `uv run popmap build-crosswalk`, after `fetch-boundaries`.

## 10. Pipeline step 4: `harmonise`

**`adapter.py`.** The contract between a data source and the rest of the pipeline (SPEC section 4.3, ADR 0001). A `Protocol` is Python's way of saying "any class with these methods will do", checked by mypy without inheritance. An adapter returns plain tables with fixed columns: the reference units and their hierarchy, the population observations, the shapes, the crosswalk and the metadata. Adding a country later means writing a new adapter, not changing what follows.

**`harmonise.py`.** The core, which knows nothing about ISTAT. `to_reference` matches each observation to the crosswalk row of its code on its list date, multiplies by the weight and sums by reference municipality. On every run it checks two properties from SPEC section 9: each observation is mapped exactly once with weights summing to 1, and each year's national total is unchanged. `aggregate` then sums municipalities up to provinces, regions and Italy, giving each row a `unit_id` such as `istat:2026-01-01:province:201`. The output is `population_harmonised.parquet`: 200,655 rows (7,896 + 110 + 20 + 1 units × 25 years), in under a second.

**`istat/adapter.py`.** The ISTAT implementation. It reads the outputs of steps 1–3 and downloads nothing. It uses the censuses for 1951–2001 (dated on census day), the reconstruction for 2002–2018 and POSAS from 2019, and finds each table's list date with `match_list_date`. The census table turns out to be on the same list as the reconstruction. Names and hierarchy come from the boundary file, whose names are the official bilingual forms ("Aldino/Aldein"); NUTS 2024 codes come from SITUAS. A province or region gets a NUTS code only when the two cover exactly the same municipalities. Seven of Sardinia's eight new provinces therefore get none, and neither does Trentino-Alto Adige, which is two NUTS 2 regions. Oristano does get one, because the reform left its territory unchanged. `reconstruction_overlap` puts both files' 2019 values side by side on the reference municipalities for the validation step; on the real data all 7,895 are equal.

At municipality level, a municipality formed from parts of others shows zero before it existed, because ISTAT counted those people in its parents (Mappano: 0 until 2016, 7,101 in 2017). Provinces and above are not affected, as the parents are in the same province.

## 11. Pipeline step 5: `validate`

**`eurostat.py`.** Reads Eurostat's NUTS 3 population, which arrives as JSON-stat: a cube of numbers stored as one flat list, plus the labels of each dimension. The position of a value in the list is computed from its geo and year indices, like a cell in a row-major array.

**`validate.py`.** Runs the checks that only make sense on the real data and writes `validation_report.json`, even when a check fails, because the report is what the owner reads. The run then fails if any check did. The checks: every level adds up to the one above; the reconstruction and POSAS agree exactly on 2019 for every municipality; every province outside Sardinia is one NUTS 3 region; each such province matches Eurostat within 0.1% every year; and Sardinia's total matches the sum of its NUTS 3 regions (ADR 0003). The newest ISTAT year (2026) cannot be checked until Eurostat publishes it, and the report says so.

One exception is written into the check itself (ADR 0010). Montecopiolo and Sassofeltrio moved from Pesaro e Urbino to Rimini in 2021. The pipeline counts them in Rimini in every year (2026 boundaries), but Eurostat counts them where they were at the time. `adjust_for_transfers` moves their harmonised population from one Eurostat value to the other before comparing, and the report lists every adjustment. After that, all 2,448 province-years match. If Eurostat ever back-casts the transfer, the adjustment itself opens a gap and the check fails, so the list cannot quietly go stale.

## 12. The metrics

**`metrics.py`.** The five formulas of SPEC section 6 (index, % change, absolute change, annualised rate, relative index) and `spans_break`, which says whether a period crosses a change of source or method (2001/2002, census to yearly estimates; 2018/2019, reconstruction to permanent census). `decimal_year` turns a date into a time in years (4 November 1951 is 1951.84), and the annualised rate uses it, because the censuses were not taken on 1 January (ADR 0015). The website computes the same things in TypeScript; both are tested against the cases in `tests/fixtures/metrics_cases.json`, whose expected values were worked out by hand. The tests also check the properties SPEC section 9 lists: the index is 100 when the two years are the same, going there and back gives 100², and the annualised rate compounds back to the index.

## 13. Pipeline step 6: `export`

**`export.py`.** Writes the three kinds of file the website reads (ADR 0011). `population.json` is the tidy table (unit, level, year, population, flags) for regions, provinces and Italy, plus the list of series breaks. `region.topo.json` and `province.topo.json` are the shapes: each shape gets its id, name and centroid, which is computed in UTM 32N on ISTAT's full-detail shape and only then turned into longitude and latitude. mapshaper then keeps 15% of the vertices and writes TopoJSON, a format that stores each shared border once, so neighbours stay attached and the file stays small (about 150 KB for the provinces). `manifest.json` records every downloaded file, the sources and their licences, and a checksum of each exported file. The step refuses to run if the last validation failed, and checks that each map holds exactly the units of the table.

**`cli.py`.** `uv run popmap build` runs steps 1 to 6 in order and stops at the first failure, leaving the last good files in place. `release-changes` compares the population and boundary files of an earlier manifest with the current one; the monthly workflow (`.github/workflows/pipeline.yml`) uses it to decide whether to open a pull request.

## 14. The website: data and pure functions

The site is in `site/`, written in TypeScript (JavaScript with type checks). Start with the modules that only compute, and leave the ones that draw for last.

**`site/src/data.ts`.** Loads the four files from `site/data/` and builds `PopulationTable`, which answers "population of unit X on 1 January Y" and Italy's index for the "relative to Italy" toggle.

**`site/src/metrics.ts`.** The same formulas as `metrics.py`. `metricValue` also handles "relative to Italy": it divides P_t by Italy's growth factor before applying the formula, so every measure becomes "beyond Italy's own change" (ADR 0013).

**`site/src/state.ts`.** Everything the user can set (years, level, map type, measure, scale, language) as one object, `AppState`, and its encoding in the URL (`?b=2002&t=2026&level=province…`). An invalid value in a link falls back to the default, so old links keep working.

**`site/src/view.ts`.** For one state, every unit's two populations, its measure and its cartogram scale factor. `deviationForBase` fixes the colour scale for a base year: it looks at every comparison year and takes the largest change, so the colours do not rescale while the slider moves.

**`site/src/colour.ts`.** The diverging purple–orange scale, symmetric about "no change", continuous or in 9 classes.

**`site/src/cartogram.ts`.** The cartogram in four lines of geometry (ADR 0012): scale each shape about its centroid by sqrt(P_t / P_b), so its area changes by exactly P_t / P_b. On screen this is an SVG `transform`, which the browser applies without recomputing any shape: that is what keeps dragging smooth. The tests measure the area of a scaled polygon to check the property.

**`site/src/i18n.ts` and `site/i18n/`.** Every interface string in `en.json` and `it.json`; a test checks both files have the same keys and placeholders. Numbers are formatted with the language's conventions (1,234 or 1.234), and regions get their English name in English mode from `region-names.en.json`.

## 15. The website: drawing and wiring

**`site/src/map.ts`.** Draws the map with D3. When the level changes it projects the outlines once (transverse Mercator, close to the UTM zone the pipeline measures in). After that, an update only changes each shape's fill and transform, with a short transition. In the cartogram the true outlines stay behind as thin "ghost" lines, and shrinking units are drawn last so they sit on top.

**`site/src/legend.ts`, `tooltip.ts`, `about.ts`, `csv.ts`, `format.ts`.** The legend under the map, the box that follows the pointer (or keyboard focus) with all the values, the about panel built from the manifest, the CSV of the table on screen, and how each measure is written.

**`site/src/main.ts`.** Connects everything. Every change (a slider, a radio button, the language) goes through `update`, which changes the state and calls `render`; `render` rewrites the URL, the controls, the map, the legend, the notes and the tooltip from that one state, so they can never disagree. Play advances the comparison year once every 0.7 seconds from the base year to the latest.

**`site/index.html` and `site/src/style.css`.** The fixed page: controls in a form, keyboard-operable, beside the map on a wide screen and below it on a phone.
