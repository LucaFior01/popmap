import { describe, expect, it } from "vitest";
import { PopulationTable, type PopulationFile, type UnitFeature } from "./data";
import { totalIndex } from "./view";

const FILE: PopulationFile = {
  format: 2,
  scope: "europe",
  scheme: "nuts",
  reference_version: "2024",
  levels: ["nuts3"],
  observations: [
    { year: 2014, ref_date: "2014-01-01", concept: "resident", series: "s", flags: [] },
    { year: 2015, ref_date: "2015-01-01", concept: "resident", series: "s", flags: ["estimate"] },
    { year: 2016, ref_date: "2016-01-01", concept: "resident", series: "s", flags: [] },
  ],
  breaks: [],
  units: [
    { id: "a", level: "nuts3", values: [100, 110, 121], flags: { "2": ["break"] } },
    { id: "b", level: "nuts3", values: [50, null, 40] },
  ],
};

const feature = (id: string): UnitFeature => ({
  type: "Feature",
  geometry: { type: "Polygon", coordinates: [] },
  properties: { unit_id: id, code: id, name: id, parent: "", cx: 0, cy: 0 },
});

describe("population table, format 2", () => {
  const table = new PopulationTable(FILE);

  it("reads values by unit and year, with gaps as undefined", () => {
    expect(table.years).toEqual([2014, 2015, 2016]);
    expect(table.get("a", 2015)).toBe(110);
    expect(table.get("b", 2015)).toBeUndefined();
    expect(table.get("b", 1999)).toBeUndefined();
    expect(table.get("zz", 2014)).toBeUndefined();
  });

  it("combines the flags of the date and of the unit", () => {
    expect(table.flags("a", 2015)).toEqual(["estimate"]);
    expect(table.flags("a", 2016)).toEqual(["break"]);
    expect(table.yearsFlagged("estimate")).toEqual([2015]);
    expect(table.unitBreaks("a", 2014, 2016)).toEqual([2016]);
    expect(table.unitBreaks("a", 2016, 2016)).toEqual([]);
  });

  it("takes the time of 1 January observations to be the year", () => {
    expect(table.time(2015)).toBe(2015);
  });

  it("takes the time of a census day as a fraction of its year", () => {
    const census = new PopulationTable({
      ...FILE,
      observations: [
        { year: 1951, ref_date: "1951-11-04", concept: "resident", series: "census", flags: [] },
        ...FILE.observations,
      ],
    });
    expect(census.time(1951)).toBeCloseTo(1951 + 307 / 365, 9);
  });
});

describe("total for 'relative to'", () => {
  const table = new PopulationTable(FILE);

  it("counts only units with a figure in both years", () => {
    // 2014 to 2015: b has no 2015 figure, so the total is a alone.
    expect(totalIndex(table, [feature("a"), feature("b")], 2014, 2015)).toBeCloseTo(110);
    // 2014 to 2016: (121 + 40) / (100 + 50) × 100.
    expect(totalIndex(table, [feature("a"), feature("b")], 2014, 2016)).toBeCloseTo((161 / 150) * 100);
  });
});
