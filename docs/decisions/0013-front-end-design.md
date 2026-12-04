# 0013. Front end: plain TypeScript and D3, colour scale, "relative to Italy"

Status: Accepted (4 December 2026). The owner accepted it together with every proposal made while completing the PoC.

## Context

SPEC section 8 describes the interface, and section 3 the tooling: Vite, strict TypeScript, D3 and `topojson-client`, no UI framework unless an ADR justifies one. A few choices are left open: the colour scheme, the map projection, what "relative to Italy" means for measures other than the index, and how the state is written in the URL.

## Choices

**No UI framework.** The page has one map, one legend, one tooltip and a short form. Plain DOM code in small modules (`main.ts` wires them) is easier for the owner to read than a framework's component model, and every redraw goes through one `render` function. The fixed HTML lives in `index.html`; strings are set from `site/i18n/*.json` through `data-i18n` attributes.

**Colour.** ColorBrewer's purple–orange diverging scheme (`d3-scale-chromatic`), which ColorBrewer marks as colour-blind safe: orange for decline, purple for growth, near-white for no change. The domain is symmetric about "no change" and, for a given base year, fixed while the comparison year moves: it spans the largest deviation over every comparison year at the current level and measure. The classed scale uses 9 equal classes, an odd number so the middle class straddles "no change". Missing values (the annualised rate when t = b) are grey.

**Projection.** Transverse Mercator centred on 12.5° E, fitted to the shapes. Close to UTM zone 32N, where the pipeline measures areas, so shapes look as ISTAT draws them.

**"Relative to Italy".** SPEC defines the relative index (unit index / national index × 100). The toggle applies one adjustment that gives every measure a consistent meaning: P_t is divided by Italy's growth factor before the measure is computed. The index becomes exactly the relative index; the % change is the relative index − 100; the absolute change is the number of people above or below what Italy's growth would have given the unit; the annualised rate is (1 + unit rate) / (1 + Italy's rate) − 1. The tooltip always shows the plain values too, and the relative index when the toggle is on.

**URL state.** Short query parameters: `b`, `t` (years), `level` (`region`, `province`), `map` (`choropleth`, `cartogram`), `metric` (`index`, `percent`, `absolute`, `rate`), `rel` (`0`, `1`), `scale` (`continuous`, `classed`), `lang` (`en`, `it`). Missing or invalid values fall back to the defaults, so an old link still opens. Default view: provinces, % change, from the first year to the latest; the language follows the browser.

**English names.** Regions with a common English name use it in EN mode (`site/i18n/region-names.en.json`: Piedmont, Aosta Valley, Lombardy, Trentino-South Tyrol, Tuscany, Apulia, Sicily, Sardinia). Others, and all provinces, keep ISTAT's official names, including bilingual forms such as Bolzano/Bozen.

**CSV.** One row per unit on screen, with both populations and every measure, numbers with a dot as decimal separator in both languages so any tool reads them; only the column labels for name and code are translated.

## Consequences

- Adding a measure means a case in `metrics.ts` and `metrics.py`, a line in the shared fixtures, and a string in each language file.
- The Vitest suite covers the metrics against the Python fixtures, the cartogram's area property, URL round trips and the language files; the DOM wiring is checked by hand in a browser.
