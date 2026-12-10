// The choropleth colour scale (SPEC section 8.2).
//
// Diverging and symmetric about "no change", in ColorBrewer's purple–orange
// scheme, which stays distinguishable for the common forms of colour
// blindness: orange for decline, purple for growth. For a given base year
// the domain is fixed while the comparison year moves, so dragging shows
// change rather than rescaling: it spans the largest deviation from "no
// change" over every comparison year for that base.

import { interpolatePuOr, schemePuOr } from "d3-scale-chromatic";
import { scaleDiverging, scaleQuantize } from "d3-scale";
import type { ScaleType } from "./state";

export const CLASSES = 9; // odd, so the middle class is "about no change"

export interface ColourScale {
  colour: (value: number) => string;
  domain: [number, number, number]; // low, no change, high
  classes: number[]; // class boundaries for a classed scale; empty when continuous
}
// Values outside the domain take the colour at its end (the scales clamp).

/** The largest |value − centre| over all values; at least a small positive number. */
export function largestDeviation(values: Iterable<number>, centre: number): number {
  let largest = 0;
  for (const value of values) {
    if (Number.isFinite(value)) largest = Math.max(largest, Math.abs(value - centre));
  }
  return largest > 0 ? largest : 1e-9;
}

export const OUTLIER_QUANTILE = 0.98;
export const OUTLIER_RATIO = 3;

/**
 * The half-width of the colour domain (ADR 0025). Normally the largest
 * deviation, as ADR 0013 says. But when that is more than `OUTLIER_RATIO`
 * times the deviation at the 98th percentile, a few extreme units would
 * wash every other colour out (the Gulf states grew more than 100-fold
 * since 1950): the domain is then the 98th percentile, and the outliers
 * take the colour at its end.
 */
export function colourDeviation(values: Iterable<number>, centre: number): number {
  const deviations = [...values]
    .filter((v) => Number.isFinite(v))
    .map((v) => Math.abs(v - centre))
    .sort((a, b) => a - b);
  const largest = largestDeviation(deviations, 0);
  if (deviations.length === 0) return largest;
  const position = Math.min(deviations.length - 1, Math.floor(OUTLIER_QUANTILE * deviations.length));
  const typical = deviations[position] ?? largest;
  return typical > 0 && largest > OUTLIER_RATIO * typical ? typical : largest;
}

// d3's PuOr runs from purple (0) to orange (1); it is reversed here so
// that decline is orange and growth purple.
const fromOrangeToPurple = (t: number): string => interpolatePuOr(1 - t);

export function colourScale(centre: number, deviation: number, type: ScaleType): ColourScale {
  const low = centre - deviation;
  const high = centre + deviation;
  if (type === "continuous") {
    const scale = scaleDiverging(fromOrangeToPurple).domain([low, centre, high]).clamp(true);
    return { colour: (v) => scale(v), domain: [low, centre, high], classes: [] };
  }
  const colours = [...(schemePuOr[CLASSES] as readonly string[])].reverse();
  const scale = scaleQuantize<string>().domain([low, high]).range(colours);
  return {
    colour: (v) => scale(v),
    domain: [low, centre, high],
    classes: scale.thresholds(),
  };
}

/** Colour of a missing value (the annualised rate when t = b). */
export const NO_DATA = "#d9d9d9";
