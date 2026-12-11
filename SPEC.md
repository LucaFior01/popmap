# Italian population change map: specification

Version 1.10, 11 December 2026. Written for Claude Code. Read the whole file before writing any code.

Changes in 1.1, after the data-source checks recorded in ADRs 0001–0005: population now comes from ISTAT bulk files, with SDMX as a cross-check (section 5.1). Sardinia's reform took effect on 1 January 2026, giving 110 provinces (section 4.2). The reference municipality list comes from SITUAS at a fixed date (section 4.1).

Changes in 1.2: the reconstruction runs to 2019 and is read from the per-municipality file (ADR 0007, section 5.1).

Changes in 1.3: the site has three maps, called scopes: the world by country (UN WPP), Europe by NUTS region (Eurostat) and Italy (ISTAT, unchanged). See section 4.5 and ADRs 0020–0025. Section 10.2 is now built.

Changes in 1.4: the Italy scope reaches back to 1951 with the censuses of 1951–2001, on today's boundaries, dated on census day (section 5.1, ADRs 0014–0015). Section 10.1 is built from 1951; earlier censuses are left out.

Changes in 1.5: the three maps are joined by zoom: zooming into Europe on the world map hands over to the Europe map, and into Italy to the Italy map (section 4.5, ADR 0026).

Changes in 1.6: the contiguous cartogram stretch goal is built as a third map type, the population cartogram: area is population in the comparison year, precomputed for every year (section 8.3, ADR 0028).

Changes in 1.7: the three scopes become layers of one continuous map, drawn on a canvas with an adaptive projection, whose detail fades in as you zoom (section 4.5, ADR 0029; supersedes ADR 0026). The colour scale is lopsided, shared by every layer, and the growth rate is the default measure (section 8.2, ADR 0030). The page is a full-bleed map with light, dark and system themes and an embed mode (section 8.7, ADR 0031).

Changes in 1.8: the non-contiguous change cartogram is removed; the population cartogram is the only cartogram (section 8.3, ADR 0032; supersedes ADR 0012) It opens on the world, and a place without figures for the period falls back to a wider one (ADR 0033).

Changes in 1.9: the sources' figures are labelled with what they count: the UN's are mostly de facto (present) population, not resident (ADR 0034). A unit whose own series breaks within the period is dotted on the choropleth (the cartogram says it in the card); ISTAT's census and registry corrections of 1% or more in a year count as breaks (ADR 0035). ISTAT's yearly demographic balance is a fourth bulk download, and an option leaves its statistical adjustments (census and registry corrections) out of Italy's change (section 5.1, section 6, ADR 0036).

Changes in 1.10: Italy is yearly from 1982, from ISTAT's intercensal reconstructions 1982–1991 and 1992–2001 on 1 January; the censuses stay on the map up to 1981 (section 5.1, ADR 0016).

## 0. How to work on this repo

The owner (Luca) will study this code module by module after you write it. He is an economist who writes analysis scripts in Python, R and Stata, not a trained programmer. Optimise for readability over cleverness.

- Small atomic commits, one logical change each, with commit messages that explain why.
- Record every design decision in `docs/decisions/` as a short architecture decision record (ADR): context, options considered, choice, consequences. One numbered file per decision.
- Type hints on every Python function. TypeScript in strict mode on the front end.
- Docstrings say what a function does and why it exists. Comments explain why, not what.
- Prefer plain functions and small modules. No metaprogramming, no deep class hierarchies.
- Tests are written with the code they test, not afterwards.
- Keep `docs/STUDY_GUIDE.md` current: a suggested reading order of the modules, from data in to pixels out, one paragraph per module.
- Some facts about data sources below are unverified (dataflow IDs, file layouts, exact coverage). Verify them by querying the source, and record what you found in an ADR. Never hard-code an ID from memory.

## 1. Goal

A public, bilingual (English and Italian) interactive web map of how resident population changed between a base year and a comparison year, for Italian regions and provinces. Two views:

1. **Choropleth.** Each unit coloured by its change since the base year.
2. **Cartogram.** Each unit's area in proportion to its population in the comparison year, neighbours attached (since 1.6; until 1.8 this was a non-contiguous cartogram scaled by change, see ADR 0032).

The user drags a comparison-year slider and the map updates smoothly.

Since version 1.3 the same two views also exist for the world by country and for Europe by NUTS region (section 4.5).

