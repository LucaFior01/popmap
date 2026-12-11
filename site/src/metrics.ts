// The map's metrics (SPEC section 6). The same formulas live in Python in
// src/popmap/metrics.py; both are tested against tests/fixtures/metrics_cases.json.
//
// For base year b and comparison year t, with populations pBase and pComparison:
//   index            = P_t / P_b × 100
//   percent change   = index − 100
//   absolute change  = P_t − P_b
//   annualised rate  = (P_t / P_b)^(1 / (t − b)) − 1, undefined (NaN) when t = b
//   relative index   = unit index / national index × 100
//
// For the annualised rate, b and t are points in time in years, from each
// figure's exact reference date (decimalYear, ADR 0015): a census on
// 4 November 1951 is 1951.84. Breaks use the year labels instead.

export type MetricName = "index" | "percent" | "absolute" | "rate";

/** The measures of change that can colour the map, on the diverging scale. */
export type ChangeMetric = Exclude<MetricName, "absolute">;

/**
 * The measures that can colour the map: a change, or the population density
 * in the comparison year (ADR 0039). Absolute change cannot: one colour
 * scale for China and for a province would say nothing (ADR 0030). It is
 * still shown in the card and the CSV.
 */
export type ColourMetric = ChangeMetric | "density";

/** True for the measures of change, false for density, which looks at one year only. */
export function isChange(metric: ColourMetric): metric is ChangeMetric {
  return metric !== "density";
}

/** People per km²: NaN where the area is unknown or not positive. */
export function density(population: number, areaKm2: number | undefined): number {
  return areaKm2 !== undefined && areaKm2 > 0 ? population / areaKm2 : Number.NaN;
}

export function index(pBase: number, pComparison: number): number {
  return (pComparison / pBase) * 100;
}

export function percentChange(pBase: number, pComparison: number): number {
  return index(pBase, pComparison) - 100;
}

export function absoluteChange(pBase: number, pComparison: number): number {
  return pComparison - pBase;
}

/**
 * A reference date ("1951-11-04") as a point in time in years (1951.84):
 * the year plus the fraction of it already gone, 1/365 a day (1/366 in a leap year).
 */
export function decimalYear(refDate: string): number {
  const year = Number(refDate.slice(0, 4));
  const month = Number(refDate.slice(5, 7));
  const day = Number(refDate.slice(8, 10));
  const dayOfYear = (Date.UTC(year, month - 1, day) - Date.UTC(year, 0, 1)) / 86_400_000;
  const daysInYear = (Date.UTC(year + 1, 0, 1) - Date.UTC(year, 0, 1)) / 86_400_000;
  return year + dayOfYear / daysInYear;
}

export function annualisedRate(
  pBase: number,
  pComparison: number,
  base: number,
  comparison: number,
): number {
  if (comparison === base) return Number.NaN;
  return (pComparison / pBase) ** (1 / (comparison - base)) - 1;
}

export function relativeIndex(unitIndex: number, nationalIndex: number): number {
  return (unitIndex / nationalIndex) * 100;
}

/** A series break lies between the observations labelled `before` and `after`. */
export interface SeriesBreak {
  before: number;
  after: number;
}

/** True if the year labels b and t (in either order) are either side of a series break. */
export function spansBreak(base: number, comparison: number, breaks: SeriesBreak[]): boolean {
  const low = Math.min(base, comparison);
  const high = Math.max(base, comparison);
  return breaks.some((b) => low <= b.before && b.after <= high);
}

/**
 * The value of one metric for one unit.
 *
 * With `nationalIndex` given ("relative to Italy"), P_t is first divided by
 * Italy's growth factor, so every metric measures change beyond Italy's own:
 * the index becomes the relative index, the absolute change counts people
 * above or below what Italy's growth would give, and the rate becomes
 * (1 + unit rate) / (1 + Italy's rate) − 1. ADR 0013.
 */
export function metricValue(
  metric: MetricName,
  pBase: number,
  pComparison: number,
  base: number,
  comparison: number,
  nationalIndex?: number,
): number {
  const pT = nationalIndex === undefined ? pComparison : pComparison / (nationalIndex / 100);
  switch (metric) {
    case "index":
      return index(pBase, pT);
    case "percent":
      return percentChange(pBase, pT);
    case "absolute":
      return absoluteChange(pBase, pT);
    case "rate":
      return annualisedRate(pBase, pT, base, comparison);
  }
}

/** The metric's "no change" value: the centre of the colour scale. */
export function noChange(metric: MetricName): number {
  return metric === "index" ? 100 : 0;
}

/**
 * The smallest reach of either side of the colour scale (ADR 0030), so a
 * side with only tiny changes is not painted in its deepest colour: 0.1% a
 * year, 1% or 1 index point.
 */
export function scaleFloor(metric: ChangeMetric): number {
  return metric === "rate" ? 0.001 : 1;
}

/** The lowest value a metric can take: a population cannot fall below zero. */
export function lowestValue(metric: ChangeMetric): number {
  return metric === "index" ? 0 : metric === "percent" ? -100 : -1;
}
