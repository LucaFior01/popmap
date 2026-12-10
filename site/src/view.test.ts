import { describe, expect, it } from "vitest";
import { PopulationTable, type PopulationFile, type UnitFeature } from "./data";
import { defaultState } from "./state";
import { deviationForBase, yearsOnSide } from "./view";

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

describe("deviationForBase", () => {
  // Unit a grows tenfold from 1951 to 2014, then by 10% to 2026.
  const file: PopulationFile = {
    format: 2,
    scope: "italy",
    scheme: "istat",
    reference_version: "2026-01-01",
    levels: ["province"],
    observations: [1951, 2014, 2026].map((year) => ({
      year,
      ref_date: `${year}-01-01`,
      concept: "resident" as const,
      series: "s",
      flags: [],
    })),
    breaks: [],
    units: [
      { id: "a", level: "province", values: [100, 1000, 1100] },
      { id: "b", level: "province", values: [500, 500, 450] },
    ],
  };
  const table = new PopulationTable(file);
  const features = ["a", "b"].map(
    (id): UnitFeature => ({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [] },
      properties: { unit_id: id, code: id, name: id, parent: "", cx: 0, cy: 0 },
    }),
  );
  const options = { years: table.years, levels: ["province"] };
  const state = { ...defaultState("italy", options, "en"), metric: "percent" as const, base: 2014 };

  it("is not stretched by the decades before the base year", () => {
    const forwards = deviationForBase(table, features, { ...state, comparison: 2026 }, table.years);
    expect(forwards).toBeCloseTo(10, 6); // a: +10%, b: -10%
  });

  it("covers the decades before the base year when the slider is there", () => {
    const backwards = deviationForBase(table, features, { ...state, comparison: 1951 }, table.years);
    expect(backwards).toBeCloseTo(90, 6); // a: 1951 is -90% of 2014
  });
});
