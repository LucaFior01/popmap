# popmap

An interactive, bilingual (English and Italian) map of how the resident population of Italy's regions and provinces changed since 2002.

Pick a base year and a comparison year, then drag the comparison year or press Play. Two views:

- **Choropleth**: each region or province coloured by its change since the base year: as an index (base = 100), a % change, an absolute change or an annualised growth rate, optionally relative to Italy as a whole.
- **Cartogram**: each unit drawn at its true shape in the base year, then inflated or deflated so its area is proportional to its population change. Thin outlines show the true shapes.

Every year is shown on the boundaries of 1 January 2026, so the comparisons are like for like. Municipalities that merged are added together for earlier years, and a municipality that changed province is counted in its current province throughout. Any view can be shared by copying the URL. The about panel lists sources and retrieval dates, and downloads the table on screen as CSV.

The specification is in [SPEC.md](SPEC.md), the design decisions in [docs/decisions/](docs/decisions/), and a suggested reading order of the code in [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md).

## How it works

```
ISTAT bulk files ─┐
ISTAT boundaries ─┼─> pipeline (Python) ─> site/data/*.json ─> static site (TypeScript, D3)
ISTAT SITUAS ─────┘        │
Eurostat (check) ──────────┘
```

The **pipeline** (`src/popmap/`) downloads ISTAT's municipal population files and boundaries, maps every year's municipalities onto the 2026 ones, sums them to provinces, regions and Italy, checks the result (among other things against Eurostat), and writes three small files to `site/data/`. The **site** (`site/`) reads only those files: it never calls ISTAT or Eurostat, whose services are rate-limited.

## Running it

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself) and [Node.js](https://nodejs.org/) 24 or later, the Linux build on Linux and WSL. Node is needed for the site and for mapshaper, which the pipeline uses to simplify the boundaries.

```
uv sync                       # Python and its dependencies
(cd site && npm ci)           # the site's dependencies, and mapshaper for the pipeline

uv run popmap build           # the whole pipeline, about 8 minutes (requests to ISTAT are throttled)
(cd site && npm run dev)      # the site at http://localhost:5173, with live reload
(cd site && npm run build)    # the static site in site/dist/
```

`uv run popmap --help` lists the individual steps (`fetch-population`, `fetch-boundaries`, `build-crosswalk`, `harmonise`, `validate`, `export`). Downloads are cached in `data/raw/` and intermediate tables go in `data/interim/`; neither is committed. If ISTAT refuses a request (HTTP 429), the run stops with a message and leaves the previous data in place: wait a day before retrying, as ISTAT blocks addresses that insist.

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
- `pipeline.yml`: monthly, runs the pipeline. If ISTAT published a new yearly file or revised a population or boundary file, it opens a pull request with the new data. One-time setup: Settings → Actions → General → allow GitHub Actions to create pull requests.

## Data sources and licences

| Source | Used for | Licence |
|---|---|---|
| ISTAT, [population on 1 January](https://demo.istat.it/app/?i=POS) (POSAS, 2019 onward) | population by municipality | CC BY 4.0 |
| ISTAT, [intercensal reconstruction](https://demo.istat.it/app/?i=RIC) (2002–2019) | population by municipality | CC BY 4.0 |
| ISTAT, [administrative boundaries for statistical purposes](https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/), 1 January 2026, generalised | shapes, centroids | CC BY 4.0 |
| ISTAT, [SITUAS](https://situas.istat.it/) and the Sardinian code file | municipal changes since 1991, NUTS codes | CC BY 4.0 |
| Eurostat, [`demo_r_pjanaggr3`](https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table) | validation only | reuse with acknowledgement, Decision 2011/833/EU |

ISTAT's [legal notice](https://www.istat.it/note-legali/) states that, unless otherwise indicated, its content is released under [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/); none of the pages above indicates otherwise. Eurostat's [copyright notice](https://ec.europa.eu/eurostat/web/main/help/copyright-notice) authorises reuse of its statistical data provided the source is acknowledged. Both were checked on 4 December 2026.

The published data are ISTAT's, changed as follows: re-expressed on the 1 January 2026 municipalities, summed to provinces and regions, and boundaries simplified. Source: ISTAT.

## Known limitations

- **Two series, one join.** 2002–2018 come from ISTAT's intercensal reconstruction, 2019 onward from the permanent census. On 2019, the year both cover, they agree exactly for every municipality. The map still warns when a period crosses the join, as the method differs.
- **The latest year is an estimate.** ISTAT's 1 January 2026 figures are provisional and marked as such.
- **Partial transfers of territory are not split.** When part of a municipality moved to another (rare since 2002), its people stay where ISTAT counted them (ADR 0005). Only one such transfer crosses a province boundary: Posada and Budoni, 2011.
- **Eurostat check, one adjustment.** Eurostat counts Montecopiolo and Sassofeltrio in Pesaro e Urbino until 2021, the map in Rimini throughout; the check adjusts for this (ADR 0010).
- **The cartogram is non-contiguous.** Shapes are scaled about their own centre and may overlap or leave gaps (ADR 0012).
- **Sardinia** is not checked province by province against Eurostat, as its 2026 provinces do not match Eurostat's regions; it is checked as a whole.
- Municipalities, census years before 2002 and other countries are not part of this version (SPEC section 10).
