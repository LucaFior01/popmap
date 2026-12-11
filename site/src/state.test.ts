import { describe, expect, it } from "vitest";
import { type AppState, decodeState, defaultState, encodeState } from "./state";

const YEARS = Array.from({ length: 77 }, (_, i) => 1950 + i);
const DEFAULTS = defaultState(YEARS, "en");

describe("URL state", () => {
  const states: AppState[] = [
    DEFAULTS,
    { base: 2003, comparison: 2010, map: "choropleth", metric: "percent", relative: true, corrections: true, scale: "classed",
      lang: "it", focus: "italy", view: { lon: 12.5, lat: 42, zoom: 12.25 }, fit: "south" },
    { base: 1951, comparison: 2026, map: "population", metric: "index", relative: false, corrections: false,
      scale: "continuous", lang: "en", focus: "europe", view: null, fit: null },
  ];

  it.each(states)("round-trips %o", (state) => {
    expect(decodeState(encodeState(state), YEARS, DEFAULTS)).toEqual(state);
  });

  it("opens a link to the removed change cartogram as the population cartogram (ADR 0032)", () => {
    expect(decodeState("map=cartogram", YEARS, DEFAULTS).map).toBe("population");
  });

  it("falls back to the defaults for missing or invalid values", () => {
    expect(decodeState("b=1850&metric=x&v=1,2&scope=mars", YEARS, DEFAULTS)).toEqual(DEFAULTS);
  });

  it("opens links from before the continuous map on the place they named", () => {
    const old = decodeState("scope=italy&b=2002&t=2026&level=province", YEARS, DEFAULTS);
    expect([old.focus, old.view, old.base, old.comparison]).toEqual(["italy", null, 2002, 2026]);
  });

  it("swaps the years of a link that compared backwards (ADR 0037)", () => {
    const old = decodeState("b=2010&t=2003", YEARS, DEFAULTS);
    expect([old.base, old.comparison]).toEqual([2003, 2010]);
  });

  it("ignores an unknown fitted region", () => {
    expect(decodeState("fit=mars", YEARS, DEFAULTS).fit).toBeNull();
  });

  it("opens old links with the absolute measure on the default measure", () => {
    expect(decodeState("metric=absolute", YEARS, DEFAULTS).metric).toBe("rate");
  });

  it("starts on the growth rate from 2014 to 2025, which every layer has", () => {
    expect([DEFAULTS.base, DEFAULTS.comparison, DEFAULTS.metric]).toEqual([2014, 2025, "rate"]);
  });
});
