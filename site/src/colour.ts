// The choropleth colour scale (SPEC section 8.2, ADR 0030).
//
// Diverging about "no change", in the colours of ColorBrewer's purple–orange
// scheme, which stays distinguishable for the common forms of colour
// blindness: orange for decline, purple for growth.
//
// The scale is lopsided: each side runs from the neutral colour to its full
// colour over its own range. Over 1950–2026 countries grew by up to 6.9% a
// year but shrank by at most 1.4%; a symmetric scale would spend half its
// colours on declines that never happen. The legend is drawn to scale, so
// the short side looks short.
//
// Within each side, colour follows the square root of the distance from
// "no change" (ADR 0038). Rates are skewed: a few places (the Gulf states,
// Equatorial Guinea) sit far beyond the rest in every period, and on a
// linear ramp the typical place only reaches the pale part. The square root
// keeps zero, sign and order, and spreads the values where most places sit;
// the legend bar stays linear in value, so its colours bunch near zero.
//
// For a given base year the domain is fixed while the comparison year moves
// (SPEC section 8.2, ADR 0027), so dragging shows change rather than
// rescaling. One scale serves every layer of the map (ADR 0029), so a place
// keeps its colour as the map zooms from countries to provinces.

import { interpolateLab, piecewise } from "d3-interpolate";
import type { ScaleType } from "./state";

export type Theme = "light" | "dark";

/** Classes on each side of "no change" in a classed scale. */
export const CLASSES_PER_SIDE = 4;

export interface ColourScale {
  colour: (value: number) => string;
  domain: [number, number, number]; // low, no change, high (density: low, geometric middle, high)
  classes: number[]; // class boundaries for a classed scale; empty when continuous
  log: boolean; // sequential on a logarithmic axis (density, ADR 0039) rather than diverging
}

/** Distance along a side of the ramp, 0 to 1, for a share of the side's range (ADR 0038). */
export function ramp(share: number): number {
  return Math.sqrt(Math.min(1, Math.max(0, share)));
}
// Values outside the domain take the colour at its end.

export const OUTLIER_QUANTILE = 0.98;
/**
 * Lower than ADR 0025's 3: each side now has its own, smaller sample. On
 * 2014–2025 one Bulgarian NUTS 3 region at −5.9% a year (2.8 times the
 * 98th percentile) would otherwise set the whole decline side.
 */
export const OUTLIER_RATIO = 2;
/** The short side spans at least this share of the long one (ADR 0030). */
export const SHORT_SIDE_SHARE = 0.1;

/**
 * How far one side of the scale reaches, from the deviations (all ≥ 0) on
 * that side (ADR 0025, applied to each side on its own). Normally the
 * largest deviation. But when that is more than `OUTLIER_RATIO` (2) times the
 * deviation at the 98th percentile, a few extreme units would wash every
 * other colour out (the Gulf states grew more than 100-fold since 1950):
 * the side then stops at the 98th percentile, and the outliers take the
 * colour at its end. 0 when the side has no values.
 */
export function sideExtent(deviations: readonly number[]): number {
  const sorted = deviations.filter((d) => Number.isFinite(d) && d > 0).sort((a, b) => a - b);
  const largest = sorted[sorted.length - 1];
  if (largest === undefined) return 0;
  const position = Math.min(sorted.length - 1, Math.floor(OUTLIER_QUANTILE * sorted.length));
  const typical = sorted[position] ?? largest;
  return largest > OUTLIER_RATIO * typical ? typical : largest;
}

/**
 * The domain [low, centre, high] for a set of values. Each side reaches its
 * own extent, but never less than `floor` nor less than a tenth of the
 * other side: without that, a handful of units that barely shrank would be
 * painted the deepest orange. The low end stops at `lowest`, the value
 * below which a measure cannot go.
 */
export function colourDomain(
  values: Iterable<number>,
  centre: number,
  floor: number,
  lowest = Number.NEGATIVE_INFINITY,
): [number, number, number] {
  const below: number[] = [];
  const above: number[] = [];
  for (const value of values) {
    if (!Number.isFinite(value)) continue;
    if (value < centre) below.push(centre - value);
    else if (value > centre) above.push(value - centre);
  }
  let down = sideExtent(below);
  let up = sideExtent(above);
  down = Math.max(down, floor, SHORT_SIDE_SHARE * up);
  up = Math.max(up, floor, SHORT_SIDE_SHARE * down);
  // A tenth of +1,000% would reach -100%, which no population can go below.
  return [Math.max(lowest, centre - down), centre, centre + up];
}

// The colour stops of each side, from the neutral colour outwards. On the
// light theme stronger colours are darker; on the dark theme, lighter.
// The outer stops are ColorBrewer PuOr's ends.
const RAMPS: Record<Theme, { decline: string[]; growth: string[]; neutral: string }> = {
  light: {
    neutral: "#ece6da",
    decline: ["#ece6da", "#f6c88f", "#e08214", "#b35806", "#7f3b08"],
    growth: ["#ece6da", "#d0c9e6", "#998ec3", "#5e3c99", "#2d004b"],
  },
  dark: {
    neutral: "#2c3139",
    decline: ["#2c3139", "#6e4125", "#b5652a", "#eb9646", "#ffc98a"],
    growth: ["#2c3139", "#463f74", "#7466ba", "#aa9df1", "#ded6ff"],
  },
};

