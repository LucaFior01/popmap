// The colour legend (SPEC section 8.2, ADR 0030): a bar drawn to scale, so
// that with a lopsided scale "no change" sits off-centre and the short side
// looks short; ticks at round values; ≤ and ≥ at ends that outliers pass;
// a marker at the value of the unit under the pointer; and a hatched swatch
// for "no data". Density is sequential on a log axis (ADR 0039): the bar is
// drawn in logarithms of the value, with ticks at 1, 2, 5, 10, 20, 50, ….

import { scaleLinear } from "d3-scale";
import type { ColourScale } from "./colour";
import { formatMetric } from "./format";
import { t } from "./i18n";
import type { ColourMetric } from "./metrics";
import type { Language } from "./state";
import type { ReferenceName } from "./view";

const STEPS = 48; // colour stops sampled along a continuous bar

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export interface LegendOptions {
  scale: ColourScale;
  metric: ColourMetric;
  relative: boolean;
  reference: ReferenceName; // what "relative to" compares with (ADR 0040)
  lang: Language;
  base: number; // the base year, named in the index's title: "Index (2000 = 100)"
  comparison: number; // the comparison year, named in density's title: "People per km², 2023"
  beyond: { low: boolean; high: boolean }; // some values lie beyond that end of the domain
  breaks?: boolean; // some unit is dotted for a series break in the period (ADR 0035)
}

/** Where a value sits along the bar, from 0 to 100 (%): in value, or in its logarithm on a log scale. */
export function barPosition(domain: [number, number, number], value: number, log = false): number {
  const [low, , high] = domain;
  const share = log ? Math.log(value / low) / Math.log(high / low) : (value - low) / (high - low);
  return Number.isNaN(share) ? 0 : Math.max(0, Math.min(100, share * 100));
}

/** Round values on a log axis between low and high: `multiples` of each power of ten (1; or 1, 2 and 5). */
export function logTicks(low: number, high: number, multiples: readonly number[] = [1]): number[] {
  const out: number[] = [];
  for (let power = Math.floor(Math.log10(low)); power <= Math.ceil(Math.log10(high)); power += 1) {
    for (const m of multiples) {
      const value = m * 10 ** power;
      if (value >= low && value <= high) out.push(Number(value.toPrecision(6)));
    }
  }
  return out;
}

export function renderLegend(container: HTMLElement, options: LegendOptions): void {
  const { scale, metric, relative, reference, lang, base, comparison, beyond, breaks = false } = options;
  const [low, centre, high] = scale.domain;
  const at = (value: number) => barPosition(scale.domain, value, scale.log);

  let gradient: string;
  if (scale.classes.length > 0) {
    // Hard stops: each class is a flat band.
    const edges = [low, ...scale.classes, high];
    gradient = edges
      .slice(0, -1)
      .map((start, i) => {
        const end = edges[i + 1] ?? high;
        const colour = scale.colour((start + end) / 2);
        return `${colour} ${at(start)}% ${at(end)}%`;
      })
      .join(", ");
  } else {
    gradient = Array.from({ length: STEPS + 1 }, (_, i) => {
      const value = scale.log ? low * (high / low) ** (i / STEPS) : low + ((high - low) * i) / STEPS;
      return `${scale.colour(value)} ${at(value)}%`;
    }).join(", ");
  }

  const density = metric === "density";
  const title = element(
    "p",
    "legend-title",
    t(lang, relative && !density ? `legend_title_relative_${reference}` : `legend_title_${metric}`, { year: density ? comparison : base }),
  );
  const bar = element("div", "legend-bar");
  bar.style.background = `linear-gradient(90deg, ${gradient})`;
  const marker = element("span", "legend-marker");
  marker.hidden = true;
  bar.append(marker);

  const ticks = element("div", "legend-ticks");
  // Skip ticks that would crowd the ends' labels (shorter on the density scale: "≤ 3").
  const [first, last] = scale.log ? [12, 74] : [20, 78];
  const clear = (value: number) => at(value) >= first && at(value) <= last;
  let values = scale.log ? logTicks(low, high).filter(clear) : scaleLinear().domain([low, high]).ticks(6);
  // Fewer than two powers of ten clear of the ends: add 2× and 5× them.
  if (scale.log && values.length < 2) values = logTicks(low, high, [1, 2, 5]).filter(clear);
  if (!scale.log && !values.includes(centre)) values.push(centre);
  for (const value of values.sort((a, b) => a - b)) {
    if (!clear(value)) continue;
    const tick = element("span", "legend-tick", formatMetric(lang, metric, value, true));
    tick.style.left = `${at(value)}%`;
    ticks.append(tick);
  }
  const lowEnd = element("span", "legend-tick legend-end", `${beyond.low ? "≤ " : ""}${formatMetric(lang, metric, low, true)}`);
  lowEnd.style.left = "0%";
  const highEnd = element("span", "legend-tick legend-end", `${beyond.high ? "≥ " : ""}${formatMetric(lang, metric, high, true)}`);
  highEnd.style.left = "100%";
  ticks.append(lowEnd, highEnd);

  const words = element("div", "legend-words");
  const lowWord = density ? "legend_sparse" : relative ? (`legend_relative_decline_${reference}` as const) : "legend_decline";
  const highWord = density ? "legend_dense" : relative ? (`legend_relative_growth_${reference}` as const) : "legend_growth";
  words.append(
    element("span", "", t(lang, lowWord)),
    element("span", "legend-nodata", t(lang, "no_data")),
    ...(breaks && !density ? [element("span", "legend-break", t(lang, "legend_break"))] : []),
    element("span", "", t(lang, highWord)),
  );
  container.replaceChildren(title, bar, ticks, words);
}

/** Point at a value on the legend (the unit under the pointer), or hide the marker. */
export function markLegend(
  container: HTMLElement,
  domain: [number, number, number],
  value: number | null,
  log = false,
): void {
  const marker = container.querySelector<HTMLElement>(".legend-marker");
  if (marker === null) return;
  marker.hidden = value === null || !Number.isFinite(value);
  if (value !== null) marker.style.left = `${barPosition(domain, value, log)}%`;
}
