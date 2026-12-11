import { describe, expect, it } from "vitest";
import { formatMetric } from "./format";
import { barPosition, logTicks } from "./legend";

describe("the legend's axis", () => {
  it("places values linearly on a diverging scale", () => {
    expect(barPosition([-1, 0, 3], 0)).toBe(25);
    expect(barPosition([-1, 0, 3], 9)).toBe(100);
  });

  it("places values by their logarithm on the density scale (ADR 0039)", () => {
    expect(barPosition([1, 100, 10_000], 100, true)).toBeCloseTo(50);
    expect(barPosition([1, 100, 10_000], 10, true)).toBeCloseTo(25);
    expect(barPosition([1, 100, 10_000], 0, true)).toBe(0);
  });

  it("ticks powers of ten, or 1, 2 and 5 times them", () => {
    expect(logTicks(3, 4_000)).toEqual([10, 100, 1_000]);
    expect(logTicks(30, 900, [1, 2, 5])).toEqual([50, 100, 200, 500]);
  });
});

describe("density as text", () => {
  it("drops decimals from 10 people per km² up", () => {
    expect(formatMetric("en", "density", 1234.6)).toBe("1,235");
    expect(formatMetric("en", "density", 2.34)).toBe("2.3");
    expect(formatMetric("it", "density", 12345.6)).toBe("12.346");
  });
});
