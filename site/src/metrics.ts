// The map's metrics (SPEC section 6). The same formulas live in Python in
// src/popmap/metrics.py; both are tested against tests/fixtures/metrics_cases.json.
//
// For base year b and comparison year t, with populations pBase and pComparison:
//   index            = P_t / P_b × 100
//   percent change   = index − 100
//   absolute change  = P_t − P_b
//   annualised rate  = (P_t / P_b)^(1 / (t − b)) − 1, undefined (NaN) when t = b
//   relative index   = unit index / national index × 100

export type MetricName = "index" | "percent" | "absolute" | "rate";

export function index(pBase: number, pComparison: number): number {
  return (pComparison / pBase) * 100;
}

export function percentChange(pBase: number, pComparison: number): number {
  return index(pBase, pComparison) - 100;
}

export function absoluteChange(pBase: number, pComparison: number): number {
  return pComparison - pBase;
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

/** A series break lies between 1 January of `before` and 1 January of `after`. */
export interface SeriesBreak {
  before: number;
  after: number;
}

/** True if the years between b and t (in either order) cross a series break. */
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
