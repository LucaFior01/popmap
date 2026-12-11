import { geoArea, geoAzimuthalEqualArea, geoEqualEarth, geoPath } from "d3-geo";
import type { Feature, Polygon } from "geojson";
import { describe, expect, it } from "vitest";
import {
  adaptiveProjection,
  blendWeight,
  boxesOverlap,
  fitBox,
  panBy,
  placeAt,
  worldScale,
  visibleBox,
  zoomAround,
  type Frame,
  type GeoView,
  type Point,
} from "./projection";

const FRAME: Frame = { width: 1440, height: 900 };
const distance = (a: Point | null, b: Point | null): number =>
  a === null || b === null ? Number.POSITIVE_INFINITY : Math.hypot(a[0] - b[0], a[1] - b[1]);

describe("adaptive projection (ADR 0029)", () => {
  it("is Equal Earth for the whole world", () => {
    expect(blendWeight(1)).toBe(0);
    const view: GeoView = { lon: 10, lat: 0, zoom: 1 };
    const ours = adaptiveProjection(view, FRAME);
    const reference = geoEqualEarth().rotate([-10, 0]).scale(worldScale(FRAME)).translate([720, 450]);
    for (const place of [[-74, 40.7], [139.7, 35.7], [18.4, -33.9]] as Point[]) {
      expect(distance(ours(place), reference(place))).toBeLessThan(0.01);
    }
  });

  it("is a Lambert azimuthal equal-area centred on the view from a continent inwards", () => {
    expect(blendWeight(4)).toBe(1);
    const view: GeoView = { lon: 12.5, lat: 42, zoom: 20 };
    const ours = adaptiveProjection(view, FRAME);
    const reference = geoAzimuthalEqualArea()
      .rotate([-12.5, -42])
      .scale(worldScale(FRAME) * 20)
      .translate([720, 450]);
    for (const place of [[9.19, 45.46], [15.08, 37.5], [12.5, 42]] as Point[]) {
      expect(distance(ours(place), reference(place))).toBeLessThan(0.01);
    }
  });

  it("draws the view's place in the middle of the frame at every zoom", () => {
    for (const zoom of [1, 2, 3, 10]) {
      const view: GeoView = { lon: 20, lat: 50, zoom };
      expect(distance(adaptiveProjection(view, FRAME)([20, 50]), [720, 450])).toBeLessThan(0.01);
    }
  });

  it("cuts a shape at the far meridian while the projections blend", () => {
    // Seen from lon 40°, the far meridian (-140°) runs along the Alaska–Yukon
    // border. Cut only by the far-side circle, a shape across it was joined
    // from one edge of the map to the other and filled a band right across
    // the map (seen at zoom 1.8). Cut along the meridian too, its two halves
    // keep the area an equal-area projection gives them.
    const square: Feature<Polygon> = {
      type: "Feature",
      properties: {},
      geometry: {
        type: "Polygon",
        coordinates: [[[-146, 52], [-134, 52], [-134, 62], [-146, 62], [-146, 52]]],
      },
    };
    for (const zoom of [1, 1.6, 1.8, 2.2, 2.8]) {
      const projection = adaptiveProjection({ lon: 40, lat: 25, zoom }, FRAME);
      const expected = geoArea(square) * projection.scale() ** 2;
      expect(geoPath(projection).area(square) / expected, `zoom ${zoom}`).toBeCloseTo(1, 0);
    }
  });
});

describe("finding the place under a point", () => {
  it.each([1, 2.2, 3, 30])("inverts the projection at zoom %d", (zoom) => {
    const view: GeoView = { lon: 10, lat: 45, zoom };
    const projection = adaptiveProjection(view, FRAME);
    const place: Point = [12, 44];
    const drawn = projection(place);
    expect(drawn).not.toBeNull();
    const found = placeAt(view, FRAME, drawn as Point);
    // Found to within a fraction of a pixel.
    expect(distance(projection(found as Point), drawn)).toBeLessThan(0.2);
    expect(distance(found, place)).toBeLessThan(0.05);
  });

  it("finds nothing off the globe", () => {
    expect(placeAt({ lon: 0, lat: 0, zoom: 1 }, FRAME, [5, 5])).toBeNull();
  });
});

describe("zooming and panning", () => {
  it("keeps the place under the pointer still while zooming", () => {
    const view: GeoView = { lon: 10, lat: 30, zoom: 1.2 };
    const pointer: Point = [900, 300];
    const before = placeAt(view, FRAME, pointer);
    const after = zoomAround(view, FRAME, pointer, 1.6);
    expect(after.zoom).toBeCloseTo(1.92, 6);
    const drawn = adaptiveProjection(after, FRAME)(before as Point);
    expect(distance(drawn, pointer)).toBeLessThan(1);
  });

  it("moves the map with the pointer when dragging", () => {
    const view: GeoView = { lon: 12, lat: 45, zoom: 8 };
    const moved = panBy(view, FRAME, 40, -25);
    const drawn = adaptiveProjection(moved, FRAME)([12, 45]);
    expect(distance(drawn, [760, 425])).toBeLessThan(1);
  });

  it("fits a box in the frame", () => {
    const italy = fitBox([[6.6, 36.6], [18.5, 47.1]], FRAME);
    const projection = adaptiveProjection(italy, FRAME);
    const corners = [[6.6, 47.1], [18.5, 36.6]].map((p) => projection(p as Point) as Point);
    const [nw, se] = corners as [Point, Point];
    expect(nw[0]).toBeGreaterThanOrEqual(0);
    expect(se[0]).toBeLessThanOrEqual(FRAME.width);
    // The box fills the frame's height, with the margin.
    expect(se[1] - nw[1]).toBeGreaterThan(FRAME.height * 0.85);
  });
});

describe("what the frame shows", () => {
  it("gives the box of places in view when zoomed in", () => {
    const box = visibleBox({ lon: 12.5, lat: 42, zoom: 20 }, FRAME);
    expect(box).not.toBeNull();
    const [[west, south], [east, north]] = box as [[number, number], [number, number]];
    expect(west).toBeLessThan(12.5);
    expect(east).toBeGreaterThan(12.5);
    expect(south).toBeLessThan(42);
    expect(north).toBeGreaterThan(42);
    expect(east - west).toBeLessThan(30);
  });

  it("gives nothing when the edge of the globe is in view", () => {
    expect(visibleBox({ lon: 0, lat: 0, zoom: 1 }, FRAME)).toBeNull();
  });

  it("tells whether a shape's box overlaps it, across the date line too", () => {
    const view: [[number, number], [number, number]] = [[170, -20], [190, 0]];
    expect(boxesOverlap([[175, -18], [179, -15]], view)).toBe(true); // Fiji's west
    expect(boxesOverlap([[-179, -18], [-178, -15]], view)).toBe(true); // Fiji's east, past 180
    expect(boxesOverlap([[178, -20], [-178, -10]], view)).toBe(true); // a box crossing the line
    expect(boxesOverlap([[10, 40], [20, 50]], view)).toBe(false);
  });
});