The proof of concept (PoC) covers 2002 to the latest available year. The architecture must allow two later extensions: Italian census years back to 1861, and other EU countries. Neither is built now, but both shape the design (sections 4 and 10).

## 2. Architecture

Three layers.

1. **Pipeline (Python).** Fetches data, harmonises geography, validates, writes static files. Runs locally and in GitHub Actions.
2. **Data artefacts.** Static files published with the site: one population table, one TopoJSON file per geographic level, one manifest.
3. **Front end (TypeScript and D3, built with Vite).** A static site on GitHub Pages. It reads only the data artefacts and never calls ISTAT or Eurostat.

Reason for the split: ISTAT's SDMX service allows 5 queries per minute per IP and blocks an IP for one to two days when that is exceeded. A page that queried it per visitor would be blocked. "Up to date" is achieved by the pipeline checking for new releases on a schedule.

## 3. Tooling

- Python 3.12, managed with `uv`, `src/` layout, `pyproject.toml`.
- `pytest`, `ruff`, `mypy` (strict on `src/`).
- HTTP with `httpx`. For SDMX, evaluate the `sdmx1` package against ISTAT's endpoint. If it does not handle it cleanly, write the queries by hand with `httpx`. ADR either way.
- Tables: pandas or polars, pick one and write an ADR. Parquet for internal storage, compact JSON or CSV for the front end.
- Geometry: `geopandas`, `shapely`, `pyproj`. Simplification and TopoJSON conversion with `mapshaper` (CLI), called from the pipeline.
- Front end: Vite, TypeScript strict, D3 (`d3-geo`, `d3-scale`, `d3-transition`), `topojson-client`, tests with Vitest. No UI framework unless an ADR justifies it.
- CI: GitHub Actions runs lint, type checks and tests on every push. A separate scheduled workflow runs the pipeline (section 7).
- Environment: WSL2/Ubuntu, code under `~/dev`. Disk is limited (about 30 GB free). Raw downloads go in a gitignored `data/raw/` cache and are never committed.

## 4. Geography model

This is the core design decision. Settle it before writing anything else.

### 4.1 Principle

Comparisons over time only make sense on a fixed geography. Every year's data is re-expressed on one reference geography by re-aggregating municipalities. Default reference: ISTAT boundaries at 1 January of the latest available year (currently 1 January 2026). Municipalities that later merged are summed for earlier years. A municipality that changed province carries its population to its current province.

The list of reference municipalities is taken from SITUAS at the fixed reference date (report 61, with `pdata` set to the reference date), never from the "current" municipality list on istat.it. That list is updated as changes happen during the year: on 21 February 2026 it already had 7,894 municipalities, against 7,896 in the 1 January 2026 boundaries. Territorial changes dated after the reference date are ignored.

The province level is the ISTAT supra-municipal unit (UTS: province, metropolitan city, free consortium), identified by `COD_UTS`.

### 4.2 Identifiers

Do not use NUTS codes as the primary key, for three reasons:

- NUTS is revised every three years, so a NUTS code means nothing without its version.
- NUTS 2024 came into force on 1 January 2024, before the reform of Sardinia's provinces. The reform was legislated in 2025 and took effect on 1 January 2026. It replaced Sardinia's 5 units with 8 and gave all 377 Sardinian municipalities new codes, bringing Italy to 110 provinces. Current Italian provinces and NUTS 2024 level 3 (5 Sardinian regions) therefore do not match in Sardinia.
- NUTS has no history before the 2000s. The 1861 extension will be ISTAT-only.

Instead:

- A unit is identified by (scheme, version, code), for example `("istat", "2026-01-01", "<province code>")`.
- Each unit carries mapped attributes: its parents (province, region, country) and its NUTS 2 and NUTS 3 codes in an explicitly stated NUTS version, taken from a crosswalk table. ISTAT's SITUAS portal gives the NUTS correspondence for Italian units at any date from 2006.
- Geography schemes are pluggable. The PoC implements one scheme, `istat`. The EU extension will add a `nuts` scheme fed by Eurostat, in which Italy also appears.

### 4.3 Extensibility rule

Adding a new data source or country must mean adding one adapter module and its tests, without modifying the harmonisation core, the metrics or the front end. Define the adapter interface (a Python `Protocol`) in the PoC even though only the ISTAT adapter exists. An adapter provides:

