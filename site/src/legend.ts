// The colour legend: the domain, the "no change" midpoint, and which side
// is decline and which growth (SPEC section 8.2).

import type { ColourScale } from "./colour";
import { formatMetric } from "./format";
import { t } from "./i18n";
import type { MetricName } from "./metrics";
import type { Language } from "./state";

const STEPS = 64; // swatches drawn for a continuous scale

export function renderLegend(
  container: HTMLElement,
  scale: ColourScale,
  metric: MetricName,
  relative: boolean,
  lang: Language,
  total: string, // what "relative to" compares with: "Italy", "the world"
  beyond: { low: boolean; high: boolean }, // some values lie beyond that end of the domain
): void {
  const [low, centre, high] = scale.domain;
  const stops =
    scale.classes.length > 0
      ? [low, ...scale.classes].map((start, i, all) => {
          const end = all[i + 1] ?? high;
          return scale.colour((start + end) / 2);
        })
      : Array.from({ length: STEPS }, (_, i) => scale.colour(low + ((high - low) * (i + 0.5)) / STEPS));

  const bar = document.createElement("div");
  bar.className = "legend-bar";
  for (const colour of stops) {
    const swatch = document.createElement("span");
    swatch.style.background = colour;
    bar.append(swatch);
  }

  const labels = document.createElement("div");
  labels.className = "legend-labels";
  // When outliers lie beyond the domain (ADR 0025), the ends read "≤ …" and "≥ …".
  const prefixes = [beyond.low ? "≤ " : "", "", beyond.high ? "≥ " : ""];
  [low, centre, high].forEach((value, i) => {
    const label = document.createElement("span");
    label.textContent = `${prefixes[i]}${formatMetric(lang, metric, value)}`;
    labels.append(label);
  });

  const meaning = document.createElement("div");
  meaning.className = "legend-labels legend-meaning";
  const words = relative
    ? [
        t(lang, "legend_relative_decline", { total }),
        t(lang, "legend_no_change"),
        t(lang, "legend_relative_growth", { total }),
      ]
    : [t(lang, "legend_decline"), t(lang, "legend_no_change"), t(lang, "legend_growth")];
  for (const word of words) {
    const label = document.createElement("span");
    label.textContent = word;
    meaning.append(label);
  }

  container.replaceChildren(bar, labels, meaning);
}
