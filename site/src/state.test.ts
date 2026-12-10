import { describe, expect, it } from "vitest";
import { type AppState, decodeScope, decodeState, defaultState, encodeState, switchScope } from "./state";

const ITALY = { years: Array.from({ length: 25 }, (_, i) => 2002 + i), levels: ["region", "province"] };
const WORLD = { years: Array.from({ length: 77 }, (_, i) => 1950 + i), levels: ["country"] };
const EUROPE = { years: Array.from({ length: 12 }, (_, i) => 2014 + i), levels: ["country", "nuts2", "nuts3"] };
const DEFAULTS = defaultState("italy", ITALY, "en");

describe("URL state", () => {
  const states: AppState[] = [
    DEFAULTS,
    { scope: "italy", base: 2010, comparison: 2003, level: "region", map: "cartogram", metric: "rate",
      relative: true, scale: "classed", lang: "it" },
    { scope: "italy", base: 2026, comparison: 2026, level: "province", map: "choropleth",
      metric: "absolute", relative: false, scale: "continuous", lang: "en" },
  ];

  it.each(states)("round-trips %o", (state) => {
    const query = encodeState(state);
    expect(decodeScope(query)).toBe(state.scope);
    expect(decodeState(query, ITALY, DEFAULTS)).toEqual(state);
  });

  it("round-trips a world view", () => {
    const world: AppState = { ...defaultState("world", WORLD, "it"), base: 1950, metric: "rate" };
    const query = encodeState(world);
    expect(decodeScope(query)).toBe("world");
    expect(decodeState(query, WORLD, defaultState("world", WORLD, "en"))).toEqual(world);
  });

  it("falls back to the defaults for missing or invalid values", () => {
    expect(decodeState("b=1850&level=municipality&metric=x", ITALY, DEFAULTS)).toEqual(DEFAULTS);
  });

  it("opens Italy for links made before there were other maps", () => {
    expect(decodeScope("b=2002&t=2026&level=province")).toBe("italy");
    expect(decodeScope("scope=mars")).toBe("italy");
  });

  it("starts from the first year to the latest, at the scope's default level", () => {
    expect([DEFAULTS.base, DEFAULTS.comparison, DEFAULTS.level]).toEqual([2002, 2026, "province"]);
    expect(defaultState("europe", EUROPE, "en").level).toBe("nuts2");
    expect(defaultState("world", WORLD, "en").level).toBe("country");
  });
});

describe("switching scope", () => {
  it("keeps years that exist in the new scope, the closest level and the other settings", () => {
    const italy: AppState = { ...DEFAULTS, base: 2015, comparison: 2020, map: "cartogram", lang: "it" };
    const europe = switchScope(italy, "europe", EUROPE);
    expect(europe).toEqual({ ...italy, scope: "europe", level: "nuts3" });
    expect(switchScope({ ...italy, level: "region" }, "europe", EUROPE).level).toBe("nuts2");
  });

  it("moves each year to the nearest one the new scope has", () => {
    const world = switchScope({ ...DEFAULTS, base: 1950, comparison: 2026, scope: "world" }, "europe", EUROPE);
    expect([world.base, world.comparison]).toEqual([2014, 2025]);
  });

  it("uses the new scope's default level when there is no close one", () => {
    const world = switchScope({ ...DEFAULTS, level: "nuts3", scope: "europe" }, "world", WORLD);
    expect(world.level).toBe("country");
  });
});
