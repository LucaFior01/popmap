// The detail layers of the one continuous map (ADR 0029).
//
// The world's countries are always drawn. Europe's NUTS regions and Italy's
// regions and provinces are drawn over them, and fade in as the map is
// zoomed far enough for their units to be seen. A layer whose source has no
// figure for one of the two chosen years stays hidden, and the layer below
// shows through. Pure functions, tested without a browser.

import { smoothstep, type Box, type Point } from "./projection";
import type { Scope } from "./scope";

export type Tier = 0 | 1 | 2;

export interface LayerSpec {
  id: string; // "scope:level"
  scope: Scope;
  level: string;
  tier: Tier;
}

/** Every layer, in drawing order: coarse to fine, and Italy over Europe within a tier. */
export const LAYERS: readonly LayerSpec[] = [
  { id: "world:country", scope: "world", level: "country", tier: 0 },
  { id: "europe:nuts2", scope: "europe", level: "nuts2", tier: 1 },
  { id: "italy:region", scope: "italy", level: "region", tier: 1 },
  { id: "europe:nuts3", scope: "europe", level: "nuts3", tier: 2 },
  { id: "italy:province", scope: "italy", level: "province", tier: 2 },
];

/**
 * Where each tier fades in, in screen pixels per radian. In pixels rather
 * than in multiples of the world's zoom, so units appear once they are big
 * enough to see on that screen: later on a phone than on a laptop.
 */
export const TIER_FADE: Record<Tier, [number, number]> = {
  0: [0, 0],
  1: [380, 560],
  2: [1300, 1900],
};

/** How opaque a tier is drawn at a scale: 0 before its fade starts, 1 after it ends. */
export function tierOpacity(tier: Tier, pixelsPerRadian: number): number {
  if (tier === 0) return 1;
  const [start, end] = TIER_FADE[tier];
  return smoothstep(start, end, pixelsPerRadian);
}

/** True when a source has figures for both years: only then is its layer shown. */
export function coversPeriod(years: readonly number[], base: number, comparison: number): boolean {
  return years.includes(base) && years.includes(comparison);
}

/**
 * Each layer's opacity, given which layers exist for the period (and have
 * loaded). A layer that does not exist is 0 at every zoom.
 */
export function layerOpacities(
  exists: (layer: LayerSpec) => boolean,
  pixelsPerRadian: number,
): Map<string, number> {
  return new Map(LAYERS.map((layer) => [layer.id, exists(layer) ? tierOpacity(layer.tier, pixelsPerRadian) : 0]));
}

/**
 * True for Europe's units in Italy when an Italy layer of the same tier
 * exists: they are then left out, so Italy is always drawn from ISTAT's
 * regions and provinces (SPEC section 4).
 */
export function replacedByItaly(layer: LayerSpec, code: string, exists: (layer: LayerSpec) => boolean): boolean {
  if (layer.scope !== "europe" || !code.startsWith("IT")) return false;
  return LAYERS.some((other) => other.scope === "italy" && other.tier === layer.tier && exists(other));
}

/** The areas the World / Europe / Italy buttons fly to and name. */
export const PLACES: Record<Exclude<Scope, "world">, Box> = {
  europe: [
    [-11, 35],
    [40, 70],
  ],
  italy: [
    [6.6, 36.6],
    [18.5, 47.1],
  ],
};

function inside(point: Point, box: Box): boolean {
  const [[west, south], [east, north]] = box;
  return point[0] >= west && point[0] <= east && point[1] >= south && point[1] <= north;
}

/**
 * Which of World, Europe and Italy the view is on, for the buttons: Italy
 * once its provinces are fading in and the middle of the screen is over
 * Italy, Europe once regions are fading in over Europe, otherwise the world.
 */
export function placeOf(centre: Point, pixelsPerRadian: number): Scope {
  if (inside(centre, PLACES.italy) && pixelsPerRadian >= TIER_FADE[2][0]) return "italy";
  if (inside(centre, PLACES.europe) && pixelsPerRadian >= TIER_FADE[1][0]) return "europe";
  return "world";
}
