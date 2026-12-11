// The adaptive projection of the one continuous map (ADR 0029).
//
// At the full world the map is Equal Earth (ADR 0023). Zooming in, it turns
// into a Lambert azimuthal equal-area projection centred on whatever is in
// the middle of the screen: from a continent inwards that is what the map
// is drawn in. In between, the two are blended point by point, with a
// weight that grows smoothly with the zoom. This is Jenny's "adaptive
// composite map projection" (IEEE TVCG, 2012) in its simplest form.
//
// A view is a place (the longitude and latitude at the middle of the
// screen) and a zoom (a multiple of the scale at which the whole world
// fits). Everything here is a pure function of the view and the size of
// the drawing area, so it is tested without a browser.

import {
  geoAzimuthalEqualAreaRaw,
  geoClipAntimeridian,
  geoClipCircle,
  geoEqualEarth,
  geoEqualEarthRaw,
  geoProjectionMutator,
  type GeoProjection,
  type GeoRawProjection,
  type GeoStream,
} from "d3-geo";

export interface GeoView {
  lon: number; // degrees east at the middle of the screen
  lat: number; // degrees north at the middle of the screen
  zoom: number; // 1: the whole world fits
}

/** A drawing area in CSS pixels. */
export interface Frame {
  width: number;
  height: number;
}

export type Point = [number, number];

/** A box of longitudes and latitudes: [[west, south], [east, north]]. */
export type Box = [[number, number], [number, number]];

/** The blend goes from all Equal Earth to all azimuthal between these zooms. */
export const BLEND_START = 1.4;
export const BLEND_END = 3.6;

/** How far the map may zoom, in pixels per radian (see `pixelsPerRadian`). */
export const MAX_PIXELS_PER_RADIAN = 16_000;
export const MIN_ZOOM = 0.85;
/** The middle of the screen stays between these latitudes. */
const MAX_LATITUDE = 78;

