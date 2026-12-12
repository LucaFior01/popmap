// What the map shows for one state: every unit's populations and measure,
// layer by layer, plus the one colour scale they
// share (ADRs 0029, 0030). Pure functions of the data and the state, so the
// drawing code only draws.

import { colourDomain, colourScale, densityDomain, densityScale, type ColourScale, type Theme } from "./colour";
import type { PopulationTable, UnitFeature } from "./data";
import { coversPeriod, replacedByItaly, type LayerSpec } from "./layers";
import { density, index, lowestValue, metricValue, noChange, scaleFloor } from "./metrics";
import type { AppState } from "./state";
import { inFit } from "./stories";

/** One layer's data: its source table and its shapes. */
export interface LayerData {
  spec: LayerSpec;
  table: PopulationTable;
  features: UnitFeature[];
  coarse?: Map<string, UnitFeature>; // simplified shapes by unit id, for drawing zoomed out
  areas?: Record<string, number>; // km² by unit code, measured by the pipeline (ADR 0039)
}

export interface UnitView {
  feature: UnitFeature;
  unitId: string;
  layer: LayerData;
  pBase: number; // NaN where the source has no figure
  pComparison: number;
  value: number; // the selected measure (NaN where undefined or without data)
  hasData: boolean;
  inFit: boolean; // in the region a story fitted the colours to (always true without one); others are drawn faded (ADR 0037)
  // The unit's own series has a break within the period (Eurostat's "b", or
  // ISTAT's large census corrections while they are counted): drawn dotted (ADR 0035).
  broken: boolean;
}

/**
 * The earliest year a layer must have to be drawn: the base year for the
 * measures of change; for density, which looks at one year, the comparison
 * year itself (ADR 0039), so Europe's regions show density in 2020 even with
 * a 2000 base.
 */
export function neededFrom(state: AppState): number {
  return state.metric === "density" ? state.comparison : state.base;
}

/** True when a layer is loaded and its source covers both years (ADR 0029). */
export function layerExists(layer: LayerData | undefined, base: number, comparison: number): boolean {
  return layer !== undefined && coversPeriod(layer.table.years, base, comparison);
}

/**
 * The units of a layer that are drawn for a period: all of them, except
 * Europe's Italian units where Italy's own layer of that tier exists.
 */
export function drawnFeatures(
  layer: LayerData,
  exists: (spec: LayerSpec) => boolean,
): UnitFeature[] {
  return layer.features.filter((f) => !replacedByItaly(layer.spec, f.properties.code, exists));
}

/**
 * The index of some units taken together: the sum of their populations in
 * the comparison year over the sum in the base year, counting only units
 * with a figure in both years (ADR 0024). With `excludeCorrections`, ISTAT's
 * corrections are left out of the sums as they are from each unit (ADR 0036).
 */
export function totalIndex(
  table: PopulationTable,
  features: readonly UnitFeature[],
  base: number,
  comparison: number,
  excludeCorrections = false,
): number {
  let sumBase = 0;
  let sumComparison = 0;
  for (const f of features) {
    const pair = periodPopulations(table, f.properties.unit_id, base, comparison, excludeCorrections);
    if (pair === undefined) continue;
    const [pBase, pComparison] = pair;
    sumBase += pBase;
    sumComparison += pComparison;
  }
  return sumBase > 0 ? index(sumBase, sumComparison) : Number.NaN;
}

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

/** Periods shorter than this are left out of the growth rate's colour scale, unless the chosen one is. */
export const RATE_MIN_YEARS = 5;

/**
 * The comparison years that fit the colour scale for a measure. For the
 * annualised rate, periods of a year or two give rates far more extreme
 * than any longer period (one bad year in a small region), and would make
 * every long period pale (ADR 0030); they count only when the chosen
 * period is that short itself.
 */
export function yearsForScale(
  years: readonly number[],
  base: number,
  comparison: number,
  metric: string,
): number[] {
  const side = yearsOnSide(years, base, comparison);
  if (metric !== "rate") return side;
  const shortest = Math.min(RATE_MIN_YEARS, Math.abs(comparison - base));
  return side.filter((year) => Math.abs(year - base) >= shortest);
}

/**
 * A unit's populations in the base and comparison years, or undefined where
 * one is missing. With `excludeCorrections`, the census and registry
 * corrections made between the two dates are taken off the later one, so
 * the change counts only births, deaths and moves (ADR 0036). Taking them
 * off the later date in both directions keeps index(b, t) × index(t, b) = 100².
 */
export function periodPopulations(
  table: PopulationTable,
  unitId: string,
  base: number,
  comparison: number,
  excludeCorrections: boolean,
): [number, number] | undefined {
  const pBase = table.get(unitId, base);
  const pComparison = table.get(unitId, comparison);
  if (pBase === undefined || pComparison === undefined) return undefined;
  if (!excludeCorrections) return [pBase, pComparison];
  const corrections = table.correctionsBetween(unitId, base, comparison);
  return comparison >= base ? [pBase, pComparison - corrections] : [pBase - corrections, pComparison];
}

/**
 * True if the unit's own series has a break within the period. ISTAT's
 * breaks are its large census corrections (ADR 0035), so they no longer
 * count once the corrections are taken out (ADR 0036).
 */
