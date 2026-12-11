# 0032. Remove the non-contiguous change cartogram

Status: Proposed (11 December 2026). The owner asked for it on 11 December 2026; it waits for review in the pull request.

## Context

The site had two cartograms. The change cartogram (ADR 0012) scales each unit about its centroid by sqrt(P_t / P_b), so its area is its true area times its population change; neighbours overlap or leave gaps. The population cartogram (ADR 0028) is contiguous: each unit's area is its population in the comparison year, in the style of Worldmapper. Once the population cartogram worked, the owner found the change cartogram unattractive and asked to remove it.

The two do not show the same thing. The change cartogram's sizes are the change itself; the population cartogram's sizes are people, and the change is in the colour and in how far each shape spills over the dashed outline of the base year. So removing the change cartogram removes one way of seeing change, not a duplicate.

## Options considered

1. **Keep both.** Three map types, two of them cartograms that are easily confused, and the weaker-looking one is the one the owner does not want.
2. **Remove the change cartogram.** Change stays visible as colour on the map and on the population cartogram, and as the population cartogram's spill over its base-year outline.
3. **Make the population cartogram show change** (area = true area × P_t / P_b, contiguous). Rejected in ADR 0028: it needs a precomputed map per pair of years.

## Choice

Option 2.

- The "Change" button, its note and the drawing code go. `site/src/cartogram.ts` and its tests are deleted, and `view.ts` no longer computes a scale factor.
- Links made while it existed (`map=cartogram`) open the population cartogram, the nearest map still offered, rather than falling back to the plain map.
- The pipeline still exports each unit's area centroid (`cx`, `cy`). The site no longer uses it, but it is cheap, it is part of the published file format, and it will be needed for labels; removing it would mean rebuilding every scope's data from the sources.

## Consequences

- ADR 0012 is superseded. SPEC section 8.3 now describes only the population cartogram, and the cartogram test in section 9 no longer applies.
- The map has two types: the map (choropleth) and the population cartogram.
- The drawing code is simpler: no scaling transforms, no drawing order by size and no ghost outlines on the zoomable map.
