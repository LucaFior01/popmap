// The tooltip (SPEC section 8.4): name, both populations, absolute and %
// change, index, annualised rate, and a warning when the period spans a
// series break. Values are always written out, so nothing depends on colour.

import type { BreakNote, PopulationTable } from "./data";
import { formatMetric } from "./format";
import { dateLabel, formatInteger, t } from "./i18n";
import { metricValue, relativeIndex, index, spansBreak } from "./metrics";
import type { AppState } from "./state";
import type { UnitView } from "./view";

export interface TooltipContext {
  state: AppState;
  name: string;
  table: PopulationTable;
  breaks: BreakNote[];
  totalIndex: number;
  toTotal: string; // "Italy", "the world": what "relative to" compares with
}

function row(label: string, value: string): HTMLElement {
  const line = document.createElement("div");
  const term = document.createElement("dt");
  const definition = document.createElement("dd");
  term.textContent = label;
  definition.textContent = value;
  line.append(term, definition);
  return line;
}

function warning(text: string): HTMLElement {
  const paragraph = document.createElement("p");
  paragraph.className = "warning";
  paragraph.textContent = text;
  return paragraph;
}

export function tooltipContent(unit: UnitView, context: TooltipContext): HTMLElement[] {
  const { state, table } = context;
  const { lang, base, comparison } = state;
  const heading = document.createElement("strong");
  heading.textContent = context.name;

  const population = (year: number, value: number) =>
    row(
      t(lang, "population_on", {
        date: dateLabel(lang, year, table.flags(unit.unitId, year), table.observation(year)?.ref_date),
      }),
      Number.isFinite(value) ? formatInteger(lang, value) : t(lang, "no_data"),
    );
  const list = document.createElement("dl");
  list.append(population(base, unit.pBase), population(comparison, unit.pComparison));
  if (unit.hasData) {
    const value = (metric: "absolute" | "percent" | "index" | "rate") =>
      formatMetric(
        lang,
        metric,
        metricValue(metric, unit.pBase, unit.pComparison, table.time(base), table.time(comparison)),
      );
    list.append(
      row(t(lang, "absolute_change"), value("absolute")),
      row(t(lang, "percent_change"), value("percent")),
      row(t(lang, "index"), value("index")),
      row(t(lang, "rate"), value("rate")),
    );
    if (state.relative) {
      const relative = relativeIndex(index(unit.pBase, unit.pComparison), context.totalIndex);
      list.append(
        row(t(lang, "relative_index", { to_total: context.toTotal }), formatMetric(lang, "index", relative)),
      );
    }
  }

  const parts: HTMLElement[] = [heading, list];
  for (const note of context.breaks) {
    if (spansBreak(base, comparison, [note])) {
      parts.push(warning(t(lang, "break_warning", { note: note[lang] })));
    }
  }
  const unitBreaks = table.unitBreaks(unit.unitId, Math.min(base, comparison), Math.max(base, comparison));
  if (unitBreaks.length > 0) {
    parts.push(warning(t(lang, "unit_break_warning", { years: unitBreaks.join(", ") })));
  }
  return parts;
}

/** Show the tooltip next to the pointer, or next to the shape when reached with the keyboard. */
export function placeTooltip(tooltip: HTMLElement, event: PointerEvent | FocusEvent): void {
  let x: number;
  let y: number;
  if ("clientX" in event) {
    x = event.clientX;
    y = event.clientY;
  } else {
    const box = (event.target as Element).getBoundingClientRect();
    x = box.left + box.width / 2;
    y = box.top + box.height / 2;
  }
  tooltip.hidden = false;
  const { width, height } = tooltip.getBoundingClientRect();
  const left = x + 16 + width > window.innerWidth ? x - 16 - width : x + 16;
  const top = Math.min(Math.max(8, y - height / 2), window.innerHeight - height - 8);
  tooltip.style.left = `${Math.max(8, left)}px`;
  tooltip.style.top = `${top}px`;
}
