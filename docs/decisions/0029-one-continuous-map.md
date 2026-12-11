# 0029. One continuous map: detail layers that fade in, on an adaptive projection

Status: Accepted (11 December 2026). The owner accepted it in review of the pull request. The owner chose this direction in discussion on 11 December 2026, over polishing the hand-over of ADR 0026. Supersedes ADR 0026; amends ADRs 0020 and 0023.

## Context

ADR 0026 joined the World, Europe and Italy maps by zoom: past a threshold the page switched to the next map. The owner found it jumpy. Rendering the site showed five reasons, only one of them geometric. At the switch from World to Europe (on 1950–2026, % change):

- the colour scale changed meaning, from ±1,049% to ±34%;
- the years jumped from 1950–2026 to 2014–2025;
- the map's frame changed height, from 340 to 600 units, moving the legend down the page;
- notes appeared above the map, pushing it down;
- the projection changed, from Equal Earth to Lambert azimuthal, and every shape was replaced at once.

The owner asked for "a single map that dynamically updates its geographic resolution", or three maps overlaid seamlessly. These are the same thing once the maps share one coordinate system.

## Options considered

1. **Keep separate maps and polish the hand-over**: fixed frame, shared colour scale, a longer crossfade. Cheap, but still a switch.
2. **One map, one projection for everything** (Equal Earth). Simplest, but Italy is visibly sheared at 42° N (ADR 0023, option 3).
3. **One map whose projection adapts to the zoom**, with the three datasets drawn as stacked layers and the detailed ones faded in by zoom. This is the idea of adaptive composite map projections (Jenny 2012, "Adaptive composite map projections", IEEE TVCG 18(12)): a world projection at small scales that turns into a projection suited to the area in view as you zoom in.

## Choice

Option 3.

**Projection.** One d3 projection whose raw function blends Equal Earth (weight 1 − w) with Lambert azimuthal equal-area (weight w), both rotated so that the centre of the view is at the projection's centre. Equal Earth is rotated in longitude only, so the world map stays upright; the latitude rotation grows with w. w goes smoothly from 0 to 1 as the zoom goes from 1.4 to 3.6 times the full-world scale. At the full world the map is exactly Equal Earth (ADR 0023). From a continent inwards it is exactly a Lambert azimuthal equal-area centred on what you are looking at: equal-area, and for Italy almost indistinguishable from the transverse Mercator used before. In between the map is a blend of two equal-area projections, which is close to equal-area but not exactly; nothing is measured on it. Zooming keeps the point under the pointer still. This needs the projection's inverse, which the blend does not have in closed form, so it is found by Newton's method on the forward projection (a few steps, to a tenth of a pixel).

**Layers.** Each dataset level is a layer with a tier:

| Tier | Layers | Fades in between |
|---|---|---|
| 0 | world countries | always shown |
| 1 | Europe NUTS 2, Italy regions | 380 and 560 pixels per radian |
| 2 | Europe NUTS 3, Italy provinces | 1,300 and 1,900 pixels per radian |

The thresholds are in screen pixels per radian, not in multiples of the full-world zoom, so a unit appears when it is big enough to see on that screen: on a phone NUTS 2 regions appear later than on a laptop. A higher tier is drawn over the lower ones, Italy over Europe within a tier, and Europe's Italian units are left out wherever an Italy layer of the same tier is shown, so Italy is always ISTAT's provinces and regions (SPEC section 4).

**Which layers exist for a period.** A layer is shown only if its source has figures for both chosen years. Otherwise it stays hidden and the layer below shows through:

- 2014–2025: countries, then NUTS 2 regions, then provinces.
- 1951–1991: Europe stays at country level (UN figures), and Italy's regions and provinces still fade in, from ISTAT's censuses.
- 1950–1980: only countries; ISTAT has no figure for those dates. A note says more detail exists for other years.

Years no longer move when you zoom; the slider runs over every year any layer has (1950–2026).

**Drawing.** The map is drawn on one HTML canvas instead of SVG. Every zoom step reprojects every visible outline, about 2,000 shapes at the most detailed tier, which SVG cannot do 60 times a second. Shapes outside the screen are skipped at tiers 1 and 2. While only colours change (dragging a year), the projected outlines are kept and only refilled.

**Hover and keyboard.** Canvas shapes are not elements, so hovering is a hit test on the drawn outlines (`isPointInPath`), top layer first. For the keyboard the map itself takes focus: arrow keys pan, + and − zoom, and the unit under the centre (marked with a crosshair) is shown in the card. The CSV holds every value, as before (SPEC section 8.7).

**Population cartogram (ADR 0028).** Its shapes are not at their longitude and latitude, so they cannot be stacked with the others. In that map type the map shows one dataset at a time, World, Europe (NUTS 2) or Italy (provinces), chosen with the same World / Europe / Italy buttons that otherwise fly the map there. It pans and zooms as a flat picture.

**Cartogram (change), ADR 0012.** Unchanged in principle: each unit is scaled about its centroid, now on the canvas, in every visible layer.

## Consequences

- `zoom.ts` and its hand-over rules (ADR 0026) are removed; `projection.ts` (the adaptive projection and its inverse) and `layers.ts` (tiers, opacity, which layers exist for a period) replace them. Both are pure functions with tests.
- The world is drawn first (0.34 MB, 0.13 MB compressed); Europe and Italy load in the background straight after, and their layers fade in once they arrive. All three together are 1.3 MB, 0.43 MB compressed as GitHub Pages serves them, most of it Europe's NUTS 3 shapes and table.
- The URL keeps the view: `v=longitude,latitude,zoom`. The level parameter is gone, because the level follows the zoom. Old links with `scope=italy` open zoomed on Italy.
- d3-zoom and d3-transition are no longer needed.
- Measures that cannot be compared between a country and a province, such as absolute change, cannot colour a map that shows both (ADR 0030).
