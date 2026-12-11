// How each metric is written: in the legend, the card and the CSV.

import { formatDecimal, formatInteger, formatPercent, locale, t } from "./i18n";
import type { MetricName } from "./metrics";
import type { Language } from "./state";

/**
 * A value of a metric as text. `compact` drops decimals that a legend tick
 * does not need: "+1.5%" rather than "+1.50%".
 */
export function formatMetric(lang: Language, metric: MetricName, value: number, compact = false): string {
  if (!Number.isFinite(value)) return t(lang, "not_defined");
  if (compact) {
    const number = (v: number, digits: number, signed: boolean) =>
      new Intl.NumberFormat(locale(lang), {
        maximumFractionDigits: digits,
        signDisplay: signed ? "exceptZero" : "auto",
      }).format(v);
    switch (metric) {
      case "index":
        return number(value, 0, false);
      case "percent":
        return `${number(value, Math.abs(value) < 10 ? 1 : 0, true)}%`;
      case "absolute":
        return formatInteger(lang, value, true);
      case "rate":
        return `${number(value * 100, 1, true)}%`;
    }
  }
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
