// The card for the unit under the pointer: its name and
// source, the chosen measure in large type, a small line of its population
// over every year its source has, then both populations, the absolute and %
// change, the index and the annualised rate, and a warning when the period
// spans a series break. Values are always written out, so nothing depends
// on colour alone.

import type { BreakNote } from "./data";
import { formatMetric } from "./format";
import { dateLabel, formatInteger, t, type StringKey } from "./i18n";
import { index, metricValue, relativeIndex, spansBreak, type MetricName } from "./metrics";
import { toggleLabel } from "./notes";
import type { AppState } from "./state";
import { hasBreak, periodPopulations, type ReferenceName, type UnitView } from "./view";

export interface CardContext {
  state: AppState;
  name: string;
  breaks: BreakNote[]; // the unit's source's series breaks
  reference: ReferenceName; // what "relative to" compares with
  referenceIndex: number; // its index over the period
  colour: string; // the unit's colour on the map
  notesHidden: boolean;
  onToggleNotes: () => void;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className !== "") node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function row(label: string, value: string): HTMLElement {
  const line = element("div");
  line.append(element("dt", "", label), element("dd", "", value));
  return line;
}

const SVG = "http://www.w3.org/2000/svg";

/**
 * A small line of the unit's population in every year its source has, with
 * dots on the base and comparison years. Years are placed by date, so the
 * census decades before 1982 are spread out as they should be.
 */
