import { interpolatePuOr } from "d3-scale-chromatic";
import { describe, expect, it } from "vitest";
import { CLASSES, colourScale, largestDeviation } from "./colour";

describe("colour scale", () => {
  it("is symmetric about no change", () => {
    expect(largestDeviation([90, 104, Number.NaN], 100)).toBe(10);
    expect(colourScale(100, 10, "continuous").domain).toEqual([90, 100, 110]);
  });

  it("shows decline in orange and growth in purple", () => {
    const scale = colourScale(0, 10, "continuous");
    expect(scale.colour(-10)).toBe(interpolatePuOr(1)); // orange end
    expect(scale.colour(10)).toBe(interpolatePuOr(0)); // purple end
  });

  it("has an odd number of classes, the middle one around no change", () => {
    const scale = colourScale(0, 9, "classed");
    expect(scale.classes).toHaveLength(CLASSES - 1);
    expect(scale.colour(0)).toBe(scale.colour(0.9));
    expect(scale.colour(0)).not.toBe(scale.colour(1.1));
  });
});