export function hasBreak(table: PopulationTable, unitId: string, state: AppState): boolean {
  if (state.corrections && table.hasCorrections) return false;
  const [low, high] = [Math.min(state.base, state.comparison), Math.max(state.base, state.comparison)];
  return table.unitBreaks(unitId, low, high).length > 0;
}

function valueOf(
  layer: LayerData,
  state: AppState,
  feature: UnitFeature,
  comparison: number,
  relativeTo: number | undefined,
): number {
  const { table } = layer;
  const unitId = feature.properties.unit_id;
  if (state.metric === "density") {
    // People per km² in the comparison year alone: the base year plays no part.
    const population = table.get(unitId, comparison);
    return population === undefined ? Number.NaN : density(population, layer.areas?.[feature.properties.code]);
  }
  const pair = periodPopulations(table, unitId, state.base, comparison, state.corrections);
  if (pair === undefined) return Number.NaN;
  return metricValue(state.metric, pair[0], pair[1], table.time(state.base), table.time(comparison), relativeTo);
}

/** The EU's 27 members, by NUTS country code: the reference when Europe is in focus (ADR 0040). */
export const EU27 = new Set(
  "AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split(" "),
);

export type ReferenceName = "world" | "eu" | "italy";

/** What "relative to" compares with: a name for the labels, and the units whose total is the yardstick. */
export interface Reference {
  name: ReferenceName;
  layer: LayerData;
  features: UnitFeature[];
}

/**
 * The reference for "relative to" (ADR 0040): Italy when Italy is in focus,
 * the EU when Europe is, the world otherwise. A reference whose source does
 * not cover both years falls back to the world, as the map does.
 */
export function relativeReference(layers: readonly LayerData[], state: AppState): Reference | undefined {
  const find = (id: string) => layers.find((l) => l.spec.id === id);
  const usable = (layer: LayerData | undefined): layer is LayerData => layerExists(layer, state.base, state.comparison);
  const italy = find("italy:region");
  if (state.focus === "italy" && usable(italy)) return { name: "italy", layer: italy, features: italy.features };
  const europe = find("europe:nuts2");
  if (state.focus === "europe" && usable(europe)) {
    return { name: "eu", layer: europe, features: europe.features.filter((f) => EU27.has(f.properties.code.slice(0, 2))) };
  }
  const world = find("world:country");
  return world === undefined ? undefined : { name: "world", layer: world, features: world.features };
}

/** The reference's own index for a period, NaN without one. */
export function referenceIndex(reference: Reference | undefined, state: AppState, comparison = state.comparison): number {
  if (reference === undefined) return Number.NaN;
  return totalIndex(reference.layer.table, reference.features, state.base, comparison, state.corrections);
}

/** The reference's index for a comparison year, or undefined when the map is not relative. */
function relativeTo(reference: Reference | undefined, state: AppState, comparison: number): number | undefined {
  if (!state.relative || state.metric === "density" || reference === undefined) return undefined;
  return referenceIndex(reference, state, comparison);
}

/**
 * The colour scale for a state (ADR 0030). Its domain covers every drawn
 * unit of every layer that exists for the period, over every comparison
 * year on the slider's side of the base year that the layer has, so it
 * stays fixed while the comparison year moves and while the map zooms.
 * When a story has fitted the colours to a region, only that region's
 * units count (ADR 0037).
 */
export function colourScaleFor(layers: readonly LayerData[], state: AppState, theme: Theme): ColourScale {
  const exists = (spec: LayerSpec) =>
    layerExists(layers.find((l) => l.spec.id === spec.id), neededFrom(state), state.comparison);
  const reference = relativeReference(layers, state);
  const values: number[] = [];
  for (const layer of layers) {
    if (!exists(layer.spec)) continue;
    const features = drawnFeatures(layer, exists).filter((f) =>
      inFit(state.fit, layer.spec.scope, f.properties.code, f.properties.parent),
    );
    for (const year of yearsForScale(layer.table.years, state.base, state.comparison, state.metric)) {
      const total = relativeTo(reference, state, year);
      for (const f of features) values.push(valueOf(layer, state, f, year, total));
    }
  }
  if (state.metric === "density") return densityScale(densityDomain(values), state.scale, theme);
  const domain = colourDomain(values, noChange(state.metric), scaleFloor(state.metric), lowestValue(state.metric));
  return colourScale(domain, state.scale, theme);
}

/** Every drawn unit of a layer, for the state's two years. */
export function unitViews(
  layer: LayerData,
  state: AppState,
  exists: (spec: LayerSpec) => boolean,
  reference: Reference | undefined,
): UnitView[] {
  const total = relativeTo(reference, state, state.comparison);
  return drawnFeatures(layer, exists).map((feature) => {
    const unitId = feature.properties.unit_id;
    const pBase = layer.table.get(unitId, state.base);
    const pComparison = layer.table.get(unitId, state.comparison);
    const value = valueOf(layer, state, feature, state.comparison, total);
    // Density needs only the comparison year (and an area); the changes need both years.
    const density = state.metric === "density";
    const hasData = density ? Number.isFinite(value) : pBase !== undefined && pComparison !== undefined;
    return {
      feature,
      unitId,
      layer,
      pBase: pBase ?? Number.NaN,
      pComparison: pComparison ?? Number.NaN,
      value,
      hasData,
      inFit: inFit(state.fit, layer.spec.scope, feature.properties.code, feature.properties.parent),
      broken: hasData && !density && hasBreak(layer.table, unitId, state), // breaks concern change, not one year
    };
  });
}
