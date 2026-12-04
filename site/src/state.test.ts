import { describe, expect, it } from "vitest";
import { type AppState, decodeState, defaultState, encodeState } from "./state";

const YEARS = Array.from({ length: 25 }, (_, i) => 2002 + i);
const DEFAULTS = defaultState(YEARS, "en");

describe("URL state", () => {
  const states: AppState[] = [
    DEFAULTS,
    { base: 2010, comparison: 2003, level: "region", map: "cartogram", metric: "rate",
      relative: true, scale: "classed", lang: "it" },
    { base: 2026, comparison: 2026, level: "province", map: "choropleth", metric: "absolute",
      relative: false, scale: "continuous", lang: "en" },
  ];

  it.each(states)("round-trips %o", (state) => {
    expect(decodeState(encodeState(state), YEARS, DEFAULTS)).toEqual(state);
  });

  it("falls back to the defaults for missing or invalid values", () => {
    expect(decodeState("b=1850&level=municipality&metric=x", YEARS, DEFAULTS)).toEqual(DEFAULTS);
  });

  it("starts from the first year to the latest", () => {
    expect([DEFAULTS.base, DEFAULTS.comparison]).toEqual([2002, 2026]);
  });
});
