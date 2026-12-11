import { describe, expect, it } from "vitest";
import { PopulationTable, type PopulationFile, type UnitFeature } from "./data";
import { LAYERS, type LayerSpec } from "./layers";
import { defaultState } from "./state";
import { EU27, colourScaleFor, referenceIndex, relativeReference, drawnFeatures, hasBreak, layerExists, periodPopulations, unitViews, yearsForScale, yearsOnSide, type LayerData } from "./view";

function layer(
  id: string,
  years: number[],
  units: Record<string, number[]>,
  codes?: Record<string, string>,
  areas?: Record<string, number>,
): LayerData {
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
  return { spec, table: new PopulationTable(file), features, ...(areas ? { areas } : {}) };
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
    const units = unitViews(world, state, () => true, relativeReference([world], state));
    // The world as a whole did not change, so relative equals plain.
    expect(units.map((u) => Math.round(u.value))).toEqual([110, 90]);
  });
});

describe("leaving ISTAT's census and registry corrections out (ADR 0036)", () => {
  // 1,000 people in 2019, 1,040 in 2021, of which +30 were corrections in 2020 and +5 in 2021.
  const file: PopulationFile = {
    format: 2,
    scope: "italy",
    scheme: "istat",
    reference_version: "2026-01-01",
    levels: ["province"],
    observations: [2019, 2020, 2021].map((year) => ({ year, ref_date: `${year}-01-01`, concept: "resident", series: "posas", flags: [] })),
    breaks: [],
    units: [
      { id: "p", level: "province", values: [1000, 1030, 1040], corrections: [0, 30, 35], flags: { "1": ["break"] } },
      { id: "q", level: "province", values: [500, 495, 490] },
    ],
  };
  const table = new PopulationTable(file);

  it("takes the period's corrections off the later date, in either direction", () => {
    expect(table.correctionsBetween("p", 2019, 2021)).toBe(35);
    expect(table.correctionsBetween("p", 2021, 2020)).toBe(5);
    expect(periodPopulations(table, "p", 2019, 2021, true)).toEqual([1000, 1005]);
    expect(periodPopulations(table, "p", 2021, 2019, true)).toEqual([1005, 1000]);
    expect(periodPopulations(table, "p", 2019, 2021, false)).toEqual([1000, 1040]);
    expect(periodPopulations(table, "q", 2019, 2021, true)).toEqual([500, 490]);
  });

  it("keeps index(b, t) × index(t, b) = 100²", () => {
    const [b1, t1] = periodPopulations(table, "p", 2019, 2021, true) ?? [Number.NaN, Number.NaN];
    const [b2, t2] = periodPopulations(table, "p", 2021, 2019, true) ?? [Number.NaN, Number.NaN];
    expect(((t1 / b1) * 100 * (t2 / b2) * 100)).toBeCloseTo(10_000, 9);
  });

  it("marks a break only while the corrections are counted", () => {
    const state = { ...defaultState([2019, 2020, 2021], "en"), base: 2019, comparison: 2021 };
    expect(hasBreak(table, "p", state)).toBe(true);
    expect(hasBreak(table, "p", { ...state, corrections: true })).toBe(false);
    expect(hasBreak(table, "p", { ...state, base: 2020 })).toBe(false);
    expect(hasBreak(table, "q", state)).toBe(false);
  });
});

describe("population density (ADR 0039)", () => {
  const years = [2000, 2020];
  const world = layer("world:country", years, { A: [100, 200], B: [10, 10], C: [5, 5] }, undefined, { A: 2, B: 10 });
  const state = { ...defaultState(years, "en"), base: 2000, comparison: 2020, metric: "density" as const, relative: true };

  it("is the comparison year's population over the area, whatever the base year", () => {
    const views = unitViews(world, state, () => true, relativeReference([world], state));
    expect(views.find((u) => u.unitId === "A")?.value).toBe(100);
    expect(views.find((u) => u.unitId === "B")?.value).toBe(1);
  });

  it("has no data without an area, and never shows series breaks", () => {
    const c = unitViews(world, state, () => true, relativeReference([world], state)).find((u) => u.unitId === "C");
    expect(c?.hasData).toBe(false);
    expect(c?.broken).toBe(false);
  });

  it("uses a logarithmic scale, ignoring 'relative to the world'", () => {
    const scale = colourScaleFor([world], state, "light");
    expect(scale.log).toBe(true);
    expect(scale.domain[0]).toBeGreaterThan(0);
  });
});

describe("what 'relative to' compares with (ADR 0040)", () => {
  const years = [2014, 2024];
  const world = layer("world:country", years, { W1: [100, 150], W2: [100, 50] });
  const europe = layer("europe:nuts2", years, { de: [100, 110], tr: [100, 200] }, { de: "DE21", tr: "TR10" });
  const italy = layer("italy:region", years, { r1: [100, 90], r2: [300, 290] });
  const layers = [world, europe, italy];
  const base = { ...defaultState(years, "en"), base: 2014, comparison: 2024, metric: "index" as const, relative: true };

  it("is Italy when Italy is in focus", () => {
    const reference = relativeReference(layers, { ...base, focus: "italy" });
    expect(reference?.name).toBe("italy");
    expect(referenceIndex(reference, base)).toBeCloseTo(95);
    // A region that fell 10% while Italy fell 5% is below Italy.
    const r1 = unitViews(italy, { ...base, focus: "italy" }, () => true, reference).find((u) => u.unitId === "r1");
    expect(r1?.value).toBeCloseTo((90 / 95) * 100);
  });

  it("is the EU's members when Europe is in focus, leaving out candidates like Turkey", () => {
    expect(EU27.has("TR")).toBe(false);
    const reference = relativeReference(layers, { ...base, focus: "europe" });
    expect(reference?.name).toBe("eu");
    expect(referenceIndex(reference, base)).toBeCloseTo(110);
  });

  it("is the world otherwise, or when the focus has no figures for the period", () => {
    expect(relativeReference(layers, { ...base, focus: "world" })?.name).toBe("world");
    expect(relativeReference(layers, { ...base, focus: "italy", base: 1990 })?.name).toBe("world");
  });
});
