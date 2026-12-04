import { describe, expect, it } from "vitest";
import { drawingOrder, ringArea, scaleFactor, scaleRing, scaleTransform, type Point } from "./cartogram";
import { index } from "./metrics";

// An L-shaped unit, so the test does not rely on a symmetric shape.
const RING: Point[] = [
  [0, 0], [40, 0], [40, 10], [10, 10], [10, 30], [0, 30],
];
const CENTROID: Point = [14.2857, 10.7143];

describe("cartogram geometry", () => {
  it.each([
    [1000, 1000],
    [1000, 1500],
    [1000, 640],
    [52_311, 48_002],
    [2_000_000, 2_900_000],
  ])("scaled area / true area = P_t / P_b (P_b=%i, P_t=%i)", (pBase, pComparison) => {
    const scaled = scaleRing(RING, CENTROID, scaleFactor(pBase, pComparison));
    expect(ringArea(scaled) / ringArea(RING)).toBeCloseTo(pComparison / pBase, 10);
  });

  it("ranks units by area change in the same order as by index", () => {
    const units = [
      { id: "a", pBase: 1000, pComparison: 1100 },
      { id: "b", pBase: 500, pComparison: 450 },
      { id: "c", pBase: 2000, pComparison: 2600 },
      { id: "d", pBase: 800, pComparison: 800 },
    ];
    const byArea = [...units].sort((x, y) => {
      const area = (u: typeof x) =>
        ringArea(scaleRing(RING, CENTROID, scaleFactor(u.pBase, u.pComparison))) / ringArea(RING);
      return area(x) - area(y);
    });
    const byIndex = [...units].sort(
      (x, y) => index(x.pBase, x.pComparison) - index(y.pBase, y.pComparison),
    );
    expect(byArea.map((u) => u.id)).toEqual(byIndex.map((u) => u.id));
  });

  it("draws shrinking units last, so they sit on top", () => {
    const order = drawingOrder([0.9, 1.2, 1.0], (k) => k);
    expect(order).toEqual([1.2, 1.0, 0.9]);
  });

  it("writes the SVG transform that scales about the centre", () => {
    expect(scaleTransform([10, 20], 2)).toBe("translate(10 20) scale(2) translate(-10 -20)");
  });
});
