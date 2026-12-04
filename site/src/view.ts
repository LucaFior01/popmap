// What the map shows for one state: every unit's populations, metric value
// and cartogram scale factor, plus the colour scale. Pure functions of the
// data and the state, so the drawing code only draws.

import { colourScale, largestDeviation, type ColourScale } from "./colour";
import type { PopulationTable, UnitFeature } from "./data";
import { scaleFactor } from "./cartogram";
import { metricValue, noChange } from "./metrics";
import type { AppState } from "./state";

export interface UnitView {
  feature: UnitFeature;
  unitId: string;
  pBase: number;
  pComparison: number;
  value: number; // the selected metric (NaN where undefined)
  factor: number; // cartogram linear scale factor, sqrt(P_t / P_b)
}

export interface MapView {
  units: UnitView[];
  scale: ColourScale;
  nationalIndex: number;
}

/**
 * The colour domain for a base year: the largest deviation from "no change"
 * over every comparison year, so it stays fixed while the comparison year
 * moves (SPEC section 8.2).
 */
export function deviationForBase(
  table: PopulationTable,
  features: UnitFeature[],
  state: AppState,
  years: number[],
): number {
  const values: number[] = [];
  for (const year of years) {
    const national = state.relative ? table.nationalIndex(state.base, year) : undefined;
    for (const f of features) {
      const id = f.properties.unit_id;
      values.push(
        metricValue(state.metric, table.get(id, state.base), table.get(id, year), state.base, year, national),
      );
    }
  }
  return largestDeviation(values, noChange(state.metric));
}

export function mapView(
  table: PopulationTable,
  features: UnitFeature[],
  state: AppState,
  deviation: number,
): MapView {
  const nationalIndex = table.nationalIndex(state.base, state.comparison);
  const national = state.relative ? nationalIndex : undefined;
  const units = features.map((feature) => {
    const unitId = feature.properties.unit_id;
    const pBase = table.get(unitId, state.base);
    const pComparison = table.get(unitId, state.comparison);
    return {
      feature,
      unitId,
      pBase,
      pComparison,
      value: metricValue(state.metric, pBase, pComparison, state.base, state.comparison, national),
      factor: scaleFactor(pBase, pComparison),
    };
  });
  return { units, scale: colourScale(noChange(state.metric), deviation, state.scale), nationalIndex };
}
