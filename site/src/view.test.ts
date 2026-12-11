import { describe, expect, it } from "vitest";
import { PopulationTable, type PopulationFile, type UnitFeature } from "./data";
import { LAYERS, type LayerSpec } from "./layers";
import { defaultState } from "./state";
import { colourScaleFor, drawnFeatures, layerExists, unitViews, yearsForScale, yearsOnSide, type LayerData } from "./view";

function layer(id: string, years: number[], units: Record<string, number[]>, codes?: Record<string, string>): LayerData {
  const spec = LAYERS.find((l) => l.id === id) as LayerSpec;
  const file: PopulationFile = {
    format: 2,
    scope: spec.scope,
    scheme: "test",
    reference_version: "2026",
    levels: [spec.level],
    observations: years.map((year) => ({ year, ref_date: `${year}-01-01`, concept: "resident", series: "s", flags: [] })),
    breaks: [],
    units: Object.entries(units).map(([uid, values]) => ({ id: uid, level: spec.level, values })),
  };
  const features = Object.keys(units).map(
    (uid): UnitFeature => ({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [] },
      properties: { unit_id: uid, code: codes?.[uid] ?? uid, name: uid, parent: "", cx: 0, cy: 0 },
    }),
  );
  return { spec, table: new PopulationTable(file), features };
}

describe("years the colour scale is fitted to (ADR 0027)", () => {
  const years = [1951, 1961, 2002, 2014, 2026];

  it("takes the base year and the years after it when comparing forwards", () => {
    expect(yearsOnSide(years, 2014, 2026)).toEqual([2014, 2026]);
    expect(yearsOnSide(years, 2014, 2014)).toEqual([2014, 2026]);
  });

  it("takes the base year and the years before it when comparing backwards", () => {
    expect(yearsOnSide(years, 2014, 1961)).toEqual([1951, 1961, 2002, 2014]);
  });
});

describe("years the growth rate's colour scale is fitted to (ADR 0030)", () => {
  const years = Array.from({ length: 12 }, (_, i) => 2014 + i);

  it("leaves out periods under five years, whose rates are extreme", () => {
    expect(yearsForScale(years, 2014, 2025, "rate")).toEqual(years.filter((y) => y >= 2019));
    expect(yearsForScale(years, 2014, 2025, "percent")).toEqual(years);
  });

  it("keeps them when the chosen period is that short", () => {
    expect(yearsForScale(years, 2014, 2016, "rate")).toEqual(years.filter((y) => y >= 2016));
  });
});

describe("one colour scale for every layer (ADR 0030)", () => {
  const world = layer("world:country", [1951, 2014, 2026], { IT: [100, 120, 121], NE: [100, 300, 400] });
  const provinces = layer("italy:province", [1951, 2014, 2026], { a: [10, 12, 11], b: [10, 11, 12] });
  const state = { ...defaultState([1951, 2014, 2026], "en"), base: 2014, comparison: 2026, metric: "percent" as const };

  it("spans the units of every layer, each side on its own", () => {
    const scale = colourScaleFor([world, provinces], state, "light");
    const [low, centre, high] = scale.domain;
    expect(centre).toBe(0);
    // NE +33.3% is the largest growth, province a -8.3% the largest decline.
    expect(high).toBeCloseTo(33.333, 2);
    expect(low).toBeCloseTo(-8.333, 2);
  });

  it("is not stretched by the decades before the base year", () => {
    const forwards = colourScaleFor([world, provinces], state, "light").domain;
    const backwards = colourScaleFor([world, provinces], { ...state, comparison: 1951 }, "light").domain;
    expect(forwards).not.toEqual(backwards);
    expect(backwards[0]).toBeCloseTo(-66.667, 2); // NE: 1951 is a third of 2014
  });

  it("leaves out a layer that does not cover the period", () => {
    const europe = layer("europe:nuts2", [2014, 2026], { DE: [100, 50] });
    expect(layerExists(europe, 1951, 2026)).toBe(false);
    const old = colourScaleFor([world, europe], { ...state, base: 1951 }, "light").domain;
    // Europe's -50% is left out: no decline anywhere, so the short side is
    // a tenth of the world's largest growth (+300%).
    expect(old[0]).toBeCloseTo(-30, 6);
  });
});

describe("colours fitted to a story's region (ADR 0037)", () => {
  it("counts only the region's units", () => {
    const world = layer("world:country", [2014, 2026], { a: [100, 110], b: [100, 400] }, { a: "NGA", b: "QAT" });
    const state = { ...defaultState([2014, 2026], "en"), comparison: 2026, metric: "percent" as const };
    expect(colourScaleFor([world], state, "light").domain[2]).toBeCloseTo(300, 6);
    expect(colourScaleFor([world], { ...state, fit: "africa" }, "light").domain[2]).toBeCloseTo(10, 6);
  });
});

describe("Italy in the Europe layers", () => {
  it("leaves out Europe's Italian units where Italy's own layer exists", () => {
    const europe = layer("europe:nuts2", [2014], { it: [1], de: [1] }, { it: "ITC4", de: "DE21" });
    const kept = drawnFeatures(europe, () => true).map((f) => f.properties.code);
    expect(kept).toEqual(["DE21"]);
    expect(drawnFeatures(europe, (s) => s.scope !== "italy")).toHaveLength(2);
  });

  it("measures a unit relative to the world when asked", () => {
    const world = layer("world:country", [2014, 2026], { A: [100, 110], B: [100, 90] });
    const state = { ...defaultState([2014, 2026], "en"), comparison: 2026, metric: "index" as const, relative: true };
    const units = unitViews(world, state, () => true, world);
    // The world as a whole did not change, so relative equals plain.
    expect(units.map((u) => Math.round(u.value))).toEqual([110, 90]);
  });
});