/** The neutral colour of a theme: what "no change" looks like. */
export function neutralColour(theme: Theme): string {
  return RAMPS[theme].neutral;
}

/**
 * The colour scale for a domain. Continuous: each side interpolated in Lab
 * space (even steps of lightness) from neutral to its end. Classed: each
 * side cut into `CLASSES_PER_SIDE` equal classes, each coloured at its middle.
 */
export function colourScale(domain: [number, number, number], type: ScaleType, theme: Theme): ColourScale {
  const [low, centre, high] = domain;
  const decline = piecewise(interpolateLab, RAMPS[theme].decline);
  const growth = piecewise(interpolateLab, RAMPS[theme].growth);
  // Position on a side: 0 at no change, 1 at that side's end, on the square-root ramp.
  const position = (value: number): number =>
    ramp(value < centre ? (centre - value) / (centre - low) : (value - centre) / (high - centre));
  const classOf = (p: number): number => (Math.min(CLASSES_PER_SIDE - 1, Math.floor(p * CLASSES_PER_SIDE)) + 0.5) / CLASSES_PER_SIDE;

  const colour = (value: number): string => {
    if (value === centre) return type === "classed" ? growth(classOf(0)) : RAMPS[theme].neutral;
    const p = type === "classed" ? classOf(position(value)) : position(value);
    return value < centre ? decline(p) : growth(p);
  };
  // Classes are equal steps of the ramp, so in value they narrow towards no change.
  const classes: number[] = [];
  if (type === "classed") {
    const step = (i: number) => (i / CLASSES_PER_SIDE) ** 2;
    for (let i = CLASSES_PER_SIDE - 1; i >= 1; i -= 1) classes.push(centre - (centre - low) * step(i));
    classes.push(centre);
    for (let i = 1; i < CLASSES_PER_SIDE; i += 1) classes.push(centre + (high - centre) * step(i));
  }
  return { colour, domain, classes, log: false };
}

// Density (ADR 0039) runs over four orders of magnitude, from a few people
// per km² in deserts to thousands in cities, so it is coloured on a log
// axis, in one hue: there is no "no change" to diverge from. Blue-green, so
// it never reads as the purple growth or orange decline of the other measures.
const DENSITY_RAMPS: Record<Theme, string[]> = {
  // The sparse end is tinted, not neutral, so deserts and tundra still read as land with figures.
  light: ["#e6eadc", "#c4dcd5", "#8dbfc4", "#4c93ad", "#22628f", "#0e3460"],
  dark: ["#36444c", "#2a5464", "#2c7690", "#4d9fbd", "#93cde0", "#def3f8"],
};

/** Classes in a classed density scale, at equal steps of the logarithm. */
export const DENSITY_CLASSES = 8;
/** Densities below and above these percentiles take the colour at the end, as outliers do in ADR 0025. */
export const DENSITY_QUANTILES: [number, number] = [0.02, 0.98];
/** The density domain spans at least this ratio, so a region of near-equal densities is not painted end to end. */
export const DENSITY_MIN_RATIO = 10;

/**
 * The density domain [low, geometric middle, high]: from the 2nd to the
 * 98th percentile of the positive values, so a handful of city states and
 * empty islands do not stretch the scale; widened to at least a tenfold span.
 */
export function densityDomain(values: Iterable<number>): [number, number, number] {
  const sorted = [...values].filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b);
  if (sorted.length === 0) return [1, 10, 100];
  const at = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] as number;
  let low = at(DENSITY_QUANTILES[0]);
  let high = at(DENSITY_QUANTILES[1]);
  const ratio = high / low;
  if (ratio < DENSITY_MIN_RATIO) {
    const widen = Math.sqrt(DENSITY_MIN_RATIO / ratio);
    low /= widen;
    high *= widen;
  }
  return [low, Math.sqrt(low * high), high];
}

/** The sequential, logarithmic colour scale for densities. */
export function densityScale(domain: [number, number, number], type: ScaleType, theme: Theme): ColourScale {
  const [low, , high] = domain;
  const interpolate = piecewise(interpolateLab, DENSITY_RAMPS[theme]);
  const span = Math.log(high / low);
  const position = (value: number): number => Math.min(1, Math.max(0, Math.log(value / low) / span));
  const colour = (value: number): string => {
    const p = value > 0 ? position(value) : 0;
    if (type !== "classed") return interpolate(p);
    return interpolate((Math.min(DENSITY_CLASSES - 1, Math.floor(p * DENSITY_CLASSES)) + 0.5) / DENSITY_CLASSES);
  };
  const classes: number[] = [];
  if (type === "classed") {
    for (let i = 1; i < DENSITY_CLASSES; i += 1) classes.push(low * Math.exp((span * i) / DENSITY_CLASSES));
  }
  return { colour, domain, classes, log: true };
}
