// Everything the user can set, and its encoding in the URL query string
// (SPEC section 8.1), so that any view can be shared as a link.
//
// Since ADR 0029 there is one map, so the state holds no scope or level:
// the view (place and zoom) decides what detail is drawn. `focus` names
// World, Europe or Italy: where a link without a view opens, and which
// dataset the population cartogram shows (ADR 0028).

import type { ColourMetric } from "./metrics";
import type { GeoView } from "./projection";
import { SCOPES, type Scope } from "./scope";
import { FIT_IDS, type FitId } from "./stories";

// "population" is the contiguous cartogram whose areas are populations
// (ADR 0028). The non-contiguous "cartogram" of ADR 0012 was removed (ADR 0032).
export type MapType = "choropleth" | "population";
export type ScaleType = "continuous" | "classed";
export type Language = "en" | "it";

export interface AppState {
  base: number;
  comparison: number;
  map: MapType;
  metric: ColourMetric;
  relative: boolean;
  corrections: boolean; // leave ISTAT's census and registry corrections out of the change (ADR 0036)
  scale: ScaleType;
  lang: Language;
  focus: Scope;
  view: GeoView | null; // null: fitted to `focus`
  fit: FitId | null; // the region a story fitted the colours to; null: the whole map (ADR 0037)
}

const MAPS: readonly MapType[] = ["choropleth", "population"];
const METRICS: readonly ColourMetric[] = ["rate", "percent", "index", "density"];
const SCALES: readonly ScaleType[] = ["continuous", "classed"];
const LANGUAGES: readonly Language[] = ["en", "it"];

/** The period a first visit shows: the longest one every layer has (ADR 0029). */
export const DEFAULT_PERIOD: [number, number] = [2014, 2025];

/**
 * A link made while the change cartogram existed (`map=cartogram`) opens the
 * population cartogram, the nearest map still on offer (ADR 0032).
 */
function legacyMap(value: string | null): string | null {
  return value === "cartogram" ? "population" : value;
}

/** The view shown to someone arriving without a query string. */
export function defaultState(years: readonly number[], lang: Language): AppState {
  const [base, comparison] = DEFAULT_PERIOD;
  return {
    base: years.includes(base) ? base : (years[0] ?? base),
    comparison: years.includes(comparison) ? comparison : (years[years.length - 1] ?? comparison),
    map: "choropleth",
    metric: "rate",
    relative: false,
    corrections: false,
    scale: "continuous",
    lang,
    focus: "world",
    view: null,
    fit: null,
  };
}

/** A view as three short numbers: "12.500,42.000,8.25". */
function encodeView(view: GeoView): string {
  return `${view.lon.toFixed(3)},${view.lat.toFixed(3)},${view.zoom.toFixed(2)}`;
}

function decodeView(value: string | null): GeoView | null {
  if (value === null) return null;
  const parts = value.split(",").map(Number);
  const [lon, lat, zoom] = parts;
  if (parts.length !== 3 || lon === undefined || lat === undefined || zoom === undefined) return null;
  if (!(Math.abs(lon) <= 180 && Math.abs(lat) <= 90 && zoom > 0 && zoom < 1000)) return null;
  return { lon, lat, zoom };
}

/** The query string for a state, with short, stable parameter names. */
export function encodeState(state: AppState): string {
  const params = new URLSearchParams({
    b: String(state.base),
    t: String(state.comparison),
    map: state.map,
    metric: state.metric,
    rel: state.relative ? "1" : "0",
    corr: state.corrections ? "1" : "0",
    scale: state.scale,
    lang: state.lang,
    scope: state.focus,
  });
  if (state.view !== null) params.set("v", encodeView(state.view));
  if (state.fit !== null) params.set("fit", state.fit);
  return params.toString();
}

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return allowed.find((option) => option === value) ?? fallback;
}

function year(value: string | null, years: readonly number[], fallback: number): number {
  const parsed = Number(value);
  return years.includes(parsed) ? parsed : fallback;
}

/**
 * Read a state from a query string. Anything missing or invalid (a year
 * with no data, the absolute measure that no longer colours the map, a
 * mangled view) falls back to `defaults`, so an old or edited link still
 * opens a sensible view. Links from before ADR 0029 named a map with
 * `scope=`: they open on that place. Links from before the timeline could
 * have the comparison year before the base year: the years are swapped,
 * since the start can no longer be after the end (ADR 0037).
 */
export function decodeState(query: string, years: readonly number[], defaults: AppState): AppState {
  const params = new URLSearchParams(query);
  const first = year(params.get("b"), years, defaults.base);
  const second = year(params.get("t"), years, defaults.comparison);
  return {
    base: Math.min(first, second),
    comparison: Math.max(first, second),
    map: pick(legacyMap(params.get("map")), MAPS, defaults.map),
    metric: pick(params.get("metric"), METRICS, defaults.metric),
    relative: params.has("rel") ? params.get("rel") === "1" : defaults.relative,
    corrections: params.has("corr") ? params.get("corr") === "1" : defaults.corrections,
    scale: pick(params.get("scale"), SCALES, defaults.scale),
    lang: pick(params.get("lang"), LANGUAGES, defaults.lang),
    focus: pick(params.get("scope"), SCOPES, defaults.focus),
    view: decodeView(params.get("v")) ?? defaults.view,
    fit: FIT_IDS.find((id) => id === params.get("fit")) ?? defaults.fit,
  };
}
