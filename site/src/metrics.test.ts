// The same cases as tests/test_metrics.py, so Python and TypeScript agree (SPEC section 9).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  absoluteChange,
  annualisedRate,
  decimalYear,
  index,
  metricValue,
  percentChange,
  relativeIndex,
  spansBreak,
} from "./metrics";

interface Case {
  p_base: number;
  p_comparison: number;
  base: number;
  comparison: number;
  base_date: string;
  comparison_date: string;
  national_index: number;
  index: number;
  percent_change: number;
  absolute_change: number;
  annualised: number | null;
  relative_index: number;
  spans_break: boolean;
}

const fixtures = JSON.parse(
  readFileSync(new URL("../../tests/fixtures/metrics_cases.json", import.meta.url), "utf-8"),
) as {
  tolerance: number;
  breaks: [number, number][];
  decimal_years: [string, number][];
  cases: Case[];
};
const breaks = fixtures.breaks.map(([before, after]) => ({ before, after }));
const close = (actual: number, expected: number) =>
  expect(Math.abs(actual - expected)).toBeLessThanOrEqual(fixtures.tolerance);

describe("shared metric cases", () => {
  it.each(fixtures.cases)("P_b=$p_base P_t=$p_comparison b=$base t=$comparison", (c) => {
    close(index(c.p_base, c.p_comparison), c.index);
    close(percentChange(c.p_base, c.p_comparison), c.percent_change);
    expect(absoluteChange(c.p_base, c.p_comparison)).toBe(c.absolute_change);
    const b = decimalYear(c.base_date);
    const t = decimalYear(c.comparison_date);
    const rate = annualisedRate(c.p_base, c.p_comparison, b, t);
    if (c.annualised === null) expect(rate).toBeNaN();
    else close(rate, c.annualised);
    close(relativeIndex(index(c.p_base, c.p_comparison), c.national_index), c.relative_index);
    expect(spansBreak(c.base, c.comparison, breaks)).toBe(c.spans_break);
  });
});

describe("decimal years", () => {
  it.each(fixtures.decimal_years)("%s", (refDate, expected) => {
    close(decimalYear(refDate), expected);
  });
});

describe("relative to Italy", () => {
  it("gives the relative index as the index", () => {
    close(metricValue("index", 1000, 1210, 2010, 2012, 110), 110);
  });
  it("gives the ratio of growth factors as the rate", () => {
    // Unit grows 10% a year, Italy 0%: relative rate 10%. Italy 21% over two years: 0%.
    close(metricValue("rate", 1000, 1210, 2010, 2012, 100), 0.1);
    close(metricValue("rate", 1000, 1210, 2010, 2012, 121), 0);
  });
  it("counts people beyond Italy's growth as the absolute change", () => {
    close(metricValue("absolute", 1000, 1210, 2010, 2012, 110), 100);
  });
});
