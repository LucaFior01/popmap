// The CSV download of the table on screen (SPEC section 8.6): one row per
// unit of the current level, for the current base and comparison years.

import { t } from "./i18n";
import { annualisedRate, index, metricValue, percentChange, relativeIndex } from "./metrics";
import type { AppState } from "./state";
import type { UnitView } from "./view";

function quote(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

/** Plain numbers with a dot as decimal separator, whatever the interface language, so any tool reads them. */
export function tableCsv(
  units: UnitView[],
  state: AppState,
  name: (unit: UnitView) => string,
  nationalIndex: number,
): string {
  const { base: b, comparison: c } = state;
  const header = [
    t(state.lang, "csv_name"),
    t(state.lang, "csv_code"),
    `population_${b}`,
    `population_${c}`,
    "absolute_change",
    "percent_change",
    "index",
    "annualised_rate",
    "index_relative_to_italy",
  ];
  const lines = units.map((u) => {
    const rate = annualisedRate(u.pBase, u.pComparison, b, c);
    return [
      quote(name(u)),
      u.feature.properties.code,
      String(u.pBase),
      String(u.pComparison),
      String(metricValue("absolute", u.pBase, u.pComparison, b, c)),
      percentChange(u.pBase, u.pComparison).toFixed(4),
      index(u.pBase, u.pComparison).toFixed(4),
      Number.isFinite(rate) ? rate.toFixed(6) : "",
      relativeIndex(index(u.pBase, u.pComparison), nationalIndex).toFixed(4),
    ].join(",");
  });
  return [header.join(","), ...lines].join("\n") + "\n";
}

export function downloadCsv(content: string, filename: string): void {
  const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
