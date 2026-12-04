// Everything the user can set, and its encoding in the URL query string
// (SPEC section 8.1), so that any view can be shared as a link.

import type { MetricName } from "./metrics";

export type Level = "region" | "province";
export type MapType = "choropleth" | "cartogram";
export type ScaleType = "continuous" | "classed";
export type Language = "en" | "it";

export interface AppState {
  base: number;
  comparison: number;
  level: Level;
  map: MapType;
  metric: MetricName;
  relative: boolean;
  scale: ScaleType;
  lang: Language;
}

const LEVELS: readonly Level[] = ["region", "province"];
const MAPS: readonly MapType[] = ["choropleth", "cartogram"];
const METRICS: readonly MetricName[] = ["index", "percent", "absolute", "rate"];
const SCALES: readonly ScaleType[] = ["continuous", "classed"];
const LANGUAGES: readonly Language[] = ["en", "it"];

/** The view shown to someone arriving without a query string. */
export function defaultState(years: number[], lang: Language): AppState {
  return {
    base: years[0] ?? 2002,
    comparison: years[years.length - 1] ?? 2002,
    level: "province",
    map: "choropleth",
    metric: "percent",
    relative: false,
    scale: "continuous",
    lang,
  };
}

/** The query string for a state, with short, stable parameter names. */
export function encodeState(state: AppState): string {
  const params = new URLSearchParams({
    b: String(state.base),
    t: String(state.comparison),
    level: state.level,
    map: state.map,
    metric: state.metric,
    rel: state.relative ? "1" : "0",
    scale: state.scale,
    lang: state.lang,
  });
  return params.toString();
}

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return allowed.find((option) => option === value) ?? fallback;
}

function year(value: string | null, years: number[], fallback: number): number {
  const parsed = Number(value);
  return years.includes(parsed) ? parsed : fallback;
}

/**
 * Read a state from a query string. Anything missing or invalid (a year with
 * no data, an unknown level) falls back to `defaults`, so an old or edited
 * link still opens a sensible view.
 */
export function decodeState(query: string, years: number[], defaults: AppState): AppState {
  const params = new URLSearchParams(query);
  return {
    base: year(params.get("b"), years, defaults.base),
    comparison: year(params.get("t"), years, defaults.comparison),
    level: pick(params.get("level"), LEVELS, defaults.level),
    map: pick(params.get("map"), MAPS, defaults.map),
    metric: pick(params.get("metric"), METRICS, defaults.metric),
    relative: params.has("rel") ? params.get("rel") === "1" : defaults.relative,
    scale: pick(params.get("scale"), SCALES, defaults.scale),
    lang: pick(params.get("lang"), LANGUAGES, defaults.lang),
  };
}
