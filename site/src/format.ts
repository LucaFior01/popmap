// How each metric is written: in the legend, the tooltip and the CSV.

import { formatDecimal, formatInteger, formatPercent, t } from "./i18n";
import type { MetricName } from "./metrics";
import type { Language } from "./state";

export function formatMetric(lang: Language, metric: MetricName, value: number): string {
  if (!Number.isFinite(value)) return t(lang, "not_defined");
  switch (metric) {
    case "index":
      return formatDecimal(lang, value, 1);
    case "percent":
      return `${formatDecimal(lang, value, 1, true)}%`;
    case "absolute":
      return formatInteger(lang, value, true);
    case "rate":
      return formatPercent(lang, value, 2);
  }
}

/** The interface string naming each metric. */
export const METRIC_LABEL = {
  index: "metric_index",
  percent: "metric_percent",
  absolute: "metric_absolute",
  rate: "metric_rate",
} as const;
