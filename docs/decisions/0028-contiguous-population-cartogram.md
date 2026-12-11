# 0028. A contiguous population cartogram, precomputed per year

Status: Accepted (11 December 2026). The owner chose what the sizes mean (option A below) on 10 December 2026 and accepted the rest in review of the pull request.

## Context

The owner finds the non-contiguous cartogram (ADR 0012) hard to read and pointed to Worldmapper's gridded population map (https://worldmapper.org/maps/grid-population-2020/) as the look they want: every place keeps its neighbours, and its area is its population. SPEC section 8.3 lists a contiguous cartogram as a stretch goal, "precomputed in the pipeline for a limited set of year pairs", as a second map type next to the existing one.

Two facts decide the design:

- Contiguous cartograms are computed by iterating on a grid. The fastest method, Gastner, Seguy and More (2018), takes about 4 seconds for Italy's 110 provinces here: far too slow for every frame of a slider drag, so the maps must be precomputed.
- Both years are free choices. Italy has 31 years (6 censuses and 2002–2026), the world 77, Europe 12. A map per ordered pair would be 930 maps for Italy's provinces alone (ADR 0012, option 3).

## Options considered

What the area of a unit means:

- **A. Population in the comparison year** (as Worldmapper). One map per year; any pair of years is two of them. The base year sets the colour (change since the base, as on the choropleth) and a ghost outline (the base year's own cartogram), so growth shows as a unit outgrowing its ghost.
- **B. Change since the base year**, as ADR 0012: area = true area × P_t / P_b. Contiguously this needs one map per pair, so the base year would have to be fixed per scope, and the slider for it disabled. Over 2002–2026 Italian provinces change by at most about 20%, so the map would differ little from the true one.

How to go from one year to the next:

- **Precompute every year, morph in the browser.** Every year's map moves the same points, so the browser can slide each point in a straight line from one year's position to the next. Between two precomputed years the in-between shapes are not exact cartograms, but nothing is shown there except during the half-second animation.
- **Precompute a few years, interpolate the rest.** Smaller files, but the years in between would be approximations shown as if exact.

## Choice

Option A, every year precomputed, morphed in the browser.

**Pipeline** (`src/popmap/cartogram/`, `popmap cartograms`, also the last step of `popmap build` for each scope):

- Reads only the published files of a scope (`population.json`, `<level>.topo.json`), so it needs no download and can be re-run alone.
- Works on the TopoJSON arcs, so a border shared by two units is moved once and no gap can open between them.
- Projects the arcs into the scope's equal-area system (ADR 0023), puts the map on a grid of 512 cells along its longer side (1,024 for Europe's NUTS 3 regions, which include small city regions such as Munich), with sea around it taking 40% of each side.
- Drops detail smaller than a quarter of a cell, then adds points so no segment is longer than two cells, so long straight borders can bend.
- Spreads each unit's population over its area, gives the sea (and any unit without a figure that year) the mean density, and land with no residents 1% of it.
- Runs the flow up to six times, each on the previous result with a sharper blur, and stops early once the median unit is within 2% of its target area. The file records, per year, the median error and the share of units within 10%.
- Each year starts from the true map, so a year's result does not depend on the others.
- Writes `site/data/<scope>/cartogram-<level>.json`: the units as TopoJSON geometries, then each year's arcs quantized to a tenth of a cell.
- Europe leaves out units whose centroid lies outside 25° W–46° E, 33° N–72° N: the Canaries, Azores, Madeira, the French overseas regions and Svalbard. They are outside the Europe frame already (ADR 0023), and including them would stretch the grid across the Atlantic. The file lists them.

**Browser:**

- A third map type, "Population cartogram", next to the choropleth and the existing cartogram, which stays.
- The shapes are the comparison year's cartogram; the ghost outlines are the base year's. The fill is the choropleth colour of the chosen measure, so colour says how much a unit changed and area says how many people live there.
- The file of a level is downloaded the first time this map type is shown for it.
- Moving the comparison year morphs the shapes; dragging the base year moves only the ghosts and the colours.
- **Zoom and pan** work as on the other maps. **The hand-over between World, Europe and Italy is off** in this map type (ADR 0026): Europe and Italy are no longer where their longitude and latitude say, and the next map would open at a place that does not match. The scope control still changes map.

## Consequences

- One new Python dependency, `scipy`, for the cosine transform and interpolation (and `scipy-stubs` for type checks).
- Size, as written on 10 December 2026 (compressed, as GitHub Pages serves it, in brackets): Italy's provinces 1.2 MB (0.34 MB) for 31 years, regions 0.6 MB (0.14 MB); the world 3.8 MB (1.1 MB) for 77 years; Europe's NUTS 3 2.2 MB (0.64 MB), NUTS 2 0.6 MB, countries 0.1 MB. Nothing of it is loaded until the map type is picked, and then only the level shown, so the first load is unchanged (SPEC section 8.7).
- `popmap cartograms` took 16 minutes for all three scopes on the development machine; `popmap build` takes that much longer, and the monthly workflow's time limit goes from 60 to 90 minutes.
- Quality, measured the same day: the median unit is within 0.5% of its target area for Italy's provinces, 1–2% for Europe and about 4% for the world. Weighted by population, 98% of the world's people and 94% of Europe's (NUTS 3) live in units within 10% of their target. The misses are small units that the grid cannot draw at their full size: island states such as Singapore, Malta or the Maldives stay dots, and German city districts (Munich inside its surrounding district) stay smaller than they should. Each file records the median error and the share of units within 10% for every year.
- Each year's map is computed on its own, so a unit that barely changed can still wobble slightly between years. Starting each year from the previous one would remove the wobble but make results depend on the order of computation.

Amended on 11 December 2026, at the owner's request: the dashed base-year outlines are removed. Over a full map they made the colours hard to read; the colour already says how much each place changed.
