# Architecture decision records

One file per decision, numbered in the order they were taken. Each record has the same sections: context, options considered, choice, consequences. A record is never rewritten after it is accepted; if a decision changes, a new record supersedes it and the old one says so in its status line.

Status values: **Proposed** (written, waiting for the owner's agreement), **Accepted**, **Superseded by NNNN**.

| # | Title | Status |
|---|-------|--------|
| [0001](0001-geography-model.md) | Geography model: reference geography and unit identifiers | Accepted |
| [0002](0002-istat-population-source.md) | ISTAT population: bulk files as primary source, SDMX as cross-check | Accepted |
| [0003](0003-eurostat-validation-source.md) | Eurostat NUTS 3 population as a validation source | Accepted |
| [0004](0004-boundaries-source.md) | ISTAT boundary files | Accepted, amended by 0009 |
| [0005](0005-municipal-crosswalk.md) | Municipal crosswalk: sources and weighting rule | Accepted |
| [0006](0006-table-library.md) | Table library: pandas | Accepted |
| [0007](0007-reconstruction-file-variant.md) | Reconstruction 2002–2019: read the per-municipality file variant | Accepted |
| [0008](0008-sdmx-cross-check.md) | SDMX cross-check: plain httpx; a timeout skips the check | Accepted |
| [0009](0009-boundary-area-tolerance.md) | Boundary layer check: area tolerance 0.2% | Accepted |
| [0010](0010-eurostat-check-boundary-transfers.md) | Eurostat check: transfers between provinces that Eurostat does not back-cast | Accepted |
| [0011](0011-export-files-and-simplification.md) | Site data files and TopoJSON simplification (15%) | Accepted |
| [0012](0012-non-contiguous-cartogram.md) | Cartogram: non-contiguous, scaled about each unit's centroid | Superseded by 0032 |
| [0013](0013-front-end-design.md) | Front end: plain TypeScript and D3, colour scale, "relative to Italy" | Accepted |
| [0014](0014-census-history-source.md) | History before 2002: ISTAT's census series on today's boundaries, kept in the repository | Accepted, extended by 0016 |
| [0015](0015-census-dates-and-slider.md) | Census years on the map: exact dates, a snapping slider, no interpolation | Accepted, amended by 0016 |
| [0016](0016-yearly-reconstructions-1982-2001.md) | Yearly figures 1982–2001 from ISTAT's intercensal reconstructions | Accepted |
| 0017–0019 | Reserved for the history work (before 2002) | |
| [0020](0020-scopes.md) | Scopes: World, Europe and Italy as separate maps | Proposed |
| [0021](0021-world-scope-un-wpp.md) | World scope: UN World Population Prospects and Natural Earth shapes | Proposed |
| [0022](0022-europe-scope-eurostat-nuts.md) | Europe scope: Eurostat NUTS 2024, from 2014 | Proposed |
| [0023](0023-equal-area-projections.md) | Projections: an equal-area projection per scope | Proposed |
| [0024](0024-compact-population-file.md) | Population file, format 2: one array of values per unit | Proposed |
| [0025](0025-colour-domain-outliers.md) | Colour domain: let a few outliers take the end colour | Proposed |
| [0026](0026-zoom-between-scopes.md) | One zoomable map that hands over between World, Europe and Italy | Superseded by 0029 |
| [0027](0027-colour-domain-one-side-of-base.md) | Colour domain: only the comparison years on the slider's side of the base year | Accepted |
| [0028](0028-contiguous-population-cartogram.md) | A contiguous population cartogram, precomputed per year | Accepted |
| [0029](0029-one-continuous-map.md) | One continuous map: detail layers that fade in, on an adaptive projection | Accepted |
| [0030](0030-colour-by-growth-rate-asymmetric-scale.md) | Colour: annualised growth rate by default, a lopsided diverging scale, one scale for every layer | Accepted |
| [0031](0031-visual-design-themes-embedding.md) | Visual design: full-bleed map, type pairing, light/dark/system themes, embed mode | Accepted |
| [0032](0032-remove-change-cartogram.md) | Remove the non-contiguous change cartogram | Accepted |
| [0033](0033-cartogram-opens-on-world.md) | The population cartogram opens on the world, and falls back to a wider place | Accepted |
| [0034](0034-honest-concepts-and-notes.md) | Say what each source counts: the UN's figures are not resident population, and the 2019 note | Accepted |
| [0035](0035-mark-series-breaks-on-the-map.md) | Mark series breaks on the map with dots, and treat ISTAT's large census corrections as breaks | Accepted |
| [0036](0036-leave-out-census-corrections.md) | Italy: an option to leave ISTAT's census and registry corrections out of the change | Accepted |
| [0037](0037-period-timeline-and-stories.md) | One period timeline, and stories that jump to a period and place | Accepted |
| [0038](0038-square-root-colour-ramp.md) | Colour: a square-root ramp on each side of the scale | Accepted |
| [0039](0039-population-density.md) | Population density as a measure, on a log scale, with measured areas | Accepted |
| [0040](0040-relative-to-the-place-in-focus.md) | "Relative to" compares with the place in focus: the world, the EU or Italy | Accepted |

All facts about external sources in these records were checked against the live sources on 3 December 2026. The raw responses were kept outside the repository; the queries are given in full so they can be re-run.
