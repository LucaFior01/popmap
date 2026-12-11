# popmap

An interactive, bilingual (English and Italian) map of how population changed: one map of the world that gains detail as you zoom in, from three sources:

- **World**: every country, 1950 to today, from the UN's World Population Prospects.
- **Europe**: NUTS 2 and NUTS 3 regions, 2014 to the latest year, from Eurostat, fading in as you zoom into Europe.
- **Italy**: regions and provinces, from the 1951 census to today, from ISTAT: every ten years to 1981, then every year, fading in as you zoom into Italy.

Pick a base year and a comparison year on the slider, then drag or press Play. Two views:

- **Map**: each place coloured by its change since the base year, by default as an average growth rate per year (also as a % change or an index, optionally relative to the world), on a scale whose two sides each reach their own extreme.
- **Population**: a contiguous cartogram where each area is the population in the comparison year, for the world, Europe or Italy.

There is a light, a dark and a system theme, and the map can be embedded in another page (below).

Every year is shown on today's boundaries, so the comparisons are like for like. For Italy, the boundaries of 1 January 2026: municipalities that merged are added together for earlier years, and a municipality that changed province is counted in its current province throughout. For Europe, the NUTS 2024 regions, onto which Eurostat expresses its whole series. For the world, today's countries, onto which the UN expresses its whole series (Germany before 1990 is both German states). Any view can be shared by copying the URL. The about panel lists sources and retrieval dates, and downloads the table on screen as CSV.

The specification is in [SPEC.md](SPEC.md), the design decisions in [docs/decisions/](docs/decisions/), and a suggested reading order of the code in [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md).

## How it works

```
ISTAT files, Eurostat (check) ──> Italy adapter  ─┐
Eurostat, GISCO ─────────────────> Europe adapter ─┼─> harmonise, validate, export ─> site/data/<map>/ ─> static site
UN WPP, Natural Earth ───────────> World adapter  ─┘      (Python)                                  (TypeScript, D3)
```

The **pipeline** (`src/popmap/`) has one adapter per map (ADR 0020). The Italy adapter downloads ISTAT's municipal population files and boundaries and maps every year's municipalities onto the 2026 ones; the Europe and World adapters read Eurostat's and the UN's series, which are already on today's boundaries. A shared core sums the units up their hierarchy, the checks run (against Eurostat for Italy and Europe, against the UN's world total for the world), and each map gets a small set of files in `site/data/<map>/`. The **site** (`site/`) shows the three as layers of one map that gains detail as you zoom (ADR 0029). It reads only those files, the world's first and Europe's and Italy's straight after, and never calls ISTAT, Eurostat or the UN.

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

`uv run popmap --help` lists the individual steps of the Italy map (`fetch-population`, `fetch-boundaries`, `build-crosswalk`, `harmonise`, `validate`, `export`). `uv run popmap areas` measures every unit's area for the density measure; rerun it only when the boundaries change (ADR 0039). Downloads are cached in `data/raw/` and intermediate tables go in `data/interim/`; neither is committed. The figures before 2002 are the exception: `uv run popmap fetch-census` and `uv run popmap fetch-intercensal` download them once into `data/census/` and `data/intercensal/`, which are committed, and the build reads them from there (ADRs 0014, 0016). If ISTAT refuses a request (HTTP 429), the run stops with a message and leaves the previous data in place: wait a day before retrying, as ISTAT blocks addresses that insist.

Checks:

```
uv run pytest                 # Python tests (offline; `-m network` adds the ones that call ISTAT)
uv run ruff check . && uv run mypy
(cd site && npm test && npm run typecheck)
```

### Embedding

The map sizes itself to whatever box it is given. To show it inside another page, such as a portfolio, use an iframe with `embed=1`, which hides the headline (the host page has its own) and lets one finger scroll the host page on a phone:

```html
<iframe src="https://lucafior01.github.io/popmap/?embed=1" title="Population change map"
        style="width: 100%; height: 80vh; border: 0; border-radius: 12px" loading="lazy"></iframe>
```

