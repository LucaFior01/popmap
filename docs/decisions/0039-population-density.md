# 0039. Population density as a measure, on a log scale, with measured areas

Status: Accepted (11 December 2026). The owner asked for population as a measure, chose density after a short evaluation of the options, and approved the result.

## Context

Every measure so far is a change between two years. The owner asked for population itself as something to plot, to see where people are and not only where they are arriving or leaving. Raw population coloured on a map mostly shows how big each unit is: China and a province can't share a scale, and a large empty region looks as "important" as a dense small one. The population cartogram (ADR 0028) already shows counts by area. Density, people per km², is the measure a coloured map can show honestly.

Density needs areas. The shapes the site draws are simplified for the screen, and their areas are badly off for small units: Paris measured 50 km² instead of 105, Monaco 12 instead of 2.

## Options considered

1. **Population counts, coloured.** Rejected, for the reason above.
2. **Proportional circles.** The owner was lukewarm, and on a map that zooms from countries to provinces the circles overlap their neighbours.
3. **Density, areas from the drawn shapes.** Wrong by a factor of two to six for small units.
4. **Density, areas measured by the pipeline from full-resolution sources**, in a new step.

## Choice

Option 4.

- **Areas.** `popmap areas` writes `site/data/<scope>/areas.json`, in km²:
  - World: the UN's own land area, population divided by density in World Population Prospects for 2023 (areas don't change, and WPP publishes density for every country). Territories WPP counts separately but the map draws inside a country are added to it, as their population is.
  - Europe: GISCO's NUTS regions at 1:1 million (not the 1:20 million the map draws), for the same NUTS version as the population, measured in the European equal-area projection (EPSG:3035). NUTS 2 and country areas are sums of NUTS 3.
  - Italy: ISTAT's own boundaries for the reference year, measured in UTM 32N.
  - The step fails, and writes nothing, if any drawn unit has no area or a non-positive one.
- **Measure.** Density is the comparison year's population over the area. The base year plays no part, so a layer needs only the comparison year to be drawn; break dots and break notes, which are about change, are not shown; "relative to the world" is disabled.
- **Scale.** Densities run from under 1 to over 20,000 people per km², so the scale is logarithmic and sequential, in one blue-green hue (no "no change" to diverge from, and not the purple and orange of growth and decline). The domain runs from the 2nd to the 98th percentile of every drawn unit's density over the years on the slider's side of the base (as for the other measures, ADR 0027), so it stays fixed during Play; it spans at least a tenfold range. Stories still fit it to their region (ADR 0037). The classed scale has eight classes at equal steps of the logarithm. The legend bar is drawn on the log axis, with ticks at powers of ten, or at 1, 2 and 5 times them when the range is short.

## Consequences

- The concept of area differs by source: WPP's is land area, GISCO's and ISTAT's include inland water. Italy's 302,094 km² (ISTAT) is not WPP's 295,975. At country level this moves density by a few percent at most, except for countries with large lakes; the card shows the area used.
- `areas` is a separate step, not part of `build`, so it never rewrites files another run is changing. It must be rerun when the reference geography changes (a new NUTS version or ISTAT reference year): it refuses to run if ISTAT's newest boundaries are not for the site's year.
- Equal colour steps are equal ratios: 10 to 100 people per km² looks as far apart as 100 to 1,000.
