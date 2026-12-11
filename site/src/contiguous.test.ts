import { describe, expect, it } from "vitest";
import type { Polygon } from "geojson";
import { blendShapes, yearShapes, yearTopology, type CartogramFile, type CartogramShape } from "./contiguous";

// Two squares sharing arc 0 (their middle border), as the pipeline writes
// them: quantized, delta-encoded arcs, one set per year. In 2021 the shared
// border has moved right, so the west square has grown.
function arcsWithBorderAt(x: number): [number, number][][] {
  return [
    [[x, 0], [0, 10]], // shared border, from (x, 0) to (x, 10)
    [[x, 10], [-x, 0], [0, -10], [x, 0]], // rest of the west square
    [[x, 0], [20 - x, 0], [0, 10], [x - 20, 0]], // rest of the east square
  ];
}

const FILE: CartogramFile = {
  format: 1,
  scope: "italy",
  level: "province",
  grid: [20, 10],
  transform: { scale: [1, 1], translate: [0, 0] },
  bbox: [0, 0, 20, 10],
  objects: {
    units: {
      type: "GeometryCollection",
      geometries: [
        { type: "Polygon", arcs: [[0, 1]], properties: { unit_id: "W" } },
        { type: "Polygon", arcs: [[2, ~0]], properties: { unit_id: "E" } },
      ],
    },
  },
  arcs: { "2020": arcsWithBorderAt(10), "2021": arcsWithBorderAt(15) },
  quality: {},
  left_out: [],
};

describe("population cartogram files (ADR 0028)", () => {
  it("makes a plain TopoJSON topology of one year, and nothing for a missing year", () => {
    expect(yearTopology(FILE, 2020)?.arcs).toBe(FILE.arcs["2020"]);
    expect(yearTopology(FILE, 1999)).toBeNull();
    expect(yearShapes(FILE, 1999).size).toBe(0);
  });

  it("gives both years the same points, so one can morph into the other", () => {
    const before = yearShapes(FILE, 2020);
    const after = yearShapes(FILE, 2021);
    for (const id of ["W", "E"]) {
      const a = JSON.stringify(before.get(id)?.geometry).replace(/-?[\d.]+/g, "n");
      const b = JSON.stringify(after.get(id)?.geometry).replace(/-?[\d.]+/g, "n");
      expect(a).toBe(b);
    }
  });

  it("morphs by moving every point in a straight line", () => {
    const west = (year: number) => yearShapes(FILE, year).get("W") as CartogramShape;
    const halfway = blendShapes(west(2020), west(2021), 0.5);
    const xs = (halfway.geometry as Polygon).coordinates[0]?.map((p) => p[0] ?? 0) ?? [];
    expect(Math.max(...xs)).toBeCloseTo(12.5); // the border, halfway from 10 to 15
    const [a, b] = [west(2020), west(2021)];
    expect(blendShapes(a, b, 0)).toBe(a);
    expect(blendShapes(a, b, 1)).toBe(b);
  });
});
