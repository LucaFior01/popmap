// The CSV download of the figures on screen (SPEC section 8.6): one row per
// unit of every layer drawn at the current zoom (ADR 0029), for the current
// base and comparison years. Units without a figure in one of the years
// have empty cells. The measures are the published figures' change; the
// last column gives ISTAT's census and registry corrections in the period
// (ADR 0036), 0 for sources that report none, so a reader can take them out.
// The unit's area and its density in the comparison year follow (ADR 0039).

import { t } from "./i18n";
import { annualisedRate, density, index, metricValue, percentChange, relativeIndex } from "./metrics";
import type { AppState } from "./state";
import type { ReferenceName, UnitView } from "./view";

function quote(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

/** Plain numbers with a dot as decimal separator, whatever the interface language, so any tool reads them. */
export function tableCsv(
  units: UnitView[],
  state: AppState,
  name: (unit: UnitView) => string,
  reference: ReferenceName,
  referenceIndex: number,
): string {
  const { base: b, comparison: c } = state;
  const header = [
    t(state.lang, "csv_layer"),
    t(state.lang, "csv_name"),
    t(state.lang, "csv_code"),
    `population_${b}`,
    `population_${c}`,
    "absolute_change",
    "percent_change",
    "index",
    "annualised_rate",
    `index_relative_to_${reference}`,
    "statistical_adjustments",
    "area_km2",
    `density_${c}`,
  ];
  const lines = units.map((u) => {
    const [tb, tc] = [u.layer.table.time(b), u.layer.table.time(c)];
    const cells = [u.layer.spec.id, quote(name(u)), u.feature.properties.code];
    const area = u.layer.areas?.[u.feature.properties.code];
    const perKm2 = density(u.pComparison, area);
    const areaCells = [area === undefined ? "" : String(area), Number.isFinite(perKm2) ? perKm2.toFixed(2) : ""];
    if (!Number.isFinite(u.pBase) || !Number.isFinite(u.pComparison)) {
      const known = (p: number) => (Number.isFinite(p) ? String(p) : "");
      return [...cells, known(u.pBase), known(u.pComparison), "", "", "", "", "", "", ...areaCells].join(",");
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
      relativeIndex(index(u.pBase, u.pComparison), referenceIndex).toFixed(4),
      String(u.layer.table.correctionsBetween(u.unitId, b, c)),
      ...areaCells,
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
