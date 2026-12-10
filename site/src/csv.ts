// The CSV download of the table on screen (SPEC section 8.6): one row per
// unit of the current level, for the current base and comparison years.
// Units without a figure in one of the years have empty cells.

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
  totalIndex: number,
  time: (year: number) => number,
): string {
  const { base: b, comparison: c } = state;
  const [tb, tc] = [time(b), time(c)];
  const header = [
    t(state.lang, "csv_name"),
    t(state.lang, "csv_code"),
    `population_${b}`,
    `population_${c}`,
    "absolute_change",
    "percent_change",
    "index",
    "annualised_rate",
    "index_relative_to_total",
  ];
  const lines = units.map((u) => {
    const cells = [quote(name(u)), u.feature.properties.code];
    if (!u.hasData) {
      const known = (p: number) => (Number.isFinite(p) ? String(p) : "");
      return [...cells, known(u.pBase), known(u.pComparison), "", "", "", "", ""].join(",");
    }
    const rate = annualisedRate(u.pBase, u.pComparison, tb, tc);
    return [
      ...cells,
      String(u.pBase),
      String(u.pComparison),
      String(metricValue("absolute", u.pBase, u.pComparison, tb, tc)),
      percentChange(u.pBase, u.pComparison).toFixed(4),
      index(u.pBase, u.pComparison).toFixed(4),
      Number.isFinite(rate) ? rate.toFixed(6) : "",
      relativeIndex(index(u.pBase, u.pComparison), totalIndex).toFixed(4),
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
