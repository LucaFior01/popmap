# popmap

An interactive, bilingual (English and Italian) map of how population changed, in three maps:

- **World**: every country, 1950 to today, from the UN's World Population Prospects.
- **Europe**: countries and NUTS 2 and NUTS 3 regions, 2014 to the latest year, from Eurostat.
- **Italy**: regions and provinces, from the 1951 census to today, from ISTAT: every ten years to 2001, then every year.

Pick a map, a base year and a comparison year, then drag the comparison year or press Play. Two views:

- **Choropleth**: each region or province coloured by its change since the base year: as an index (base = 100), a % change, an absolute change or an annualised growth rate, optionally relative to the whole map (Italy, the regions of Europe shown, or the world).
- **Cartogram**: each unit drawn at its true shape in the base year, then inflated or deflated so its area is proportional to its population change. Thin outlines show the true shapes.

Every year is shown on today's boundaries, so the comparisons are like for like. For Italy, the boundaries of 1 January 2026: municipalities that merged are added together for earlier years, and a municipality that changed province is counted in its current province throughout. For Europe, the NUTS 2024 regions, onto which Eurostat expresses its whole series. For the world, today's countries, onto which the UN expresses its whole series (Germany before 1990 is both German states). Any view can be shared by copying the URL. The about panel lists sources and retrieval dates, and downloads the table on screen as CSV.

The specification is in [SPEC.md](SPEC.md), the design decisions in [docs/decisions/](docs/decisions/), and a suggested reading order of the code in [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md).

## How it works

```
ISTAT files, Eurostat (check) ──> Italy adapter  ─┐
Eurostat, GISCO ─────────────────> Europe adapter ─┼─> harmonise, validate, export ─> site/data/<map>/ ─> static site
UN WPP, Natural Earth ───────────> World adapter  ─┘      (Python)                                  (TypeScript, D3)
```

The **pipeline** (`src/popmap/`) has one adapter per map (ADR 0020). The Italy adapter downloads ISTAT's municipal population files and boundaries and maps every year's municipalities onto the 2026 ones; the Europe and World adapters read Eurostat's and the UN's series, which are already on today's boundaries. A shared core sums the units up their hierarchy, the checks run (against Eurostat for Italy and Europe, against the UN's world total for the world), and each map gets a small set of files in `site/data/<map>/`. The **site** (`site/`) reads only those files, and only for the map on screen: it never calls ISTAT, Eurostat or the UN.

