import { describe, expect, it } from "vitest";
import { CLASSES_PER_SIDE, DENSITY_CLASSES, colourDomain, densityDomain, densityScale, ramp, colourScale, neutralColour, sideExtent } from "./colour";

const lightness = (hex: string): number => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return 0.299 * (r ?? 0) + 0.587 * (g ?? 0) + 0.114 * (b ?? 0);
};
const hex = (css: string): string => {
  const [r, g, b] = (css.match(/\d+/g) ?? []).map(Number);
  return `#${[r, g, b].map((v) => (v ?? 0).toString(16).padStart(2, "0")).join("")}`;
};

describe("the square-root ramp (ADR 0038)", () => {
  it("spreads small shares and keeps the ends", () => {
    expect([ramp(0), ramp(0.25), ramp(1), ramp(4)]).toEqual([0, 0.5, 1, 1]);
  });
});

describe("colour domain (ADR 0030)", () => {
  it("lets each side reach its own extent", () => {
    // World 1950–2026 in shape: growth to +6.9% a year, decline to -1.4%.
    const values = [-0.014, -0.005, 0.01, 0.018, 0.03, 0.069];
    const [low, centre, high] = colourDomain(values, 0, 0.001);
    expect(centre).toBe(0);
    expect(low).toBeCloseTo(-0.014, 9);
    expect(high).toBeCloseTo(0.069, 9);
  });

  it("stops a side at its 98th percentile when a few outliers would wash it out", () => {
    const typical = Array.from({ length: 100 }, (_, i) => i + 1); // up to 100
    expect(sideExtent([...typical, 180])).toBe(180); // under 2 × 99: kept
    expect(sideExtent([...typical, 15_000])).toBe(99); // the 98th percentile
    expect(sideExtent([])).toBe(0);
  });

  it("keeps the short side at least a tenth of the long one, and above the floor", () => {
    const [low, , high] = colourDomain([-0.0001, 0.05], 0, 0.001);
    expect(high).toBeCloseTo(0.05, 9);
    expect(low).toBeCloseTo(-0.005, 9); // a tenth of 0.05, not -0.0001
    const [flatLow, , flatHigh] = colourDomain([0, Number.NaN], 0, 0.001);
    expect([flatLow, flatHigh]).toEqual([-0.001, 0.001]);
  });

  it("never reaches below what a measure can take", () => {
    const [low] = colourDomain([0, 1200], 0, 1, -100);
    expect(low).toBe(-100); // a tenth of +1,200% would be -120%
  });

  it("centres the index on 100", () => {
    const [low, centre, high] = colourDomain([90, 100, 150], 100, 1);
    expect([low, centre, high]).toEqual([90, 100, 150]);
  });
});

describe("colour scale", () => {
  const domain: [number, number, number] = [-0.01, 0, 0.04];

  it("is neutral at no change, orange below and purple above", () => {
    const scale = colourScale(domain, "continuous", "light");
    expect(scale.colour(0)).toBe(neutralColour("light"));
    const [r1, , b1] = (scale.colour(-0.01).match(/\d+/g) ?? []).map(Number);
    const [r2, , b2] = (scale.colour(0.04).match(/\d+/g) ?? []).map(Number);
    expect(r1).toBeGreaterThan(b1 ?? 0); // orange: more red than blue
    expect(b2).toBeGreaterThan(r2 ?? 0); // purple: more blue than red
  });

  it("gives each side its full range, so the short side is as strong at its end", () => {
    const scale = colourScale(domain, "continuous", "light");
    // A quarter of the way along each side: same step from neutral, in lightness.
    const neutral = lightness(neutralColour("light"));
    const down = neutral - lightness(hex(scale.colour(-0.0025)));
    const up = neutral - lightness(hex(scale.colour(0.01)));
    expect(Math.abs(down - up)).toBeLessThan(25);
  });

  it("gets darker away from no change on the light theme and lighter on the dark one", () => {
    const light = colourScale(domain, "continuous", "light");
    const dark = colourScale(domain, "continuous", "dark");
    expect(lightness(hex(light.colour(0.04)))).toBeLessThan(lightness(hex(light.colour(0.01))));
    expect(lightness(hex(dark.colour(0.04)))).toBeGreaterThan(lightness(hex(dark.colour(0.01))));
  });

  it("gives values beyond the domain the colour at its end", () => {
    const scale = colourScale(domain, "continuous", "dark");
    expect(scale.colour(1)).toBe(scale.colour(0.04));
    expect(scale.colour(-1)).toBe(scale.colour(-0.01));
  });

  it("has four classes on each side, split at no change", () => {
    const scale = colourScale(domain, "classed", "light");
    expect(scale.classes).toHaveLength(2 * CLASSES_PER_SIDE - 1);
    expect(scale.classes[CLASSES_PER_SIDE - 1]).toBe(0);
    // Equal steps of the square-root ramp: boundaries at 1/16, 4/16 and 9/16 of the side.
    expect(scale.classes.slice(CLASSES_PER_SIDE)).toEqual([0.0025, 0.01, 0.0225].map((v) => expect.closeTo(v, 12)));
    expect(scale.colour(0.003)).toBe(scale.colour(0.009));
    expect(scale.colour(0.009)).not.toBe(scale.colour(0.011));
    expect(scale.colour(-0.0001)).not.toBe(scale.colour(0.0001));
  });
});

describe("the density scale (ADR 0039)", () => {
  it("runs from the 2nd to the 98th percentile, with its middle at the geometric mean", () => {
    const values = Array.from({ length: 100 }, (_, i) => 10 ** (i / 33)); // 1 to ~1,000
    const [low, middle, high] = densityDomain([...values, 50_000, 0.01, Number.NaN, 0]);
    expect(low).toBeGreaterThan(1);
    expect(high).toBeLessThan(1_000);
    expect(middle).toBeCloseTo(Math.sqrt(low * high));
  });

  it("spans at least a tenfold range", () => {
    const [low, , high] = densityDomain([100, 110, 120, 130]);
    expect(high / low).toBeCloseTo(10);
  });

  it("colours equal ratios equally far apart, and clamps beyond the ends", () => {
    const scale = densityScale([1, 100, 10_000], "continuous", "light");
    expect(scale.log).toBe(true);
    expect(scale.colour(100)).not.toBe(scale.colour(10));
    expect(scale.colour(0.1)).toBe(scale.colour(1));
    expect(scale.colour(1e6)).toBe(scale.colour(10_000));
    expect(scale.classes).toEqual([]);
  });

  it("cuts a classed scale at equal steps of the logarithm", () => {
    const scale = densityScale([1, 100, 10_000], "classed", "light");
    expect(scale.classes).toHaveLength(DENSITY_CLASSES - 1);
    expect(scale.classes[3]).toBeCloseTo(100);
    expect(scale.colour(1.1)).toBe(scale.colour(2.9));
  });
});
