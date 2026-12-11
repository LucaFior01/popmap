// Stories: shortcuts to a period and a place that tell something (ADR 0037).
//
// A story sets the two years and the map type, flies the map to its region,
// and fits the colour scale to the units of that region, so a story about
// Southern Italy is not washed out by the Gulf states. After that the
// visitor is free: any control works as usual. Pure data and functions,
// tested without a browser.

import type { Box } from "./projection";
import type { Scope } from "./scope";
import type { MapType } from "./state";

/** A region whose units can fit the colour scale. */
export interface FitRegion {
  box: Box; // where the map flies to, and where the centre must stay for the fit to hold
  /** True for a unit of the region, given its source, its code and its parent's code. */
  includes: (scope: Scope, code: string, parent: string) => boolean;
}

// ISTAT region codes of the South and the islands ("Mezzogiorno"): Abruzzo
// to Sardinia. A province's parent is its region.
const SOUTH_REGIONS = new Set(["13", "14", "15", "16", "17", "18", "19", "20"]);

const AFRICA_ISO = new Set([
  "DZA", "AGO", "BEN", "BWA", "BFA", "BDI", "CPV", "CMR", "CAF", "TCD", "COM", "COD", "COG", "CIV",
  "DJI", "EGY", "GNQ", "ERI", "SWZ", "ETH", "GAB", "GMB", "GHA", "GIN", "GNB", "KEN", "LSO", "LBR",
  "LBY", "MDG", "MWI", "MLI", "MRT", "MUS", "MAR", "MOZ", "NAM", "NER", "NGA", "RWA", "STP", "SEN",
  "SYC", "SLE", "SOM", "ZAF", "SSD", "SDN", "TZA", "TGO", "TUN", "UGA", "ZMB", "ZWE", "ESH", "SHN",
]);

const ARABIA_ISO = new Set(["SAU", "ARE", "QAT", "KWT", "BHR", "OMN", "YEM"]);

export const FIT_REGIONS = {
  italy: {
    box: [[6.6, 36.6], [18.5, 47.1]],
    includes: (scope, code) => scope === "italy" || (scope === "world" && code === "ITA") || (scope === "europe" && code.startsWith("IT")),
  },
  south: {
    box: [[8.1, 36.6], [18.5, 42.9]],
    includes: (scope, code, parent) => scope === "italy" && (SOUTH_REGIONS.has(code) || SOUTH_REGIONS.has(parent)),
  },
  // Every NUTS region (and Italy's own regions and provinces): Europe's
  // regional detail as a whole, 2014 on.
  europe: {
    box: [[-11, 35], [40, 70]],
    includes: (scope) => scope === "europe" || scope === "italy",
  },
  africa: {
    box: [[-18, -35], [52, 37.5]],
    includes: (scope, code) => scope === "world" && AFRICA_ISO.has(code),
  },
  arabia: {
    box: [[34, 12], [60, 32.5]],
    includes: (scope, code) => scope === "world" && ARABIA_ISO.has(code),
  },
} satisfies Record<string, FitRegion>;

export type FitId = keyof typeof FIT_REGIONS;
export const FIT_IDS = Object.keys(FIT_REGIONS) as FitId[];

export interface Story {
  id: string; // its strings are story_<id> and story_<id>_dek
  base: number;
  comparison: number;
  map: MapType;
  fit: FitId | null; // null: the whole map's scale, on the whole world
}

/** The stories in the menu, in the order shown (ADR 0037). */
export const STORIES: readonly Story[] = [
  { id: "miracle", base: 1951, comparison: 1981, map: "choropleth", fit: "italy" },
  { id: "italy2002", base: 2002, comparison: 2026, map: "choropleth", fit: "italy" },
  { id: "south", base: 2016, comparison: 2026, map: "choropleth", fit: "south" },
  { id: "europe", base: 2014, comparison: 2025, map: "choropleth", fit: "europe" },
  { id: "africa", base: 2000, comparison: 2023, map: "choropleth", fit: "africa" },
  { id: "gulf", base: 1950, comparison: 2023, map: "choropleth", fit: "arabia" },
  { id: "world", base: 1950, comparison: 2023, map: "choropleth", fit: null },
];

/** Whether a unit counts towards the colour scale under a fit (every unit when there is none). */
export function inFit(fit: FitId | null, scope: Scope, code: string, parent: string): boolean {
  return fit === null || FIT_REGIONS[fit].includes(scope, code, parent);
}

/** The story the current settings are showing, if any: same years, map and fit. */
export function currentStory(
  settings: { base: number; comparison: number; map: MapType; fit: FitId | null },
  stories: readonly Story[] = STORIES,
): Story | null {
  return (
    stories.find(
      (s) => s.base === settings.base && s.comparison === settings.comparison && s.map === settings.map && s.fit === settings.fit,
    ) ?? null
  );
}

/** Whether a point (longitude, latitude) is inside a region's box: the fit holds while the map's centre is. */
export function insideFit(fit: FitId, point: [number, number]): boolean {
  const [[west, south], [east, north]] = FIT_REGIONS[fit].box;
  return point[0] >= west && point[0] <= east && point[1] >= south && point[1] <= north;
}
