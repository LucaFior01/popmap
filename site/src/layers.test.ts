import { describe, expect, it } from "vitest";
import {
  LAYERS,
  TIER_FADE,
  coversPeriod,
  layerOpacities,
  placeOf,
  replacedByItaly,
  tierOpacity,
  type LayerSpec,
} from "./layers";

const byId = (id: string): LayerSpec => LAYERS.find((l) => l.id === id) as LayerSpec;
const all = () => true;

describe("detail layers (ADR 0029)", () => {
  it("always shows the world and fades the others in with the zoom", () => {
    expect(tierOpacity(0, 10)).toBe(1);
    expect(tierOpacity(1, TIER_FADE[1][0])).toBe(0);
    expect(tierOpacity(1, TIER_FADE[1][1])).toBe(1);
    expect(tierOpacity(2, TIER_FADE[1][1])).toBe(0);
    const middle = tierOpacity(2, (TIER_FADE[2][0] + TIER_FADE[2][1]) / 2);
    expect(middle).toBeCloseTo(0.5, 6);
  });

  it("draws coarse layers first and Italy over Europe within a tier", () => {
    const ids = LAYERS.map((l) => l.id);
    expect(ids.indexOf("italy:region")).toBeGreaterThan(ids.indexOf("europe:nuts2"));
    expect(ids.indexOf("europe:nuts3")).toBeGreaterThan(ids.indexOf("italy:region"));
    expect(ids[0]).toBe("world:country");
  });

  it("shows a layer only if its source covers both years", () => {
    const europe = Array.from({ length: 12 }, (_, i) => 2014 + i);
    expect(coversPeriod(europe, 2014, 2025)).toBe(true);
    expect(coversPeriod(europe, 1951, 2025)).toBe(false);
    const italy = [1951, 1961, 1971, 1981, 1991, 2001, 2002, 2025];
    expect(coversPeriod(italy, 1951, 1991)).toBe(true);
    expect(coversPeriod(italy, 1950, 1980)).toBe(false);
  });

  it("keeps a missing layer hidden at every zoom, so the one below shows", () => {
    const noEurope = (l: LayerSpec) => l.scope !== "europe";
    const opacities = layerOpacities(noEurope, 5000);
    expect(opacities.get("europe:nuts3")).toBe(0);
    expect(opacities.get("italy:province")).toBe(1);
    expect(opacities.get("world:country")).toBe(1);
  });

  it("leaves Europe's Italian units out where Italy's own layer of that tier exists", () => {
    expect(replacedByItaly(byId("europe:nuts2"), "ITC4", all)).toBe(true);
    expect(replacedByItaly(byId("europe:nuts2"), "DE21", all)).toBe(false);
    expect(replacedByItaly(byId("europe:nuts3"), "ITC4C", (l) => l.scope !== "italy")).toBe(false);
  });

  it("names where the view is for the World / Europe / Italy buttons", () => {
    expect(placeOf([12.5, 42], 300)).toBe("world");
    expect(placeOf([12.5, 42], 600)).toBe("europe");
    expect(placeOf([12.5, 42], 2000)).toBe("italy");
    expect(placeOf([2.3, 48.9], 2000)).toBe("europe");
    expect(placeOf([-74, 40.7], 2000)).toBe("world");
  });
});
