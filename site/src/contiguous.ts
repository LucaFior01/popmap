// The contiguous population cartogram (ADR 0028): loading the precomputed
// shapes and turning one year of them into SVG paths.
//
// The pipeline writes one file per scope and level, cartogram-<level>.json.
// It holds the units once, as TopoJSON geometries that list arc numbers,
// and for every year the arcs' points after the flow. Joining one year's
// arcs to the geometries gives an ordinary TopoJSON file, which
// topojson-client turns into shapes as usual.
//
// Every year moves the same points in the same order, so the SVG paths of
// two years have the same commands and the same count of numbers. A D3
// transition of the "d" attribute moves each number from one year's value
// to the other's: that is the morph, with no code of our own.

import { geoIdentity, geoPath, type GeoPath } from "d3-geo";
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

/**
 * The path generator that fits the cartogram in a frame. The pipeline
 * already puts y downwards, as on a screen, so the projection only scales
 * and shifts. It is fitted to the box that holds every year, so the frame
 * stays still while the years change.
 */
export function cartogramPath(file: CartogramFile, width: number, height: number, padding: number): GeoPath {
  const [x0, y0, x1, y1] = file.bbox;
  const corners = {
    type: "MultiPoint" as const,
    coordinates: [
      [x0, y0],
      [x1, y1],
    ],
  };
  const projection = geoIdentity().fitExtent(
    [
      [padding, padding],
      [width - padding, height - padding],
    ],
    corners,
  );
  return geoPath(projection);
}

/** Every unit's SVG path in `year`, by unit id; empty if the file has no such year. */
export function yearPaths(file: CartogramFile, year: number, path: GeoPath): Map<string, string> {
  const topology = yearTopology(file, year);
  if (topology === null) return new Map();
  const units = feature(topology, topology.objects["units"] as GeometryCollection<CartogramUnit>);
  return new Map(units.features.map((f) => [f.properties.unit_id, path(f) ?? ""]));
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
