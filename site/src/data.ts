// Loading the files the pipeline exports to site/data/ (ADR 0011), and
// looking populations up by unit and year. The site reads nothing else:
// it never calls ISTAT or Eurostat (SPEC section 2).

import type { Feature, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import manifestUrl from "../data/manifest.json?url";
import populationUrl from "../data/population.json?url";
import provinceUrl from "../data/province.topo.json?url";
import regionUrl from "../data/region.topo.json?url";
import type { SeriesBreak } from "./metrics";
import type { Level } from "./state";

export interface PopulationRow {
  unit_id: string;
  level: "country" | Level;
  year: number;
  population: number;
  flags: string[];
}

export interface BreakNote extends SeriesBreak {
  en: string;
  it: string;
}

export interface PopulationFile {
  reference_version: string;
  years: number[];
  estimate_years: number[];
  breaks: BreakNote[];
  rows: PopulationRow[];
}

export interface UnitProperties {
  unit_id: string;
  code: string;
  name: string;
  parent: string;
  cx: number; // area centroid, degrees east (computed in UTM 32N by the pipeline)
  cy: number; // area centroid, degrees north
}

export type UnitFeature = Feature<Polygon | MultiPolygon, UnitProperties>;

export interface DownloadRecord {
  url: string;
  retrieved_at: string;
  size_bytes: number;
  sha256: string;
}

export interface Manifest {
  generated: string;
  reference_geography: { scheme: string; version: string; nuts_version: string };
  population_concept: string;
  sources: { name: string; url: string; licence: string }[];
  validation: { eurostat_updated: string; eurostat_years: string };
  downloads: DownloadRecord[];
}

/** Populations by unit and year, with the national series kept apart for "relative to Italy". */
export class PopulationTable {
  private readonly values = new Map<string, Map<number, number>>();
  readonly national = new Map<number, number>();

  constructor(rows: PopulationRow[]) {
    for (const row of rows) {
      if (row.level === "country") this.national.set(row.year, row.population);
      let series = this.values.get(row.unit_id);
      if (series === undefined) {
        series = new Map();
        this.values.set(row.unit_id, series);
      }
      series.set(row.year, row.population);
    }
  }

  /** The population of a unit on 1 January of `year`; an error if the pipeline did not export it. */
  get(unitId: string, year: number): number {
    const value = this.values.get(unitId)?.get(year);
    if (value === undefined) throw new Error(`No population for ${unitId} in ${year}`);
    return value;
  }

  /** Italy's index for t against b, for the "relative to Italy" toggle. */
  nationalIndex(base: number, comparison: number): number {
    const pBase = this.national.get(base);
    const pComparison = this.national.get(comparison);
    if (pBase === undefined || pComparison === undefined) {
      throw new Error(`No national population for ${base} or ${comparison}`);
    }
    return (pComparison / pBase) * 100;
  }
}

export interface SiteData {
  population: PopulationFile;
  table: PopulationTable;
  units: Record<Level, UnitFeature[]>;
  manifest: Manifest;
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Could not load ${url}: HTTP ${response.status}`);
  return (await response.json()) as T;
}

function unitsOf(topology: Topology): UnitFeature[] {
  const units = topology.objects["units"] as GeometryCollection<UnitProperties>;
  const collection = feature(topology, units);
  return collection.features as UnitFeature[];
}

export async function loadSiteData(): Promise<SiteData> {
  const [population, region, province, manifest] = await Promise.all([
    getJson<PopulationFile>(populationUrl),
    getJson<Topology>(regionUrl),
    getJson<Topology>(provinceUrl),
    getJson<Manifest>(manifestUrl),
  ]);
  return {
    population,
    table: new PopulationTable(population.rows),
    units: { region: unitsOf(region), province: unitsOf(province) },
    manifest,
  };
}
