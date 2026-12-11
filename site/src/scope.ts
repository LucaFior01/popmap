// The three sources the map is built from (ADR 0020): the world by country
// (UN), Europe by NUTS region (Eurostat) and Italy by region and province
// (ISTAT). Since ADR 0029 they are layers of one map rather than separate
// maps; their layers are listed in layers.ts.

export type Scope = "world" | "europe" | "italy";

export const SCOPES: readonly Scope[] = ["world", "europe", "italy"];

/** The level of each scope that the population cartogram shows (ADR 0029). */
/** The next wider place: where the population cartogram goes when a place has no figures for the period. */
export const WIDER_PLACE: Record<Scope, Scope | null> = { italy: "europe", europe: "world", world: null };

export const POPULATION_LEVEL: Record<Scope, string> = {
  world: "country",
  europe: "nuts2",
  italy: "province",
};