- the units of its scheme and their hierarchy
- population by unit and reference date
- boundaries for the reference geography
- a crosswalk from historical units to reference units
- metadata: source URL, licence, release date, population concept (resident or present), reference-date convention.

### 4.4 Crosswalk

Build a municipality crosswalk from ISTAT's records of territorial changes (SITUAS and the "Codici dei comuni, delle province e delle regioni" files, including the file pairing old and new Sardinian codes). Each row maps (municipality code, valid from, valid to) to a reference municipality with a weight. Weights are 1 for merges and renames. Splits are rare and need a population-based weight: document the method in an ADR.

### 4.5 Scopes

A scope is one source with its own reference geography, levels, sources and files (ADR 0020). There are three: `world` (UN WPP countries on Natural Earth shapes, ADR 0021), `europe` (Eurostat NUTS 2024 regions from 2014, ADR 0022) and `italy` (ISTAT, sections 4.1–4.4). Each scope is one adapter. The pipeline writes each scope to `site/data/<scope>/` in the shared compact format (ADR 0024).

Since 1.7 the site shows the scopes as layers of one map (ADR 0029). The world's countries are always drawn; Europe's NUTS 2 regions and Italy's regions fade in at about a continent's zoom, NUTS 3 regions and Italy's provinces at about a country's. A layer is shown only if its source has figures for both chosen years, so for 1951–1991 Europe stays at country level while Italy's provinces still appear. Where an Italy layer is shown, Europe's Italian units of the same tier are left out, so Italy is always drawn from ISTAT. The projection is Equal Earth for the world and turns smoothly into a Lambert azimuthal equal-area centred on the view as you zoom in (ADR 0023 as amended by ADR 0029). The URL keeps the view (`v=lon,lat,zoom`); `scope=` names where a link without a view opens, so old links still open Italy.

## 5. Data sources

### 5.1 Population: ISTAT (primary)

- Concept: resident population on 1 January, total, by municipality. Before 1982: resident population on census day.
- **Primary source: bulk files on `demo.istat.it`** (ADR 0002). The SDMX service cannot deliver the municipal table: the all-municipality request for one year timed out after 15 minutes, and the per-region request failed with a server error.
  - 2019 onward (permanent census): one file per year, `POSAS_<YYYY>_it_Comuni.zip`, linked from `https://demo.istat.it/app/?i=POS`.
  - 2002 to 2019 (intercensal reconstruction): one file, `PopolazioneEta-SingolaArea-Comuni.zip`, linked from `https://demo.istat.it/app/?i=RIC` (ADR 0007). It is coded on one later municipality list (7,914 municipalities), not on each year's list. Its 2019 is used only to check the join with POSAS; the map uses POSAS for 2019.
  - 2019 onward, demographic balance (ADR 0036): one file per year, `P2_<YYYY>_it_Comuni.zip`, linked from `https://demo.istat.it/app/?i=P02`. Used only for its "Aggiustamento statistico": the census and registry corrections of each year, which the map can leave out of the change. The latest year is provisional and has none yet.
  - 1951 to 2001 (censuses, ADR 0014): SDMX `DF_DCSS_POPRES_SERIES_TV_1`, one request for every area, on the same 7,914-municipality list. Downloaded once by `popmap fetch-census` and kept in `data/census/`, because the figures never change and the request takes minutes. Since 1.10 the map shows 1951–1981; the 1991 and 2001 counts only check the joins.
  - 1982 to 2001 (intercensal reconstructions, ADR 0016): 1982–1991 from `RICOSTRUZIONE_1982_1991_TUTTO.zip` on demo.istat.it (the 1981 census list), 1992–2001 from SDMX `164_305_DF_DCIS_RICPOPRES2001_23` (the 2001 census list). Downloaded once by `popmap fetch-intercensal` and kept in `data/intercensal/`. A break separates 1991 from 1992: the first reconstruction misses the 1991 census by up to 3% in a few provinces.