function sparkline(unit: UnitView, state: AppState): SVGSVGElement | null {
  const { table } = unit.layer;
  const points = table.years
    .map((year) => ({ year, time: table.time(year), value: table.get(unit.unitId, year) }))
    .filter((p): p is { year: number; time: number; value: number } => p.value !== undefined);
  if (points.length < 2) return null;
  const [width, height, pad] = [240, 44, 4];
  const times = points.map((p) => p.time);
  const values = points.map((p) => p.value);
  const [t0, t1] = [Math.min(...times), Math.max(...times)];
  const [v0, v1] = [Math.min(...values), Math.max(...values)];
  const x = (time: number) => pad + ((time - t0) / (t1 - t0 || 1)) * (width - 2 * pad);
  const y = (value: number) => height - pad - ((value - v0) / (v1 - v0 || 1)) * (height - 2 * pad);
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("class", "card-spark");
  svg.setAttribute("aria-hidden", "true");
  const line = points.map((p) => `${x(p.time).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const area = document.createElementNS(SVG, "polygon");
  area.setAttribute("points", `${x(t0)},${height - pad} ${line} ${x(t1)},${height - pad}`);
  area.setAttribute("class", "spark-area");
  const polyline = document.createElementNS(SVG, "polyline");
  polyline.setAttribute("points", line);
  polyline.setAttribute("class", "spark-line");
  svg.append(area, polyline);
  for (const year of [state.base, state.comparison]) {
    const point = points.find((p) => p.year === year);
    if (point === undefined) continue;
    const dot = document.createElementNS(SVG, "circle");
    dot.setAttribute("cx", x(point.time).toFixed(1));
    dot.setAttribute("cy", y(point.value).toFixed(1));
    dot.setAttribute("r", "3");
    dot.setAttribute("class", year === state.comparison ? "spark-dot spark-now" : "spark-dot");
    svg.append(dot);
  }
  return svg;
}

export function cardContent(unit: UnitView, context: CardContext): HTMLElement[] {
  const { state } = context;
  const { lang, base, comparison, metric } = state;
  const { table, spec } = unit.layer;

  const heading = element("h3", "card-name", context.name);
  const source = element("p", "card-source", t(lang, `source_${spec.scope}_${spec.level}` as StringKey));

  const headline = element("p", "card-value");
  const swatch = element("span", "card-swatch");
  swatch.style.background = context.colour;
  const valueText = !unit.hasData
    ? t(lang, "no_data")
    : metric === "rate"
      ? t(lang, "per_year", { value: formatMetric(lang, metric, unit.value) })
      : metric === "density"
        ? t(lang, "per_km2", { value: formatMetric(lang, metric, unit.value) })
        : formatMetric(lang, metric, unit.value);
  headline.append(swatch, element("span", "", valueText));
  const headlineNote = element(
    "p",
    "card-value-label",
    t(lang, state.relative && metric !== "density" ? `card_measure_relative_${context.reference}` : "card_measure", {
      measure: t(lang, `metric_${metric}` as StringKey).toLowerCase(),
    }),
  );

  const population = (year: number, value: number) =>
    row(
      dateLabel(lang, year, table.flags(unit.unitId, year), table.observation(year)?.ref_date),
      Number.isFinite(value) ? formatInteger(lang, value) : t(lang, "no_data"),
    );
  const list = element("dl", "card-rows");
  list.append(population(base, unit.pBase), population(comparison, unit.pComparison));
  // The area density is measured against.
  const area = unit.layer.areas?.[unit.feature.properties.code];
  if (metric === "density" && area !== undefined) {
    list.append(row(t(lang, "area"), t(lang, "area_km2", { value: formatInteger(lang, Math.round(area)) })));
  }
  // ISTAT's census and registry corrections in the period: shown
  // whenever there are any, and left out of the change when the option is on.
  const corrections = table.correctionsBetween(unit.unitId, base, comparison);
  const excluded = state.corrections && corrections !== 0;
  if (unit.hasData && corrections !== 0) {
    list.append(row(t(lang, "corrections_row"), formatMetric(lang, "absolute", corrections)));
  }
  if (Number.isFinite(unit.pBase) && Number.isFinite(unit.pComparison)) {
    const [pB, pT] = periodPopulations(table, unit.unitId, base, comparison, state.corrections) ?? [unit.pBase, unit.pComparison];
    const value = (m: MetricName) => formatMetric(lang, m, metricValue(m, pB, pT, table.time(base), table.time(comparison)));
    const label = (key: StringKey) => (excluded ? t(lang, "excluding_corrections", { measure: t(lang, key) }) : t(lang, key));
    list.append(row(label("absolute_change"), value("absolute")), row(label("percent_change"), value("percent")));
    if (metric !== "rate") list.append(row(t(lang, "rate"), value("rate")));
    if (state.relative && Number.isFinite(context.referenceIndex)) {
      const relative = relativeIndex(index(pB, pT), context.referenceIndex);
      list.append(row(t(lang, `relative_index_${context.reference}`), formatMetric(lang, "index", relative)));
    }
  }

  // "a year" and "per km²" already name the growth rate and density; other measures say what they are.
  const parts: HTMLElement[] = [heading, source, headline];
  if ((metric !== "rate" && metric !== "density") || (state.relative && metric !== "density")) parts.push(headlineNote);
  if (excluded) parts.push(element("p", "card-value-label", t(lang, "card_excluding_corrections")));
  const spark = sparkline(unit, state);
  if (spark !== null) {
    const wrap = element("div", "card-spark-wrap");
    wrap.append(spark);
    parts.push(wrap);
  }
  parts.push(list);
  const notes: string[] = [];
  for (const note of context.breaks) {
    if (spansBreak(base, comparison, [note])) notes.push(t(lang, "break_warning", { note: note[lang] }));
  }
  const unitBreaks = table.unitBreaks(unit.unitId, Math.min(base, comparison), Math.max(base, comparison));
  if (unitBreaks.length > 0 && hasBreak(table, unit.unitId, state)) {
    const key = spec.scope === "italy" ? "unit_break_warning_italy" : "unit_break_warning";
    notes.push(t(lang, key, { years: unitBreaks.join(", ") }));
  }
  if (notes.length > 0) {
    const toggle = element("button", "notes-toggle", toggleLabel(lang, context.notesHidden, notes.length));
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", String(!context.notesHidden));
    toggle.addEventListener("click", context.onToggleNotes);
    parts.push(toggle);
    if (!context.notesHidden) parts.push(...notes.map((note) => element("p", "card-warning", note)));
  }
  return parts;
}
