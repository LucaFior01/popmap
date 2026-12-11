// Loading one scope's files from site/data/<scope>/ (ADRs 0020, 0024), and
// looking populations up by unit and year. The site reads nothing else:
// it never calls ISTAT, Eurostat or the UN (SPEC section 2).

import type { Feature, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import { presimplify, simplify, sphericalTriangleArea } from "topojson-simplify";
import type { GeometryCollection, Topology } from "topojson-specification";
import { decimalYear, type SeriesBreak } from "./metrics";
import type { Scope } from "./scope";

/** One time point of a scope (ADR 0024): every unit's values are aligned with this list. */
export interface Observation {
  year: number; // the label on the slider; unique within a scope
  ref_date: string; // ISO date the figures refer to
  concept: string; // resident, legal or present
  series: string;
  flags: string[]; // flags shared by every unit on this date (estimate, projection, …)
}

export interface UnitRecord {
  id: string;
  level: string;
  values: (number | null)[]; // null: no figure for that observation
  flags?: Record<string, string[]>; // this unit's own flags, keyed by observation position
  // ISTAT's census and registry corrections made since the first observation,
  // at each observation (ADR 0036); missing where they are all zero or unknown.
  corrections?: number[];
}

export interface BreakNote extends SeriesBreak {
  en: string;
  it: string;
}

export interface PopulationFile {
  format: 2;
  scope: Scope;
  scheme: string;
  reference_version: string;
  levels: string[]; // map levels, coarsest first
  observations: Observation[];
  breaks: BreakNote[];
  units: UnitRecord[];
}

export interface UnitProperties {
  unit_id: string;
  code: string;
  name: string;
  name_en?: string | null;
  name_it?: string | null;
  parent: string;
  cx: number; // area centroid, degrees east (computed by the pipeline in a projected system)
  cy: number; // area centroid, degrees north
}

export type UnitFeature = Feature<Polygon | MultiPolygon, UnitProperties>;

export interface DownloadRecord {
  url: string;
  retrieved_at: string;
  size_bytes: number;
  sha256: string;
}

export interface ValidationCheck {
  name: string;
  summary: string;
}

export interface Manifest {
  generated: string;
  scope: Scope;
  reference_geography: { scheme: string; version: string; nuts_version: string };
  population_concept: string;
  sources: { name: string; url: string; licence: string }[];
  not_shown: { code: string; name: string; reason: string }[];
  validation: {
    checks: ValidationCheck[];
    eurostat_updated?: string;
    eurostat_years?: string;
  };
  downloads: DownloadRecord[];
}

/** Populations by unit and year, with the flags that apply to each figure. */
export class PopulationTable {
  readonly years: number[];
  private readonly position = new Map<number, number>();
  private readonly units = new Map<string, UnitRecord>();

  constructor(private readonly file: PopulationFile) {
    this.years = file.observations.map((o) => o.year);
    this.years.forEach((year, i) => this.position.set(year, i));
    for (const unit of file.units) this.units.set(unit.id, unit);
  }

  /** The population of a unit in `year`, or undefined where the source has no figure. */
  get(unitId: string, year: number): number | undefined {
    const i = this.position.get(year);
    if (i === undefined) return undefined;
    return this.units.get(unitId)?.values[i] ?? undefined;
  }

  /**
   * The time of `year`'s observation, in years, for the annualised rate:
   * its exact date as a decimal year (ADR 0015). 1 January gives the year
   * itself; the census of 4 November 1951 gives 1951.84.
   */
  time(year: number): number {
    const observation = this.observation(year);
    return observation === undefined ? year : decimalYear(observation.ref_date);
  }

  /** The observation of `year`. */
  observation(year: number): Observation | undefined {
    const i = this.position.get(year);
    return i === undefined ? undefined : this.file.observations[i];
  }

  /** Flags of one figure: those of its date and the unit's own. */
  flags(unitId: string, year: number): string[] {
    const i = this.position.get(year);
    if (i === undefined) return [];
    const shared = this.file.observations[i]?.flags ?? [];
    const own = this.units.get(unitId)?.flags?.[String(i)] ?? [];
    return [...shared, ...own];
  }

  /** Years after `low` up to and including `high` in which the unit's own series has a break. */
  unitBreaks(unitId: string, low: number, high: number): number[] {
    return this.years.filter(
      (year) => year > low && year <= high && this.flags(unitId, year).includes("break"),
    );
  }

  /** True if the source reports census and registry corrections (ISTAT, ADR 0036). */
  get hasCorrections(): boolean {
    return this.file.units.some((unit) => unit.corrections !== undefined);
  }

  /**
   * The census and registry corrections a unit's figures took between two
   * years, in either order (ADR 0036): 0 where the source reports none.
   */
  correctionsBetween(unitId: string, a: number, b: number): number {
    const corrections = this.units.get(unitId)?.corrections;
    const [i, j] = [this.position.get(Math.min(a, b)), this.position.get(Math.max(a, b))];
    if (corrections === undefined || i === undefined || j === undefined) return 0;
    return (corrections[j] ?? 0) - (corrections[i] ?? 0);
  }

  /** Years whose observation carries `flag` for every unit (estimate, projection). */
  yearsFlagged(flag: string): number[] {
    return this.file.observations.filter((o) => o.flags.includes(flag)).map((o) => o.year);
  }
}

/** Each unit's area, measured by the pipeline from full-resolution boundaries (`popmap areas`, ADR 0039). */
export interface AreasFile {
  format: 1;
  unit: "km2";
  source: { name: string; url: string };
  levels: Record<string, Record<string, number>>; // level → unit code → km²
}

export interface SiteData {
  scope: Scope;
  population: PopulationFile;
  table: PopulationTable;
  units: Record<string, UnitFeature[]>; // by level
  /** The same shapes with detail under a pixel at a continent's zoom removed, by level (ADR 0029). */
  coarse: Record<string, UnitFeature[]>;
  manifest: Manifest;
  areas: AreasFile;
}

/**
 * The smallest triangle kept in the coarse shapes, in steradians: about a
 * third of a square pixel at 3,000 pixels per radian, the zoom up to which
 * the map draws them (map.ts). Drawing fewer points keeps zooming smooth;
 * closer in, the full shapes are drawn.
 */
export const COARSE_WEIGHT = 4e-8;

// Vite gives every data file a URL with a content hash; this maps the file's
// path in the repository ("../data/world/population.json") to that URL.
const FILE_URLS = import.meta.glob<string>("../data/*/*.json", {
  query: "?url",
  import: "default",
  eager: true,
});

/** The URL of a file in site/data/<scope>/, as Vite publishes it. */
export function dataFileUrl(scope: Scope, name: string): string {
  const url = FILE_URLS[`../data/${scope}/${name}`];
  if (url === undefined) throw new Error(`No file site/data/${scope}/${name}`);
  return url;
}

/** Download a JSON file, failing clearly on an HTTP error. */
export async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Could not load ${url}: HTTP ${response.status}`);
  return (await response.json()) as T;
}

function unitsOf(topology: Topology): UnitFeature[] {
  const units = topology.objects["units"] as GeometryCollection<UnitProperties>;
  const collection = feature(topology, units);
  return collection.features as UnitFeature[];
}

/**
 * The shapes with small detail removed (Visvalingam's method, by the area
 * of the triangle each point makes with its neighbours, on the sphere).
 * Shared borders are simplified once, so neighbours still meet.
 */
function coarseUnitsOf(topology: Topology): UnitFeature[] {
  // The simplify package types topologies slightly differently from the client's.
  const weighted = presimplify(topology as Parameters<typeof presimplify>[0], sphericalTriangleArea);
  return unitsOf(simplify(weighted, COARSE_WEIGHT) as Topology);
}

const loaded = new Map<Scope, Promise<SiteData>>();

async function load(scope: Scope): Promise<SiteData> {
  const [population, manifest, areas] = await Promise.all([
    getJson<PopulationFile>(dataFileUrl(scope, "population.json")),
    getJson<Manifest>(dataFileUrl(scope, "manifest.json")),
    getJson<AreasFile>(dataFileUrl(scope, "areas.json")),
  ]);
  const topologies = await Promise.all(
    population.levels.map((level) => getJson<Topology>(dataFileUrl(scope, `${level}.topo.json`))),
  );
  const units: Record<string, UnitFeature[]> = {};
  const coarse: Record<string, UnitFeature[]> = {};
  population.levels.forEach((level, i) => {
    const topology = topologies[i];
    if (topology === undefined) return;
    units[level] = unitsOf(topology);
    coarse[level] = coarseUnitsOf(topology);
  });
  return { scope, population, table: new PopulationTable(population), units, coarse, manifest, areas };
}

/** A scope's data, downloaded the first time it is asked for and kept afterwards. */
export function loadScope(scope: Scope): Promise<SiteData> {
  let promise = loaded.get(scope);
  if (promise === undefined) {
    promise = load(scope);
    loaded.set(scope, promise);
    promise.catch(() => loaded.delete(scope)); // let a later attempt try again
  }
  return promise;
}
