# 0022. Europe scope: Eurostat NUTS 2024, from 2014

Status: Proposed (10 December 2026).

## Context

SPEC section 10.2 planned the EU extension with Eurostat's `demo_r_pjanaggr3` and GISCO's NUTS boundaries. Facts checked on 10 December 2026:

- One request, `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_r_pjanaggr3?format=JSON&lang=EN&sex=T&age=TOTAL&unit=NR`, returns population on 1 January for every NUTS unit at every level (countries, NUTS 1, 2, 3), 1990–2025, as JSON-stat (1 MB, updated 19 November 2026). Values are already expressed on the current NUTS version (2024).
- GISCO's NUTS 2024 boundaries at 1:20 million (`NUTS_RG_20M_2024_3035.gpkg`, 1.5 MB), listed in `https://gisco-services.ec.europa.eu/distribution/v2/nuts/nuts-2024-files.json`, cover 39 countries: the EU, EFTA, candidate countries, Kosovo and Ukraine. 1,345 NUTS 3 regions, 299 NUTS 2.
- Coverage of those 1,345 NUTS 3 regions by year: about 330 before 2000, 1,000–1,200 in 2000–2012 (Germany, France, the Netherlands, Poland, Portugal, Finland and Latvia start in 2014), 842 in 2013, 1,313 from 2014, 1,338 from 2017 (Serbia).
- No data at all for Bosnia and Herzegovina, Ukraine and Kosovo. Single gaps after 2014: Norway's 9 new regions in 2021, Albania in 2024.
- Status flags on values: `e` (estimated), `p` (provisional), `b` (break in series).
- Licence: reuse authorised with acknowledgement (Commission Decision 2011/833/EU). GISCO boundaries: © EuroGeographics for the administrative boundaries, with the same attribution rule.

## Options considered

1. **Every year from 1990**, with most of the map grey before 2014.
2. **From 2014**, the first year with nearly every region, with the few gaps shown as "no data".
3. **From 2014, filling gaps by interpolation.** Fewer grey patches, but figures Eurostat did not publish.

## Choice

Option 2.

- Levels: `nuts3` (finest), `nuts2`, `country`. NUTS 1 is skipped: it adds little between NUTS 2 and the country. A NUTS 3 region's parent is the NUTS 2 region whose code it starts with.
- Units: every NUTS 2024 region in GISCO's file of a country with any data. Bosnia and Herzegovina, Ukraine and Kosovo are left out and listed in the manifest.
- Only NUTS 3 figures are read as observations; NUTS 2 and country figures are their sums. A parent whose children are not all present in a year has no figure that year: a sum of some children would look like a fall in population. Eurostat's own NUTS 2 and country figures are used to validate the sums (within 0.1%, the tolerance of ADR 0003).
- A unit-year with no figure is drawn grey and the tooltip says "no data". Units without a figure in either year are left out of the total for "relative to" and of the colour domain.
- Eurostat's `e` and `p` become the flag `estimate`; `b` becomes `break`, and the tooltip warns when a break lies between the two years.
- Areas and centroids are computed in ETRS89-LAEA (EPSG:3035), GISCO's own projection (ADR 0023).

## Consequences

- The Europe scope covers 2014–2025, shorter than the World and Italy scopes.
- When Eurostat moves to NUTS 2027, the reference version changes and the unit ids with it, as for ISTAT (ADR 0001).
- Italy appears in this scope with its NUTS 2024 regions, so Sardinia has its 5 pre-2026 units, as Eurostat publishes them.
