// Everything the user can set, and its encoding in the URL query string
// (SPEC section 8.1), so that any view can be shared as a link.

import type { MetricName } from "./metrics";
import { SCOPE_CONFIG, SCOPES, type Scope } from "./scope";
import { equivalentLevel, nearestYear } from "./zoom";

// "cartogram" scales each unit by its change (ADR 0012); "population" is the
// contiguous cartogram whose areas are populations (ADR 0028).
export type MapType = "choropleth" | "cartogram" | "population";
export type ScaleType = "continuous" | "classed";
export type Language = "en" | "it";

export interface AppState {
  scope: Scope;
  base: number;
  comparison: number;
  level: string; // one of the scope's levels: region, province, country, nuts2, nuts3
  map: MapType;
  metric: MetricName;
  relative: boolean;
  scale: ScaleType;
  lang: Language;
}

/** What the state depends on in the data: the scope's years and levels. */
export interface ScopeOptions {
  years: number[];
  levels: string[];
}

const MAPS: readonly MapType[] = ["choropleth", "cartogram", "population"];
const METRICS: readonly MetricName[] = ["index", "percent", "absolute", "rate"];
const SCALES: readonly ScaleType[] = ["continuous", "classed"];
const LANGUAGES: readonly Language[] = ["en", "it"];
export const DEFAULT_SCOPE: Scope = "italy"; // links made before scopes existed showed Italy

/** The view shown to someone arriving at a scope without a query string. */
export function defaultState(scope: Scope, options: ScopeOptions, lang: Language): AppState {
  const { years, levels } = options;
  const level = SCOPE_CONFIG[scope].defaultLevel;
  return {
    scope,
    base: years[0] ?? 0,
    comparison: years[years.length - 1] ?? 0,
    level: levels.includes(level) ? level : (levels[0] ?? level),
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
    scope: state.scope,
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

/** The scope named in a query string, read first because the rest depends on its data. */
export function decodeScope(query: string): Scope {
  return pick(new URLSearchParams(query).get("scope"), SCOPES, DEFAULT_SCOPE);
}

/**
 * Read a state from a query string, for the scope's years and levels.
 * Anything missing or invalid (a year with no data, a level of another
 * scope) falls back to `defaults`, so an old or edited link still opens a
 * sensible view.
 */
export function decodeState(query: string, options: ScopeOptions, defaults: AppState): AppState {
  const params = new URLSearchParams(query);
  return {
    scope: defaults.scope,
    base: year(params.get("b"), options.years, defaults.base),
    comparison: year(params.get("t"), options.years, defaults.comparison),
    level: pick(params.get("level"), options.levels, defaults.level),
    map: pick(params.get("map"), MAPS, defaults.map),
    metric: pick(params.get("metric"), METRICS, defaults.metric),
    relative: params.has("rel") ? params.get("rel") === "1" : defaults.relative,
    scale: pick(params.get("scale"), SCALES, defaults.scale),
    lang: pick(params.get("lang"), LANGUAGES, defaults.lang),
  };
}

/**
 * The state after switching to another scope: the new scope's defaults for
 * years and level, unless the current ones exist there too; everything
 * else (map type, measure, language) is kept.
 */
export function switchScope(state: AppState, scope: Scope, options: ScopeOptions): AppState {
  const defaults = defaultState(scope, options, state.lang);
  return {
    ...state,
    scope,
    // Each year moves to the nearest one the new map has (ADR 0026).
    base: nearestYear(state.base, options.years),
    comparison: nearestYear(state.comparison, options.years),
    level: equivalentLevel(state.level, options.levels) ?? defaults.level,
  };
}
