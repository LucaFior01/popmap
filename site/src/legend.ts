// The colour legend (SPEC section 8.2, ADR 0030): a bar drawn to scale, so
// that with a lopsided scale "no change" sits off-centre and the short side
// looks short; ticks at round values; ≤ and ≥ at ends that outliers pass;
// a marker at the value of the unit under the pointer; and a hatched swatch
// for "no data".

import { scaleLinear } from "d3-scale";
import type { ColourScale } from "./colour";
import { formatMetric } from "./format";
import { t } from "./i18n";
import type { ColourMetric } from "./metrics";
import type { Language } from "./state";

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
  lang: Language;
  base: number; // the base year, named in the index's title: "Index (2000 = 100)"
  beyond: { low: boolean; high: boolean }; // some values lie beyond that end of the domain
  breaks?: boolean; // some unit is dotted for a series break in the period (ADR 0035)
}

/** Where a value sits along the bar, from 0 to 100 (%). */
export function barPosition(domain: [number, number, number], value: number): number {
  const [low, , high] = domain;
  return Math.max(0, Math.min(100, ((value - low) / (high - low)) * 100));
}

export function renderLegend(container: HTMLElement, options: LegendOptions): void {
  const { scale, metric, relative, lang, base, beyond, breaks = false } = options;
  const [low, centre, high] = scale.domain;
  const at = (value: number) => barPosition(scale.domain, value);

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
      const value = low + ((high - low) * i) / STEPS;
      return `${scale.colour(value)} ${at(value)}%`;
    }).join(", ");
  }

  const title = element("p", "legend-title", t(lang, relative ? "legend_title_relative" : `legend_title_${metric}`, { year: base }));
  const bar = element("div", "legend-bar");
  bar.style.background = `linear-gradient(90deg, ${gradient})`;
  const marker = element("span", "legend-marker");
  marker.hidden = true;
  bar.append(marker);

  const ticks = element("div", "legend-ticks");
  const values = scaleLinear().domain([low, high]).ticks(6);
  if (!values.includes(centre)) values.push(centre);
  for (const value of values.sort((a, b) => a - b)) {
    // Skip ticks that would crowd the ends' labels.
    if (at(value) < 20 || at(value) > 78) continue;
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
  words.append(
    element("span", "", t(lang, relative ? "legend_relative_decline" : "legend_decline")),
    element("span", "legend-nodata", t(lang, "no_data")),
    ...(breaks ? [element("span", "legend-break", t(lang, "legend_break"))] : []),
    element("span", "", t(lang, relative ? "legend_relative_growth" : "legend_growth")),
  );
  container.replaceChildren(title, bar, ticks, words);
}

/** Point at a value on the legend (the unit under the pointer), or hide the marker. */
export function markLegend(container: HTMLElement, domain: [number, number, number], value: number | null): void {
  const marker = container.querySelector<HTMLElement>(".legend-marker");
  if (marker === null) return;
  marker.hidden = value === null || !Number.isFinite(value);
  if (value !== null) marker.style.left = `${barPosition(domain, value)}%`;
}
