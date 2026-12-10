import { describe, expect, it } from "vitest";
import { cartogramPath, yearPaths, yearTopology, type CartogramFile } from "./contiguous";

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

const numbersIn = (path: string): number[] => [...path.matchAll(/-?\d+(\.\d+)?/g)].map((m) => Number(m[0]));

describe("population cartogram files (ADR 0028)", () => {
  it("makes a plain TopoJSON topology of one year, and nothing for a missing year", () => {
    expect(yearTopology(FILE, 2020)?.arcs).toBe(FILE.arcs["2020"]);
    expect(yearTopology(FILE, 1999)).toBeNull();
  });

  it("draws the same commands every year, so a transition can morph one into the other", () => {
    const path = cartogramPath(FILE, 200, 100, 0);
    const before = yearPaths(FILE, 2020, path);
    const after = yearPaths(FILE, 2021, path);
    for (const id of ["W", "E"]) {
      const a = before.get(id) ?? "";
      const b = after.get(id) ?? "";
      expect(a.replace(/[-\d.]+/g, "n")).toBe(b.replace(/[-\d.]+/g, "n"));
      expect(numbersIn(a)).toHaveLength(numbersIn(b).length);
    }
    expect(before.get("W")).not.toBe(after.get("W"));
  });

  it("fits the box that holds every year to the frame", () => {
    const path = cartogramPath(FILE, 200, 100, 0);
    const xs = [...yearPaths(FILE, 2021, path).values()].flatMap((d) => numbersIn(d).filter((_, i) => i % 2 === 0));
    expect(Math.min(...xs)).toBeCloseTo(0);
    expect(Math.max(...xs)).toBeCloseTo(200);
  });
});