- The bulk downloads are fully automated. File URLs are discovered from the links on those pages, not hard-coded. Every file's URL, retrieval time, size and SHA-256 checksum go into the manifest. The scheduled run detects new yearly files and revised files (changed checksum).
- **Cross-check: SDMX REST** at `https://esploradati.istat.it/SDMXWS`. Dataflows `22_289_DF_DCIS_POPRES1_24` (2019 onward) and `164_164_DF_DCIS_RICPOPRES2011_24` (2002–2019). Use it for a few single-municipality queries per run only. Limit of 5 queries per minute per IP, with a block of one to two days if exceeded.
- The latest year is published as an estimate (flagged `e` in SDMX, "stima" in the bulk file). Carry the flag through to the front end.
- The 2018/2019 join is between two methods. For Roma the two series give the same value on 1 January 2019, so a level jump is not expected. The pipeline checks this for every municipality by comparing the two bulk files' 2019 values. Flag the method change (section 6).

### 5.2 Population: Eurostat (validation now, EU source later)

- Table `demo_r_pjanaggr3`: population on 1 January by NUTS 3 region.
- API: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/<DATASET>`, returns JSON-stat, filterable with `geoLevel=nuts3` and by time.
- PoC use: a test comparing ISTAT-derived provincial totals with Eurostat NUTS 3 totals, matched through the crosswalk. Exclude and list the 8 Sardinian units, and compare Sardinia as a regional total instead (ADR 0003). Tolerance: 0.1% per unit and year. If the test fails, the run fails and reports the differences to the owner; the tolerance is never loosened without a new approved ADR.

### 5.3 Boundaries: ISTAT

- "Confini delle unità amministrative a fini statistici": annual, as of 1 January, since 2002. Generalised and detailed versions, in WGS84 and UTM 32N.
- Use the generalised version of the reference year in UTM 32N (EPSG:32632) for all area and centroid computations. Reproject to WGS84 only at export.
- Export TopoJSON per level (region, province), simplified with `mapshaper` to a web-friendly size (target under about 500 KB per level, ADR on the setting). Preserve topology so neighbours share borders.

### 5.4 Boundaries: Eurostat GISCO (later)

NUTS boundaries are available from GISCO as TopoJSON and GeoJSON. Not used in the PoC.

## 6. Metrics

Computed in the front end from the population table (it is small), and also in Python for testing. Both implementations must agree on shared test fixtures.

For base year b and comparison year t:

- index = P_t / P_b × 100
- percent change = index - 100
- absolute change = P_t - P_b
- annualised growth rate = (P_t / P_b)^(1 / (t - b)) - 1, undefined when t = b
- relative index (optional toggle) = unit index / reference index × 100. The reference is the place in focus: Italy, the EU, or the world (ADR 0040).
- density = P_t / area, in people per km², from the areas the pipeline measures (ADR 0039). It looks at year t alone; b plays no part, and "relative to" does not apply.

t may be earlier than b. The metrics stay defined; label the view clearly.

Break flag: if the interval between b and t spans a known series break, show a warning. A unit whose own series breaks within the interval (Eurostat's `b`, or ISTAT's census and registry corrections of at least 1% of its population in one year) is dotted on the choropleth; on the cartogram the card and the notes say it (ADR 0035).

Excluding statistical adjustments (Italy only, an option, ADR 0036): the corrections C made between the two dates are taken off the later date's population, so for b < t the index is (P_t − C) / P_b × 100, and for t < b it is P_t / (P_b − C) × 100.

## 7. Pipeline

Each step is a separate module with its own tests.

1. `fetch_population`: discover and download the bulk files (section 5.1), with a cache keyed by SHA-256 checksum, retries with backoff, and a throttle of at most one request every 15 seconds on any ISTAT host. It also runs the small SDMX cross-check.
2. `fetch_boundaries`
3. `build_crosswalk`
4. `harmonise`: every year's municipal data onto the reference geography, then aggregate to province, region and country.
5. `validate`: run the property checks from section 9 on the real data. Fail the run if any check fails.
6. `export`:
   - `site/data/population.json` (tidy: unit_id, level, year, population, flags)
   - `site/data/region.topo.json`, `site/data/province.topo.json`
   - `site/data/manifest.json` (sources, file URLs, retrieval dates, sizes and SHA-256 checksums per downloaded file, release identifiers, versions, reference geography)
7. `cartograms`: one contiguous population cartogram per level and year, `site/data/<scope>/cartogram-<level>.json`, computed from the exported files alone (section 8.3, ADR 0028).
8. `areas`: each drawn unit's area in km², `site/data/<scope>/areas.json`, measured from full-resolution boundaries (WPP land area for countries), for the density measure (ADR 0039). Run when the reference geography changes; not part of `build`.

One command runs everything from a clean checkout (for example `uv run popmap build`).

Scheduled run: GitHub Actions, monthly. A new release is a new yearly bulk file or a known file whose checksum changed, compared with the last manifest. If one is detected, rebuild and open a pull request with the updated data and a summary of what changed. Do not commit straight to `main`. GitHub Actions runners share IP addresses, so ISTAT's rate limit may already be used up by others: on a 429 response or a block, keep the last good data and fail loudly with a clear message.

## 8. Front end

### 8.1 Controls

- Zoom and pan: mouse wheel, pinch with two fingers, dragging, double-click, arrow keys and + and −, and buttons. World / Europe / Italy buttons fly the map there; detail follows the zoom (ADR 0029).
- Base year: slider plus input box.
- Comparison year: slider plus input box. This is the one the user drags to watch the map change.
- Play button that animates the comparison year from the base year to the latest year.
- Level: follows the zoom (ADR 0029).
- Map type: choropleth, cartogram (change) or population cartogram.
- Metric (choropleth): annualised rate (default), % change, index or population density (ADR 0039), with a toggle for "relative to" the place in focus: the world, the EU or Italy (ADR 0040; off for density). Absolute change is in the card and the CSV, not on the map (ADR 0030).
- Theme: light, dark or the system's, kept in the browser (ADR 0031).
- Language: EN or IT.
- All state encoded in the URL query string, so any view can be shared.
- Years labelled as "1 January YYYY" in tooltips and the about panel.

### 8.2 Choropleth

- Diverging colour scale centred on no change (index 100), colourblind-safe. Since 1.7 it is lopsided: each side runs to its own extreme, the legend is drawn to scale, and one scale serves every layer (ADR 0030).
- For a given base year, the colour domain stays fixed while the comparison year moves, so dragging shows change rather than rescaling (ADRs 0027, 0030).
- Toggle between continuous and classed scales.
- Legend showing the domain and the no-change midpoint.
- Density has its own sequential scale in one hue, on a logarithmic axis, from the 2nd to the 98th percentile (ADR 0039).

### 8.3 Cartogram

The non-contiguous change cartogram that the PoC built here (ADR 0012) was removed in 1.8 (ADR 0032).

**Population cartogram (built in 1.6, ADR 0028).** The second map type, contiguous, in the style of Worldmapper: each unit's area is its population in the comparison year, so neighbours stay attached and the map is distorted rather than overlapping. It uses the flow-based method of Gastner, Seguy and More (2018), precomputed in the pipeline (step 7) for every year of every scope and level, so any pair of years is two precomputed maps. The base year sets the colour (the chosen measure, as on the choropleth) and dashed outlines of the base year's own cartogram. Changing the comparison year morphs the shapes. Places are no longer at their geographic position, so this map type shows one scope at a time, picked with the World / Europe / Italy buttons, and pans and zooms as a flat picture (ADR 0029). Clicking it opens the world; Europe and Italy are picked with the place buttons, and a place without figures for both years falls back to the nearest wider one, with a note (ADR 0033).

### 8.4 Tooltip

Since 1.7 a card in a corner rather than a box at the pointer: unit name and source, the chosen measure, a line of the unit's population over time, P_b, P_t, absolute and % change, annualised rate, and a break warning when relevant.

### 8.5 Bilingual interface

- All interface strings in `site/i18n/en.json` and `site/i18n/it.json`.
- Unit names: official Italian names, including the official bilingual forms (Valle d'Aosta/Vallée d'Aoste, Bolzano/Bozen and so on). In EN mode, regions use their common English name where one exists (Lombardy, Tuscany, Sicily), from a maintained mapping file.
- Numbers formatted by locale (it-IT and en-GB).

### 8.6 About panel

Sources with links, retrieval dates from the manifest, the population concept, the reference geography, known series breaks, and a CSV download of the table currently on screen.

### 8.7 Accessibility, layout, performance

- Keyboard-operable sliders and controls, visible focus.
- Values always available in the tooltip and the CSV, so nothing depends on colour alone.
- Responsive layout that works on a phone. The map fills its container; `?embed=1` drops the headline for use inside another page (ADR 0031).
- The map itself takes keyboard focus: arrow keys pan, + and − zoom, and the unit under a crosshair is shown in the card (ADR 0029).
- First load under about 1 MB of data. Slider dragging smooth (target 60 fps) at province level on a mid-range laptop.

## 9. Tests

Tests assert properties of the data and the model, never snapshots of a previous run.

Python:

- For every year, provinces sum to their region and regions sum to Italy.
- Harmonisation conserves people: for every year, the national total after harmonisation equals the total before.
- Every source municipality-year is mapped by the crosswalk exactly once (weights sum to 1).
- The index is 100 for every unit when t = b.
- Round trip: index(b to t) × index(t to b) = 100².
- The annualised rate compounds back to the index.
- ISTAT and Eurostat provincial totals agree within a tolerance set in an ADR, with excluded units listed.
- The exported TopoJSON contains exactly the units in the population table, and vice versa.

TypeScript:

- Metric functions match the Python results on shared fixtures.
- Cartogram (ADR 0028): an even density moves no point, and a small map's areas reach their population shares within tolerance. (The change cartogram's area test went with it, ADR 0032.)
- URL state round-trips (encode then decode returns the same state).
- Every interface string key exists in both languages.

## 10. Roadmap after the PoC (design for it, do not build it)

### 10.1 History back to 1861 (built from 1951 in 1.4, yearly from 1982 in 1.10)

What was built: the censuses of 1951, 1961, 1971, 1981, 1991 and 2001, from ISTAT's SDMX series `DF_DCSS_POPRES_SERIES_TV_1`, which is already on today's municipalities (ADR 0014). Each figure keeps its census day; the slider snaps to the years that exist, with no interpolation; growth rates use the exact time between dates; a break separates the 2001 census from 1 January 2002 (ADR 0015). The table is downloaded once with `popmap fetch-census` and kept in `data/census/`. Since 1.10 the yearly reconstructions 1982–2001 replace the 1991 and 2001 censuses on the map (ADR 0016). Not built: 1861–1936 (scanned volumes only) and yearly figures for 1952–1981 (ISTAT reconstructs those only for the provinces of the time). The original notes follow.


- ISTAT has published municipal census populations re-expressed on later boundaries (a current-boundary series for 1861-2011, and a documented reconstruction of 1951-2011 at 2011 boundaries). Find machine-readable versions, then chain 2011 boundaries to the reference geography with the crosswalk.
- Before 1982 only census years exist, and there was no census in 1891 or 1941. The year slider must either snap to available years or interpolate, with interpolated years marked. Decide later.
- Census reference dates vary (the first census was the night of 31 December 1861, later ones were mostly in October). Store the exact reference date of every observation instead of assuming 1 January.
- Early censuses also counted present (de facto) population. Every observation must state its concept, and concepts are never mixed silently.
- At current boundaries, 1861 includes territories annexed later. Italy's 1861 population is about 26 million at current boundaries and about 22 million at the boundaries of the time. Label such views clearly.
- Over long windows some provinces grow several-fold, so non-contiguous overlaps get severe. Re-evaluate contiguous or Dorling cartograms for long windows.
- ISTAT also publishes historical boundaries at census dates from 1861 to 1981, in case a "boundaries of the time" view is ever wanted.

### 10.2 Other EU countries (built in 1.3, section 4.5)

What was built: the `europe` scope. Italy stays on ISTAT in its own scope rather than switching scheme by country. NUTS version correspondence tables are not needed, because Eurostat already publishes the whole series on NUTS 2024 (ADR 0022). The original notes follow.

- Add a `nuts` scheme and a Eurostat adapter (`demo_r_pjanaggr3` for NUTS 3, plus the NUTS 2 equivalent), GISCO boundaries, an explicit NUTS version, and Eurostat's correspondence tables between NUTS versions.
- Italy then appears in both schemes. The interface picks the scheme by country, or offers an EU-wide view.
- EU-wide maps switch to an equal-area projection (ETRS89-LAEA, EPSG:3035).

### 10.3 Other ideas

Municipality level. Age structure. Splitting change into natural change and migration (ISTAT demographic balance).

## 11. Out of scope for the PoC

Everything in section 10. No backend server, no database, no user accounts.

## 12. Definition of done (PoC)

- The pipeline runs end to end from a clean checkout with one command and produces all artefacts.
- All tests pass in CI.
- The site is deployed on GitHub Pages with both map types, both levels, both languages, both sliders and the play button.
- The README explains what the map shows, how to run the build, data sources and their licences (check and state them), and known limitations. A stranger can reproduce the build.
- `docs/decisions/` and `docs/STUDY_GUIDE.md` are complete.