Any view can be embedded: copy the address bar (years, measure, map type and view are all in it) and add `&embed=1`. The theme follows the viewer's system unless they pick one.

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
| ISTAT, resident population at the censuses 1951–2001 on today's boundaries ([SDMX `DF_DCSS_POPRES_SERIES_TV_1`](https://esploradati.istat.it/databrowser/)) | population by municipality 1951–1981, and a check of the joins | CC BY 4.0 |
| ISTAT, [intercensal reconstruction 1982–1991](https://demo.istat.it/tavole/?t=ricostruzione82) and 1992–2001 ([SDMX `164_305_DF_DCIS_RICPOPRES2001_23`](https://esploradati.istat.it/databrowser/)) | population by municipality 1982–2001 | CC BY 4.0 |
| ISTAT, [administrative boundaries for statistical purposes](https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/), 1 January 2026, generalised | shapes, centroids | CC BY 4.0 |
| ISTAT, [SITUAS](https://situas.istat.it/) and the Sardinian code file | municipal changes since 1991, NUTS codes | CC BY 4.0 |
| Eurostat, [`demo_r_pjanaggr3`](https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table) | Europe: population by NUTS 3 region; Italy: validation | reuse with acknowledgement, Decision 2011/833/EU |
| Eurostat GISCO, [NUTS 2024 boundaries](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics), 1:20 million | Europe: shapes, centroids | © EuroGeographics for the administrative boundaries, reuse with acknowledgement |
| UN DESA, [World Population Prospects 2024](https://population.un.org/wpp/) and its January 2026 update | World: population by country | CC BY 3.0 IGO |
| [Natural Earth](https://www.naturalearthdata.com/), admin-0 countries, 1:50 million | World: shapes, centroids | public domain |

ISTAT's [legal notice](https://www.istat.it/note-legali/) states that, unless otherwise indicated, its content is released under [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/); none of the pages above indicates otherwise. Eurostat's [copyright notice](https://ec.europa.eu/eurostat/web/main/help/copyright-notice) authorises reuse of its statistical data provided the source is acknowledged. Both were checked on 4 December 2026. The UN's World Population Prospects are released under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/), and Natural Earth's data are in the public domain ([terms of use](https://www.naturalearthdata.com/about/terms-of-use/)), checked on 10 December 2026.

The published data are ISTAT's, changed as follows: re-expressed on the 1 January 2026 municipalities, summed to provinces and regions, and boundaries simplified. Source: ISTAT.

## Known limitations

- **Census years before 1982.** 1951–1981 are census counts on census day (October or November), every ten years, with no figures in between; from 1982 the figures are for 1 January. Growth rates use the exact time between dates. The map warns when a period crosses 1981/1982 (ADRs 0015, 0016). Censuses before 1951 are not included: they exist only as scanned volumes.
- **Two reconstructions in 1982–2001.** ISTAT rebuilt each decade between censuses separately. The 1982–1991 one does not quite meet the 1991 census in a few provinces (Lodi 3% below, Crotone 2% above), so 1991 to 1992 jumps there, and the map warns when a period crosses it (ADR 0016).
- **Two series, one join.** 2002–2018 come from ISTAT's intercensal reconstruction, 2019 onward from the permanent census. On 2019, the year both cover, they agree exactly for every municipality. The map still warns when a period crosses the join, as the method differs: the reconstruction spreads the 2011 census correction smoothly, while from 2019 each year includes that year's census and registry corrections in full (ADR 0034).
- **Statistical adjustments from 2019.** Each year's change in Italy includes the people added or removed by that year's census count and registry clean-ups; in 2020 they were −1% in Campania and +3.2% in Prato. Places where they reach 1% in a year are dotted on the map (ADR 0035), and an option leaves them out of Italy's change (ADR 0036). Earlier years cannot be split this way.
- **Breaks in Eurostat's series.** Eurostat does not carry census revisions back: North Macedonia drops 11% in 2022, Poland 2.3% in 2021, Germany about 1.4 million in 2023. These regions are dotted on the map for periods that span the break, and their colour includes it (ADR 0035).
- **Different sources at different zooms.** Countries come from the UN's model, which prefers counts of people present over residents; regions come from Eurostat or ISTAT. A country's colour can change when its regions fade in (Portugal 2019–2025: +0.15% a year in the UN's figures, +1.6% in Eurostat's). Cyprus differs most, because the UN includes the north (ADR 0034).
- **The latest year is an estimate.** ISTAT's 1 January 2026 figures are provisional and marked as such.
- **Partial transfers of territory are not split.** When part of a municipality moved to another (rare since 2002), its people stay where ISTAT counted them (ADR 0005). Only one such transfer crosses a province boundary: Posada and Budoni, 2011.
- **Eurostat check, one adjustment.** Eurostat counts Montecopiolo and Sassofeltrio in Pesaro e Urbino until 2021, the map in Rimini throughout; the check adjusts for this (ADR 0010).
- **The cartogram shows population, not change.** "Population" is contiguous, Worldmapper-style: area is population in the comparison year, precomputed for every year (ADR 0028); change is in the colours and in how far each shape spills over the base year's dashed outline. The earlier non-contiguous cartogram sized by change was removed (ADR 0032). In the cartogram, very small units (Singapore, Malta, some German city districts) cannot grow to their full size on the grid, Europe's overseas regions are left out, and it shows one of World, Europe and Italy at a time rather than zooming between them.
- **Detail depends on the period.** Europe's regions exist only for 2014–2025 and Italy's for the censuses from 1951 and every year from 1982; for other periods the map stays at country level there, and says so (ADR 0029).
- **The two sides of the colour scale differ.** Each side reaches its own extreme (ADR 0030), so the same depth of orange and of purple can mean different amounts. The legend is drawn to scale and the card gives the number.
- **Sardinia** is not checked province by province against Eurostat, as its 2026 provinces do not match Eurostat's regions; it is checked as a whole.
- **Europe starts in 2014.** Before that, Germany, France, the Netherlands, Poland and others have no NUTS 3 figures. A few later gaps (Serbia before 2017, Norway's regions in 2021, Albania in 2024) show the country's UN figure instead. Bosnia and Herzegovina, Ukraine and Kosovo have no figures and are not drawn (ADR 0022).
- **The world's latest years are projections.** The UN's estimates end in 2023; 1 January 2024 onward is its medium projection, and is marked as such.
- **Some UN areas are drawn inside another country.** Natural Earth draws Réunion, Guadeloupe, Martinique, French Guiana and Mayotte as part of France, and Bonaire, Sint Eustatius and Saba as part of the Netherlands, so their people are counted there. Gibraltar and Tokelau have no shape and are not drawn. `src/popmap/world/map_units.csv` lists every such case.
- **No subnational figures outside Europe.** No official source gives yearly population by region for the whole world (ADR 0020).
- Municipalities, censuses before 1951 and yearly figures before 1982 are not part of this version (SPEC section 10).
