// The tooltip (SPEC section 8.4): name, both populations, absolute and %
// change, index, annualised rate, and a warning when the period spans a
// series break. Values are always written out, so nothing depends on colour.

import type { BreakNote } from "./data";
import { formatMetric } from "./format";
import { dateLabel, formatInteger, t } from "./i18n";
import { metricValue, relativeIndex, index, spansBreak } from "./metrics";
import type { AppState } from "./state";
import type { UnitView } from "./view";

export interface TooltipContext {
  state: AppState;
  name: string;
  estimateYears: number[];
  breaks: BreakNote[];
  nationalIndex: number;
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

export function tooltipContent(unit: UnitView, context: TooltipContext): HTMLElement[] {
  const { state, estimateYears } = context;
  const { lang, base, comparison } = state;
  const heading = document.createElement("strong");
  heading.textContent = context.name;

  const list = document.createElement("dl");
  const value = (metric: "absolute" | "percent" | "index" | "rate") =>
    formatMetric(lang, metric, metricValue(metric, unit.pBase, unit.pComparison, base, comparison));
  list.append(
    row(
      t(lang, "population_on", { date: dateLabel(lang, base, estimateYears.includes(base)) }),
      formatInteger(lang, unit.pBase),
    ),
    row(
      t(lang, "population_on", { date: dateLabel(lang, comparison, estimateYears.includes(comparison)) }),
      formatInteger(lang, unit.pComparison),
    ),
    row(t(lang, "absolute_change"), value("absolute")),
    row(t(lang, "percent_change"), value("percent")),
    row(t(lang, "index"), value("index")),
    row(t(lang, "rate"), value("rate")),
  );
  if (state.relative) {
    const relative = relativeIndex(index(unit.pBase, unit.pComparison), context.nationalIndex);
    list.append(row(t(lang, "relative_index"), formatMetric(lang, "index", relative)));
  }

  const parts: HTMLElement[] = [heading, list];
  for (const note of context.breaks) {
    if (spansBreak(base, comparison, [note])) {
      const warning = document.createElement("p");
      warning.className = "warning";
      warning.textContent = t(lang, "break_warning", { note: note[lang] });
      parts.push(warning);
    }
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