## Running it

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself) and [Node.js](https://nodejs.org/) 24 or later, the Linux build on Linux and WSL. Node is needed for the site and for mapshaper, which the pipeline uses to simplify the boundaries.

```
uv sync                       # Python and its dependencies
(cd site && npm ci)           # the site's dependencies, and mapshaper for the pipeline

uv run popmap build           # every map, about 10 minutes (requests to ISTAT are throttled)
uv run popmap build --scope world   # one map: world and europe take under a minute each
(cd site && npm run dev)      # the site at http://localhost:5173, with live reload
(cd site && npm run build)    # the static site in site/dist/
```

`uv run popmap --help` lists the individual steps of the Italy map (`fetch-population`, `fetch-boundaries`, `build-crosswalk`, `harmonise`, `validate`, `export`). Downloads are cached in `data/raw/` and intermediate tables go in `data/interim/`; neither is committed. The census figures for 1951–2001 are the exception: `uv run popmap fetch-census` downloads them once into `data/census/`, which is committed, and the build reads them from there (ADR 0014). If ISTAT refuses a request (HTTP 429), the run stops with a message and leaves the previous data in place: wait a day before retrying, as ISTAT blocks addresses that insist.

Checks:

```
uv run pytest                 # Python tests (offline; `-m network` adds the ones that call ISTAT)
uv run ruff check . && uv run mypy
(cd site && npm test && npm run typecheck)
```

### Publishing

Three GitHub Actions workflows in `.github/workflows/`:

- `ci.yml`: lint, type checks and tests on every push.
- `pages.yml`: builds the site from the committed `site/data/` and publishes it on GitHub Pages on every push to `main`. One-time setup: Settings → Pages → Source: GitHub Actions.
- `pipeline.yml`: monthly, runs the pipeline for every map. If ISTAT, Eurostat, the UN, GISCO or Natural Earth published a new or revised population or boundary file, it opens a pull request with the new data. One-time setup: Settings → Actions → General → allow GitHub Actions to create pull requests.

## Data sources and licences

| Source | Used for | Licence |
|---|---|---|
| ISTAT, [population on 1 January](https://demo.istat.it/app/?i=POS) (POSAS, 2019 onward) | population by municipality | CC BY 4.0 |
| ISTAT, [intercensal reconstruction](https://demo.istat.it/app/?i=RIC) (2002–2019) | population by municipality | CC BY 4.0 |
| ISTAT, resident population at the censuses 1951–2001 on today's boundaries ([SDMX `DF_DCSS_POPRES_SERIES_TV_1`](https://esploradati.istat.it/databrowser/)) | population by municipality before 2002 | CC BY 4.0 |
| ISTAT, [administrative boundaries for statistical purposes](https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/), 1 January 2026, generalised | shapes, centroids | CC BY 4.0 |
| ISTAT, [SITUAS](https://situas.istat.it/) and the Sardinian code file | municipal changes since 1991, NUTS codes | CC BY 4.0 |
| Eurostat, [`demo_r_pjanaggr3`](https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table) | Europe: population by NUTS 3 region; Italy: validation | reuse with acknowledgement, Decision 2011/833/EU |
| Eurostat GISCO, [NUTS 2024 boundaries](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics), 1:20 million | Europe: shapes, centroids | © EuroGeographics for the administrative boundaries, reuse with acknowledgement |
| UN DESA, [World Population Prospects 2024](https://population.un.org/wpp/) and its January 2026 update | World: population by country | CC BY 3.0 IGO |
| [Natural Earth](https://www.naturalearthdata.com/), admin-0 countries, 1:50 million | World: shapes, centroids | public domain |

ISTAT's [legal notice](https://www.istat.it/note-legali/) states that, unless otherwise indicated, its content is released under [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/); none of the pages above indicates otherwise. Eurostat's [copyright notice](https://ec.europa.eu/eurostat/web/main/help/copyright-notice) authorises reuse of its statistical data provided the source is acknowledged. Both were checked on 4 December 2026. The UN's World Population Prospects are released under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/), and Natural Earth's data are in the public domain ([terms of use](https://www.naturalearthdata.com/about/terms-of-use/)), checked on 10 December 2026.

The published data are ISTAT's, changed as follows: re-expressed on the 1 January 2026 municipalities, summed to provinces and regions, and boundaries simplified. Source: ISTAT.

## Known limitations

- **Census years before 2002.** 1951–2001 are census counts on census day (October or November), every ten years, with no figures in between; from 2002 the figures are for 1 January. Growth rates use the exact time between dates. The map warns when a period crosses 2001/2002 (ADR 0015). Censuses before 1951 are not included: they exist only as scanned volumes.
- **Two series, one join.** 2002–2018 come from ISTAT's intercensal reconstruction, 2019 onward from the permanent census. On 2019, the year both cover, they agree exactly for every municipality. The map still warns when a period crosses the join, as the method differs.
- **The latest year is an estimate.** ISTAT's 1 January 2026 figures are provisional and marked as such.
- **Partial transfers of territory are not split.** When part of a municipality moved to another (rare since 2002), its people stay where ISTAT counted them (ADR 0005). Only one such transfer crosses a province boundary: Posada and Budoni, 2011.
- **Eurostat check, one adjustment.** Eurostat counts Montecopiolo and Sassofeltrio in Pesaro e Urbino until 2021, the map in Rimini throughout; the check adjusts for this (ADR 0010).
- **Two cartograms.** "Cartogram (change)" is non-contiguous: shapes are scaled about their own centre by their change and may overlap or leave gaps (ADR 0012). "Cartogram (population)" is contiguous, Worldmapper-style: area is population in the comparison year, precomputed for every year (ADR 0028). In it, very small units (Singapore, Malta, some German city districts) cannot grow to their full size on the grid, Europe's overseas regions are left out, and zooming does not switch between World, Europe and Italy.
- **Sardinia** is not checked province by province against Eurostat, as its 2026 provinces do not match Eurostat's regions; it is checked as a whole.
- **Europe starts in 2014.** Before that, Germany, France, the Netherlands, Poland and others have no NUTS 3 figures. A few later gaps (Serbia before 2017, Norway's regions in 2021, Albania in 2024) are drawn grey. Bosnia and Herzegovina, Ukraine and Kosovo have no figures and are not drawn (ADR 0022).
- **The world's latest years are projections.** The UN's estimates end in 2023; 1 January 2024 onward is its medium projection, and is marked as such.
- **Some UN areas are drawn inside another country.** Natural Earth draws Réunion, Guadeloupe, Martinique, French Guiana and Mayotte as part of France, and Bonaire, Sint Eustatius and Saba as part of the Netherlands, so their people are counted there. Gibraltar and Tokelau have no shape and are not drawn. `src/popmap/world/map_units.csv` lists every such case.
- **No subnational figures outside Europe.** No official source gives yearly population by region for the whole world (ADR 0020).
- Municipalities, censuses before 1951 and yearly figures before 2002 are not part of this version (SPEC section 10).
