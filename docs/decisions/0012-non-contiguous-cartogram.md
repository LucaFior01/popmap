# 0012. Cartogram: non-contiguous, scaled about each unit's centroid

Status: Superseded by ADR 0032 (11 December 2026): the change cartogram was removed in favour of the population cartogram (ADR 0028). Was accepted on 4 December 2026, together with every proposal made while completing the PoC.

## Context

SPEC section 8.3 defines the cartogram: when the comparison year equals the base year every unit has its true shape, and as the comparison year moves each unit's area becomes (true area) × P_t / P_b. Dragging the slider must stay smooth (about 60 frames a second at province level, section 8.7). SPEC asks for this ADR to explain why the PoC is non-contiguous.

Both years are free choices: with 25 years there are 600 ordered (base, comparison) pairs with b ≠ t, at two levels.

## Options considered

1. **Non-contiguous cartogram.** Each unit is scaled about its own area centroid by the linear factor sqrt(P_t / P_b). Units keep their shape and may overlap or leave gaps. The scale is an SVG transform, so a frame costs one attribute per unit and no geometry is recomputed.
2. **Contiguous cartogram computed live** (Gastner and Newman 2004, or the flow-based method of Gastner, Seguy and More 2018). Neighbours stay attached, but these are iterative solvers on a grid, built to compute a map, not to redraw one 60 times a second (not measured here).
3. **Contiguous cartogram precomputed for every pair** in the pipeline. 1,200 maps (two levels) of 50–150 KB each is 60–180 MB to publish, against a first-load budget of 1 MB, and pipeline run time grows with it.
4. **Dorling cartogram** (one circle per unit). Fast, but drops the true shape the SPEC asks for.

## Choice

Option 1, as SPEC section 8.3 describes it:

- The scale factor is sqrt(P_t / P_b), applied with `translate(c) scale(k) translate(−c)` about the unit's centroid c. Area scales by k², which is exactly P_t / P_b. A test measures this on a scaled polygon.
- The centroid is the area centroid computed in UTM 32N by the pipeline (ADR 0011), projected to the screen; not the bounding-box centre.
- The true outline of every unit is drawn as a thin ghost line behind the scaled shapes, so small changes show as a gap or an overhang.
- The fill is the unit's choropleth colour, so size and colour tell the same story (when "relative to Italy" is on, the colour is relative and the size is not; the legend and title say which).
- Overlaps: units are drawn in order of decreasing scale factor, so shrinking units are drawn last and sit on top. Fills are slightly transparent.
- Borders keep a constant width whatever the scale (`vector-effect: non-scaling-stroke`).

## Consequences

- Measured in headless Chromium, dragging through every year at province level ran at the display's 60 frames a second.
- Over long windows a few fast-growing provinces overlap their neighbours visibly; the ghost outlines keep the geography readable. SPEC section 10.1 already flags re-evaluating contiguous or Dorling cartograms for the long historical windows.
- A contiguous version for a limited set of pairs remains the stretch goal in SPEC section 8.3. It would be a second map type, not a change to this one.
