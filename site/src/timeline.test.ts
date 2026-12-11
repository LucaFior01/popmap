import { describe, expect, it } from "vitest";
import { decadeTicks, playPace, fractionOf, slidePeriod, stepYear, yearAtFraction } from "./timeline";

const ALL = Array.from({ length: 77 }, (_, i) => 1950 + i); // 1950–2026
const GAPPY = [1951, 1961, 1971, 2002, 2003, 2004];

describe("the period timeline (ADR 0037)", () => {
  it("places years by their value, so gaps in the data show as gaps", () => {
    expect(fractionOf(ALL, 1950)).toBe(0);
    expect(fractionOf(ALL, 2026)).toBe(1);
    expect(fractionOf(GAPPY, 1971)).toBeCloseTo(20 / 53, 9);
  });

  it("snaps a position to the nearest year with data", () => {
    expect(yearAtFraction(ALL, 0.5)).toBe(1988);
    expect(yearAtFraction(GAPPY, 0.6)).toBe(1971); // 1982.8 is nearer 1971 than 2002
    expect(yearAtFraction(ALL, -3)).toBe(1950);
  });

  it("steps a handle through the years, never past the other handle", () => {
    expect(stepYear(ALL, 2000, 1, 1950, 2026)).toBe(2001);
    expect(stepYear(ALL, 2000, 10, 1950, 2005)).toBe(2005);
    expect(stepYear(GAPPY, 1971, 1, 1951, 2004)).toBe(2002);
  });

  it("slides a period without changing its length, stopping at the ends", () => {
    expect(slidePeriod(ALL, 1951, 1971, 10)).toEqual([1961, 1981]);
    expect(slidePeriod(ALL, 1951, 1971, 100)).toEqual([2006, 2026]);
    expect(slidePeriod(ALL, 1951, 1971, -100)).toEqual([1950, 1970]);
  });

  it("marks the decades", () => {
    expect(decadeTicks(ALL)).toEqual([1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020]);
  });

  it("plays a few census steps slowly and a long yearly run quickly", () => {
    expect(playPace(3)).toEqual({ stepMs: 2200, tweenMs: 900 });
    expect(playPace(24)).toEqual({ stepMs: 667, tweenMs: 367 });
    expect(playPace(73).stepMs).toBe(300);
  });
});
