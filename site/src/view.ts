// What the map shows for one state: every unit's populations, metric value
// and cartogram scale factor, plus the colour scale. Pure functions of the
// data and the state, so the drawing code only draws.

import { colourDeviation, colourScale, type ColourScale } from "./colour";
import type { PopulationTable, UnitFeature } from "./data";
import { scaleFactor } from "./cartogram";
import { index, metricValue, noChange } from "./metrics";
import type { AppState } from "./state";

export interface UnitView {
  feature: UnitFeature;
  unitId: string;
  pBase: number; // NaN where the source has no figure
  pComparison: number;
  value: number; // the selected metric (NaN where undefined or without data)
  factor: number; // cartogram linear scale factor, sqrt(P_t / P_b); 1 without data
  hasData: boolean;
}

export interface MapView {
  units: UnitView[];
  scale: ColourScale;
  totalIndex: number; // growth of the units on the map, taken together (ADR 0024)
}

/**
 * The index of the units on the map taken together, for "relative to": the
 * sum of their populations in the comparison year over the sum in the base
 * year, counting only units with a figure in both years (ADR 0024). For
 * Italy this is the national index, since provinces and regions add up to
 * Italy.
 */
export function totalIndex(
  table: PopulationTable,
  features: UnitFeature[],
  base: number,
  comparison: number,
): number {
  let sumBase = 0;
  let sumComparison = 0;
  for (const f of features) {
    const pBase = table.get(f.properties.unit_id, base);
    const pComparison = table.get(f.properties.unit_id, comparison);
    if (pBase === undefined || pComparison === undefined) continue;
    sumBase += pBase;
    sumComparison += pComparison;
  }
  return sumBase > 0 ? index(sumBase, sumComparison) : Number.NaN;
}

function valueOf(
  table: PopulationTable,
  state: AppState,
  pBase: number | undefined,
  pComparison: number | undefined,
  comparison: number,
  total: number | undefined,
): number {
  if (pBase === undefined || pComparison === undefined) return Number.NaN;
  return metricValue(
    state.metric,
    pBase,
    pComparison,
    table.time(state.base),
    table.time(comparison),
    total,
  );
}

/**
 * The colour domain for a base year: the largest deviation from "no change"
 * over every comparison year, so it stays fixed while the comparison year
 * moves (SPEC section 8.2), unless a few outliers would wash the map out
 * (ADR 0025). Units without a figure are skipped.
 */
/**
 * The comparison years the colour scale is fitted to (ADR 0027): those on
 * the same side of the base year as the chosen comparison year, the base
 * year included. With census years back to 1951, fitting a 2014 base to
 * every year would let 1951-2014 set the colours of 2014-2026 and wash
 * them out; now the scale changes only when the slider crosses the base.
 */
export function yearsOnSide(years: readonly number[], base: number, comparison: number): number[] {
  return years.filter((year) => (comparison >= base ? year >= base : year <= base));
}

export function deviationForBase(
  table: PopulationTable,
  features: UnitFeature[],
  state: AppState,
  years: readonly number[],
): number {
  const values: number[] = [];
  for (const year of yearsOnSide(years, state.base, state.comparison)) {
    const total = state.relative ? totalIndex(table, features, state.base, year) : undefined;
    for (const f of features) {
      const id = f.properties.unit_id;
      values.push(valueOf(table, state, table.get(id, state.base), table.get(id, year), year, total));
    }
  }
  return colourDeviation(values, noChange(state.metric));
}

export function mapView(
  table: PopulationTable,
  features: UnitFeature[],
  state: AppState,
  deviation: number,
): MapView {
  const total = totalIndex(table, features, state.base, state.comparison);
  const relativeTo = state.relative ? total : undefined;
  const units = features.map((feature) => {
    const unitId = feature.properties.unit_id;
    const pBase = table.get(unitId, state.base);
    const pComparison = table.get(unitId, state.comparison);
    const hasData = pBase !== undefined && pComparison !== undefined;
    return {
      feature,
      unitId,
      pBase: pBase ?? Number.NaN,
      pComparison: pComparison ?? Number.NaN,
      value: valueOf(table, state, pBase, pComparison, state.comparison, relativeTo),
      factor: hasData ? scaleFactor(pBase, pComparison) : 1,
      hasData,
    };
  });
  return {
    units,
    scale: colourScale(noChange(state.metric), deviation, state.scale),
    totalIndex: total,
  };
}
