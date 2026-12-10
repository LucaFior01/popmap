// Moving between the World, Europe and Italy maps by zooming (ADR 0026).
//
// Each map has its own projection, so "the same view" on two maps means:
// the same longitude and latitude at the same point of the screen, and the
// same number of screen pixels per square kilometre. Every map is drawn in
// an SVG of the same width, top-aligned, so a point in the SVG's own units
// is the same point on screen whichever map is shown. These functions work that
// out and decide when to hand over. They only compute, so they are tested
// without a browser.

import type { GeoProjection } from "d3-geo";
import type { Scope } from "./scope";

/** A zoom: scale `k`, then shift by `x`, `y` (the same as d3-zoom's transform). */
export interface View {
  k: number;
  x: number;
  y: number;
}

export const FULL_VIEW: View = { k: 1, x: 0, y: 0 };

/** A point in the SVG's own units. */
export type Point = [number, number];

/** A drawing area, in the SVG's own units. */
export interface Frame {
  width: number;
  height: number;
}

/** A box of longitudes and latitudes: [[west, south], [east, north]]. */
export type Box = [[number, number], [number, number]];

/** Which map hands over to which, and where (ADR 0026). */
export interface Nesting {
  parent: Scope;
  child: Scope;
  /** The part of the parent map where the child map takes over. */
  area: Box;
}

export const NESTINGS: readonly Nesting[] = [
  { parent: "world", child: "europe", area: [[-25, 34], [45, 72]] },
  { parent: "europe", child: "italy", area: [[6.5, 35.5], [18.6, 47.1]] },
];

/** Hand over to the child map once it would be drawn at this share of its full size. */
export const ENTER_SCALE = 0.85;
/** Hand back to the parent map once a map is zoomed out below this share. */
export const LEAVE_SCALE = 0.6;

// The side, in screen pixels, of the small triangle measured to compare scales.
const PROBE = 20;

/** The longitude and latitude at the centre of the frame, or null off the globe. */
export function centreOf(projection: GeoProjection, view: View, frame: Frame): [number, number] | null {
  return unzoomedInvert(projection, view, ...middle(frame));
}

/** The middle of a frame. */
export function middle(frame: Frame): Point {
  return [frame.width / 2, frame.height / 2];
}

function unzoomedInvert(projection: GeoProjection, view: View, x: number, y: number): [number, number] | null {
  const target: [number, number] = [(x - view.x) / view.k, (y - view.y) / view.k];
  const point = projection.invert?.(target);
  if (!point || !(Math.abs(point[0]) <= 180) || !(Math.abs(point[1]) <= 90)) return null;
  // Off the globe's edge, some projections still return a place: projecting
  // it back then lands somewhere else, which gives it away.
  const back = projection(point);
  if (back === null || Math.hypot(back[0] - target[0], back[1] - target[1]) > 0.5) return null;
  return [point[0], point[1]];
}

/**
 * The view of map `to` that shows what `view` shows on map `from`: the
 * same place at `anchor`, at the same pixels per square kilometre. Both
 * maps are equal-area (ADR 0023), so that ratio is the same everywhere on
 * each; it is measured on a small triangle at the centre. Returns null when
 * the centre is off the globe or the new map cannot draw it.
 */
export function matchView(from: GeoProjection, view: View, to: GeoProjection, anchor: Point): View | null {
  const [cx, cy] = anchor;
  const corners = [
    unzoomedInvert(from, view, cx, cy),
    unzoomedInvert(from, view, cx + PROBE, cy),
    unzoomedInvert(from, view, cx, cy + PROBE),
  ];
  const projected = corners.map((corner) => (corner === null ? null : to(corner)));
  const [c, a, b] = projected;
  if (c == null || a == null || b == null || corners[0] == null) return null;
  const area = Math.abs((a[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (a[1] - c[1])) / 2;
  if (!(area > 0)) return null;
  const k = Math.sqrt((PROBE * PROBE) / 2 / area);
  return { k, x: cx - k * c[0], y: cy - k * c[1] };
}

function inside(point: [number, number], box: Box): boolean {
  const [[west, south], [east, north]] = box;
  return point[0] >= west && point[0] <= east && point[1] >= south && point[1] <= north;
}

/** What the page should do after the user zoomed: stay, or hand over to a scope. */
export function handover(
  scope: Scope,
  view: View,
  centre: [number, number] | null,
  childScale: (child: Scope) => number | null,
): Scope | null {
  if (view.k < LEAVE_SCALE) {
    const up = NESTINGS.find((n) => n.child === scope);
    if (up !== undefined) return up.parent;
  }
  if (centre === null) return null;
  for (const nesting of NESTINGS) {
    if (nesting.parent !== scope || !inside(centre, nesting.area)) continue;
    const scale = childScale(nesting.child);
    if (scale !== null && scale >= ENTER_SCALE) return nesting.child;
  }
  return null;
}

/** The level on the new map closest to the one shown (ADR 0026). */
const EQUIVALENT_LEVELS: Record<string, string> = {
  region: "nuts2",
  province: "nuts3",
  nuts2: "region",
  nuts3: "province",
};

export function equivalentLevel(level: string, levels: readonly string[]): string | undefined {
  const match = EQUIVALENT_LEVELS[level] ?? level;
  return levels.includes(match) ? match : undefined;
}

/** The year in `years` nearest to `year`; the earlier one on a tie. */
export function nearestYear(year: number, years: readonly number[]): number {
  return years.reduce((best, y) => (Math.abs(y - year) < Math.abs(best - year) ? y : best), years[0] ?? year);
}