/** 0 below `a`, 1 above `b`, and an S-shaped curve in between (no sudden start or stop). */
export function smoothstep(a: number, b: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

/** The weight of the azimuthal projection at a zoom: 0 for the world, 1 for a continent. */
export function blendWeight(zoom: number): number {
  return smoothstep(BLEND_START, BLEND_END, zoom);
}

/** The Equal Earth scale at which the whole globe fits in the frame, with a margin. */
export function worldScale(frame: Frame): number {
  return geoEqualEarth()
    .fitSize([frame.width * 0.94, frame.height * 0.86], { type: "Sphere" })
    .scale();
}

/** Screen pixels per radian at the middle of the view: how big things look, whatever the screen. */
export function pixelsPerRadian(view: GeoView, frame: Frame): number {
  return worldScale(frame) * view.zoom;
}

/** The largest zoom allowed on this frame. */
export function maxZoom(frame: Frame): number {
  return MAX_PIXELS_PER_RADIAN / worldScale(frame);
}

function blendedRaw(weight: number): GeoRawProjection {
  // At either end there is nothing to blend: skip half the work.
  if (weight <= 0) return geoEqualEarthRaw;
  if (weight >= 1) return geoAzimuthalEqualAreaRaw;
  const raw: GeoRawProjection = (lambda, phi) => {
    const [x1, y1] = geoEqualEarthRaw(lambda, phi);
    const [x2, y2] = geoAzimuthalEqualAreaRaw(lambda, phi);
    return [x1 + weight * (x2 - x1), y1 + weight * (y2 - y1)];
  };
  return raw;
}

// d3's types declare the mutator without arguments, but it passes them on
// to the factory. A new projection each time, so two views never share one.
const blended = (weight: number): GeoProjection =>
  (geoProjectionMutator(blendedRaw) as (weight: number) => GeoProjection)(weight);

/**
 * The projection for a view: blended by the zoom, rotated so the view's
 * place is the projection's centre (in longitude always; in latitude as the
 * azimuthal weight grows, so the world map stays upright), scaled and
 * shifted so that place lands in the middle of the frame.
 */
export function adaptiveProjection(view: GeoView, frame: Frame): GeoProjection {
  const weight = blendWeight(view.zoom);
  const projection = blended(weight)
    .rotate([-view.lon, -view.lat * weight])
    .scale(worldScale(frame) * view.zoom)
    .translate([frame.width / 2, frame.height / 2])
    .precision(0);
  projection.preclip(farSideClip(weight));
  const centre = projection([view.lon, view.lat]);
  if (centre !== null) projection.translate([frame.width - centre[0], frame.height - centre[1]]);
  return projection;
}

/**
 * How shapes are cut before they are projected. At the world map, along the
 * antimeridian, as for Equal Earth. Once the map is no longer a world map,
 * also round a circle about the middle of the screen, which shrinks from
 * nearly the whole globe to a hemisphere: an azimuthal projection would
 * otherwise wrap the far side round the edge.
 *
 * Both cuts are kept while the projections blend. The Equal Earth part
 * still tears the globe along the antimeridian, so a shape that crosses it
 * near the far side, cut only by the circle, would be joined across the
 * tear and drawn as a band right across the map.
 */
export function farSideClip(weight: number): (stream: GeoStream) => GeoStream {
  if (weight <= 0.02) return geoClipAntimeridian;
  const circle = geoClipCircle(((179 - 89 * weight) * Math.PI) / 180);
  return (stream) => geoClipAntimeridian(circle(stream));
}

/**
 * The longitude and latitude drawn at a point of the screen, or null where
 * there is no globe. The blend has no formula for its inverse, so it is
 * found by Newton's method: guess, see where the guess is drawn, and correct
 * by the projection's local slope, until within a tenth of a pixel.
 */
export function invertPoint(projection: GeoProjection, point: Point, guess: Point): Point | null {
  let [lon, lat] = guess;
  const step = 1e-3;
  for (let i = 0; i < 20; i += 1) {
    const here = projection([lon, lat]);
    const east = projection([lon + step, lat]);
    const north = projection([lon, lat + step]);
    if (here === null || east === null || north === null) return null;
    const ex = point[0] - here[0];
    const ey = point[1] - here[1];
    if (Math.abs(ex) + Math.abs(ey) < 0.1) return [((lon + 540) % 360) - 180, lat];
    const a = (east[0] - here[0]) / step;
    const b = (north[0] - here[0]) / step;
    const c = (east[1] - here[1]) / step;
    const d = (north[1] - here[1]) / step;
    const det = a * d - b * c;
    if (!Number.isFinite(det) || det === 0) return null;
    // Limit each step to 20°, so a far guess cannot jump off the globe.
    const dLon = Math.max(-20, Math.min(20, (d * ex - b * ey) / det));
    const dLat = Math.max(-20, Math.min(20, (a * ey - c * ex) / det));
    lon += dLon;
    lat = Math.max(-89.9, Math.min(89.9, lat + dLat));
  }
  return null;
}

/** The place at a point of the screen in a view, or null off the globe. */
export function placeAt(view: GeoView, frame: Frame, point: Point): Point | null {
  return invertPoint(adaptiveProjection(view, frame), point, [view.lon, view.lat]);
}

function clampView(view: GeoView, frame: Frame): GeoView {
  return {
    lon: ((view.lon + 540) % 360) - 180,
    lat: Math.max(-MAX_LATITUDE, Math.min(MAX_LATITUDE, view.lat)),
    zoom: Math.max(MIN_ZOOM, Math.min(maxZoom(frame), view.zoom)),
  };
}

/** The view after moving the map by (dx, dy) pixels, as when dragging. */
export function panBy(view: GeoView, frame: Frame, dx: number, dy: number): GeoView {
  const middle: Point = [frame.width / 2 - dx, frame.height / 2 - dy];
  const place = placeAt(view, frame, middle);
  if (place === null) return view;
  return clampView({ ...view, lon: place[0], lat: place[1] }, frame);
}

/**
 * The view after zooming by `factor` about a point of the screen, keeping
 * the place under that point still (as under the mouse pointer).
 */
export function zoomAround(view: GeoView, frame: Frame, point: Point, factor: number): GeoView {
  let next = clampView({ ...view, zoom: view.zoom * factor }, frame);
  const held = placeAt(view, frame, point);
  if (held === null) return next;
  // Moving the middle also turns the globe a little (the rotation follows
  // the middle's latitude), so correct a few times until the place is back
  // under the pointer.
  for (let round = 0; round < 4; round += 1) {
    const drawn = adaptiveProjection(next, frame)(held);
    if (drawn === null) break;
    const [dx, dy] = [point[0] - drawn[0], point[1] - drawn[1]];
    if (Math.hypot(dx, dy) < 0.5) break;
    next = panBy(next, frame, dx, dy);
  }
  return next;
}

/** Points along the edge of a box, to measure how big it is drawn. */
function boxOutline(box: Box): Point[] {
  const [[west, south], [east, north]] = box;
  const points: Point[] = [];
  for (let i = 0; i <= 8; i += 1) {
    const lon = west + ((east - west) * i) / 8;
    const lat = south + ((north - south) * i) / 8;
    points.push([lon, south], [lon, north], [west, lat], [east, lat]);
  }
  return points;
}

/**
 * The view that shows a box as large as fits in the frame (with `margin`
 * of it left free). The projection depends on the zoom, so this is found by
 * a few rounds of "measure, then rescale".
 */
export function fitBox(box: Box, frame: Frame, margin = 0.1): GeoView {
  const [[west, south], [east, north]] = box;
  let view = clampView({ lon: (west + east) / 2, lat: (south + north) / 2, zoom: 1 }, frame);
  for (let round = 0; round < 6; round += 1) {
    const projection = adaptiveProjection(view, frame);
    const drawn = boxOutline(box)
      .map((p) => projection(p))
      .filter((p): p is [number, number] => p !== null);
    const xs = drawn.map((p) => p[0]);
    const ys = drawn.map((p) => p[1]);
    const width = Math.max(...xs) - Math.min(...xs);
    const height = Math.max(...ys) - Math.min(...ys);
    if (!(width > 0 && height > 0)) break;
    const factor = Math.min((frame.width * (1 - margin)) / width, (frame.height * (1 - margin)) / height);
    view = clampView({ ...view, zoom: view.zoom * factor }, frame);
    if (Math.abs(factor - 1) < 0.01) break;
  }
  return view;
}

/**
 * The longitudes and latitudes the frame shows, as [[west, south], [east,
 * north]], with west below east even across the date line (east may pass
 * 180). Null when the edge of the globe or a pole is in view: then nearly
 * anything may be visible, and nothing should be skipped.
 */
export function visibleBox(view: GeoView, frame: Frame): Box | null {
  const projection = adaptiveProjection(view, frame);
  for (const pole of [[0, 90], [0, -90]] as Point[]) {
    const p = projection(pole);
    if (p !== null && p[0] >= 0 && p[0] <= frame.width && p[1] >= 0 && p[1] <= frame.height) return null;
  }
  const { width, height } = frame;
  const points: Point[] = [];
  for (let i = 0; i <= 6; i += 1) {
    const x = (width * i) / 6;
    const y = (height * i) / 6;
    points.push([x, 0], [x, height], [0, y], [width, y]);
  }
  let [west, east, south, north] = [Infinity, -Infinity, Infinity, -Infinity];
  let guess: Point = [view.lon, view.lat];
  for (const point of points) {
    const place = invertPoint(projection, point, guess);
    if (place === null) return null;
    guess = place;
    const lon = view.lon + ((((place[0] - view.lon) % 360) + 540) % 360) - 180;
    [west, east] = [Math.min(west, lon), Math.max(east, lon)];
    [south, north] = [Math.min(south, place[1]), Math.max(north, place[1])];
  }
  if (east - west > 300) return null;
  return [
    [west, south],
    [east, north],
  ];
}

/**
 * True if a shape's box (from d3's geoBounds, where west > east means it
 * crosses the date line) may overlap the visible box, with `margin` degrees
 * to spare.
 */
export function boxesOverlap(shape: Box, visible: Box, margin = 0): boolean {
  const [[w, s], [e, n]] = shape;
  const [[vw, vs], [ve, vn]] = visible;
  if (n < vs - margin || s > vn + margin) return false;
  const east = e < w ? e + 360 : e;
  // Try the shape where it is and one turn either way round the globe.
  return [-360, 0, 360].some((shift) => w + shift <= ve + margin && east + shift >= vw - margin);
}
