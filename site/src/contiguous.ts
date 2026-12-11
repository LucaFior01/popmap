// The contiguous population cartogram (ADR 0028): loading the precomputed
// shapes, turning one year of them into shapes, and morphing between years.
//
// The pipeline writes one file per scope and level, cartogram-<level>.json.
// It holds the units once, as TopoJSON geometries that list arc numbers,
// and for every year the arcs' points after the flow. Joining one year's
// arcs to the geometries gives an ordinary TopoJSON file, which
// topojson-client turns into shapes as usual.
//
// Every year moves the same points in the same order, so two years' shapes
// have the same rings with the same number of points: moving each point in
// a straight line from one year to the other is the morph.

import type { Feature, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import { dataFileUrl, getJson } from "./data";
import type { Scope } from "./scope";

export interface CartogramUnit {
  unit_id: string;
}

export interface YearQuality {
  median_area_error: number; // the median unit's |area / target - 1|
  units_within_10_percent: number; // share of units within 10% of their target area
}

export interface CartogramFile {
  format: 1;
  scope: Scope;
  level: string;
  grid: [number, number]; // cells across and down
  transform: { scale: [number, number]; translate: [number, number] };
  bbox: [number, number, number, number]; // x0, y0, x1, y1 holding every year's map
  objects: { units: GeometryCollection<CartogramUnit> };
  arcs: Record<string, [number, number][][]>; // by year
  quality: Record<string, YearQuality>;
  left_out: string[]; // units not in the cartogram (Europe's overseas regions)
}

/** One year of the file as a plain TopoJSON topology. */
export function yearTopology(file: CartogramFile, year: number): Topology | null {
  const arcs = file.arcs[String(year)];
  if (arcs === undefined) return null;
  return { type: "Topology", transform: file.transform, objects: file.objects, arcs };
}

export type CartogramShape = Feature<Polygon | MultiPolygon, CartogramUnit>;

/**
 * Every unit's shape in `year`, by unit id, in the file's own coordinates
 * (y downwards, as on a screen); empty if the file has no such year.
 */
export function yearShapes(file: CartogramFile, year: number): Map<string, CartogramShape> {
  const topology = yearTopology(file, year);
  if (topology === null) return new Map();
  const units = feature(topology, topology.objects["units"] as GeometryCollection<CartogramUnit>);
  return new Map(units.features.map((f) => [f.properties.unit_id, f as CartogramShape]));
}

type Ring = number[][];

function blendRings(a: Ring[], b: Ring[], t: number): Ring[] {
  return a.map((ring, i) => ring.map((p, j) => {
    const q = b[i]?.[j] ?? p;
    return [(p[0] ?? 0) + t * ((q[0] ?? 0) - (p[0] ?? 0)), (p[1] ?? 0) + t * ((q[1] ?? 0) - (p[1] ?? 0))];
  }));
}

/**
 * The shape a fraction `t` of the way from `a` to `b`: every point moved in
 * a straight line. Both years move the same points in the same order, so
 * this is the morph between two years (ADR 0028).
 */
export function blendShapes(a: CartogramShape, b: CartogramShape, t: number): CartogramShape {
  if (t <= 0) return a;
  if (t >= 1) return b;
  const geometry: Polygon | MultiPolygon =
    a.geometry.type === "Polygon"
      ? { type: "Polygon", coordinates: blendRings(a.geometry.coordinates, (b.geometry as Polygon).coordinates, t) }
      : {
          type: "MultiPolygon",
          coordinates: a.geometry.coordinates.map((polygon, i) =>
            blendRings(polygon, (b.geometry as MultiPolygon).coordinates[i] ?? polygon, t),
          ),
        };
  return { ...a, geometry };
}

const loaded = new Map<string, Promise<CartogramFile>>();

/** A level's cartogram file, downloaded the first time it is asked for and kept afterwards. */
export function loadCartogram(scope: Scope, level: string): Promise<CartogramFile> {
  const key = `${scope}:${level}`;
  let promise = loaded.get(key);
  if (promise === undefined) {
    promise = getJson<CartogramFile>(dataFileUrl(scope, `cartogram-${level}.json`));
    loaded.set(key, promise);
    promise.catch(() => loaded.delete(key)); // let a later attempt try again
  }
  return promise;
}
