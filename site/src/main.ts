// Wiring: load the data, read the state from the URL, and redraw whenever a
// control changes. Every redraw goes through `render`, so the map, legend,
// notes, tooltip and URL always describe the same state.

import { aboutContent } from "./about";
import { downloadCsv, tableCsv } from "./csv";
import { loadSiteData, type SiteData } from "./data";
import { METRIC_LABEL } from "./format";
import { dateLabel, t, unitName, type StringKey } from "./i18n";
import { renderLegend } from "./legend";
import { MapCanvas } from "./map";
import { spansBreak, type MetricName } from "./metrics";
import {
  type AppState,
  type Language,
  type Level,
  type MapType,
  type ScaleType,
  decodeState,
  defaultState,
  encodeState,
} from "./state";
import { placeTooltip, tooltipContent } from "./tooltip";
import { deviationForBase, mapView, type MapView, type UnitView } from "./view";

const DRAG_MS = 150; // transition while a slider is dragged: short, so it follows the hand
const CHANGE_MS = 500; // transition for other changes
const PLAY_STEP_MS = 700; // one year per step when playing

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (node === null) throw new Error(`Missing #${id} in index.html`);
  return node as T;
}

function radios(name: string): HTMLInputElement[] {
  return [...document.querySelectorAll<HTMLInputElement>(`input[type=radio][name=${name}]`)];
}

/** Put every fixed interface string in the page in `lang` (elements marked data-i18n). */
function applyStaticStrings(lang: Language): void {
  document.documentElement.lang = lang;
  for (const node of document.querySelectorAll<HTMLElement>("[data-i18n]")) {
    node.textContent = t(lang, node.dataset["i18n"] as StringKey);
  }
  for (const node of document.querySelectorAll<HTMLElement>("[data-i18n-label]")) {
    node.setAttribute("aria-label", t(lang, node.dataset["i18nLabel"] as StringKey));
  }
}

function start(data: SiteData): void {
  const years = data.population.years;
  const first = years[0] ?? 0;
  const last = years[years.length - 1] ?? 0;
  const browserLang: Language = navigator.language.toLowerCase().startsWith("it") ? "it" : "en";
  const defaults = defaultState(years, browserLang);
  let state: AppState = decodeState(window.location.search, years, defaults);

  const mapContainer = byId<HTMLDivElement>("map");
  mapContainer.replaceChildren();
  const tooltip = byId<HTMLDivElement>("tooltip");
  let hovered: { unitId: string; event: PointerEvent | FocusEvent } | null = null;
  let view: MapView | null = null;
  let deviationKey = "";
  let deviation = 1;
  let playing: number | null = null;

  const canvas = new MapCanvas(mapContainer, {
    onEnter: (unitId, event) => {
      hovered = { unitId, event };
      showTooltip();
    },
    onLeave: () => {
      hovered = null;
      tooltip.hidden = true;
    },
  });

  const baseRange = byId<HTMLInputElement>("base-range");
  const baseNumber = byId<HTMLInputElement>("base-number");
  const comparisonRange = byId<HTMLInputElement>("comparison-range");
  const comparisonNumber = byId<HTMLInputElement>("comparison-number");
  for (const input of [baseRange, baseNumber, comparisonRange, comparisonNumber]) {
    input.min = String(first);
    input.max = String(last);
    input.step = "1";
  }

  const nameOf = (unit: UnitView): string =>
    unitName(state.lang, state.level, unit.feature.properties.code, unit.feature.properties.name);

  function showTooltip(): void {
    if (hovered === null || view === null) return;
    const unit = view.units.find((u) => u.unitId === hovered?.unitId);
    if (unit === undefined) return;
    tooltip.replaceChildren(
      ...tooltipContent(unit, {
        state,
        name: nameOf(unit),
        estimateYears: data.population.estimate_years,
        breaks: data.population.breaks,
        nationalIndex: view.nationalIndex,
      }),
    );
    placeTooltip(tooltip, hovered.event);
  }

  function notes(): string[] {
    const { lang, base, comparison } = state;
    const lines: string[] = [];
    if (comparison < base) lines.push(t(lang, "backwards"));
    for (const note of data.population.breaks) {
      if (spansBreak(base, comparison, [note])) lines.push(t(lang, "break_warning", { note: note[lang] }));
    }
    for (const year of data.population.estimate_years) {
      if (year === base || year === comparison) lines.push(t(lang, "estimate_warning", { year }));
    }
    if (state.metric === "rate" && base === comparison) lines.push(t(lang, "rate_same_year"));
    return lines;
  }

  function syncControls(): void {
    baseRange.value = baseNumber.value = String(state.base);
    comparisonRange.value = comparisonNumber.value = String(state.comparison);
    for (const input of radios("level")) input.checked = input.value === state.level;
    for (const input of radios("map")) input.checked = input.value === state.map;
    for (const input of radios("scale")) input.checked = input.value === state.scale;
    byId<HTMLSelectElement>("metric").value = state.metric;
    byId<HTMLInputElement>("relative").checked = state.relative;
    for (const button of document.querySelectorAll<HTMLButtonElement>("[data-lang]")) {
      button.setAttribute("aria-pressed", String(button.dataset["lang"] === state.lang));
    }
    byId("play").textContent = t(state.lang, playing === null ? "play" : "pause");
  }

  function render(duration: number): void {
    const { lang } = state;
    window.history.replaceState(null, "", `?${encodeState(state)}`);
    applyStaticStrings(lang);
    syncControls();

    const features = data.units[state.level];
    const levelLabel = t(lang, state.level === "region" ? "level_region" : "level_province");
    canvas.setLevel(state.level, features, levelLabel);
    const key = [state.base, state.level, state.metric, state.relative].join("|");
    if (key !== deviationKey) {
      deviation = deviationForBase(data.table, features, state, years);
      deviationKey = key;
    }
    view = mapView(data.table, features, state, deviation);
    const names = new Map(view.units.map((u) => [u.unitId, nameOf(u)]));
    canvas.update(view, state.map, duration, (id) => names.get(id) ?? id);
    renderLegend(byId("legend"), view.scale, state.metric, state.relative, lang);

    const estimates = data.population.estimate_years;
    byId("subtitle").textContent = t(lang, "subtitle", {
      reference: dateLabel(lang, Number(data.population.reference_version.slice(0, 4))),
    });
    byId("view-label").textContent = `${t(lang, METRIC_LABEL[state.metric])}: ${t(
      lang,
      state.relative ? "view_relative" : "view",
      {
        base: dateLabel(lang, state.base, estimates.includes(state.base)),
        comparison: dateLabel(lang, state.comparison, estimates.includes(state.comparison)),
      },
    )}`;
    byId("notes").replaceChildren(
      ...notes().map((line) => {
        const p = document.createElement("p");
        p.textContent = line;
        return p;
      }),
    );
    byId("cartogram-note").hidden = state.map !== "cartogram";
    byId("about-body").replaceChildren(...aboutContent(data, lang));
    showTooltip();
  }

  function update(change: Partial<AppState>, duration = CHANGE_MS): void {
    state = { ...state, ...change };
    render(duration);
  }

  function stopPlaying(): void {
    if (playing !== null) window.clearInterval(playing);
    playing = null;
    syncControls();
  }

  function readYear(input: HTMLInputElement, fallback: number): number {
    const value = Math.round(Number(input.value));
    return Number.isFinite(value) ? Math.min(last, Math.max(first, value)) : fallback;
  }

  baseRange.addEventListener("input", () => update({ base: readYear(baseRange, state.base) }, DRAG_MS));
  // Read the control before stopPlaying, which writes the state back into the controls.
  comparisonRange.addEventListener("input", () => {
    const comparison = readYear(comparisonRange, state.comparison);
    stopPlaying();
    update({ comparison }, DRAG_MS);
  });
  baseNumber.addEventListener("change", () => update({ base: readYear(baseNumber, state.base) }));
  comparisonNumber.addEventListener("change", () => {
    const comparison = readYear(comparisonNumber, state.comparison);
    stopPlaying();
    update({ comparison });
  });
  for (const input of radios("level")) {
    input.addEventListener("change", () => update({ level: input.value as Level }));
  }
  for (const input of radios("map")) {
    input.addEventListener("change", () => update({ map: input.value as MapType }));
  }
  for (const input of radios("scale")) {
    input.addEventListener("change", () => update({ scale: input.value as ScaleType }));
  }
  byId<HTMLSelectElement>("metric").addEventListener("change", (event) =>
    update({ metric: (event.target as HTMLSelectElement).value as MetricName }),
  );
  byId<HTMLInputElement>("relative").addEventListener("change", (event) =>
    update({ relative: (event.target as HTMLInputElement).checked }),
  );
  for (const button of document.querySelectorAll<HTMLButtonElement>("[data-lang]")) {
    button.addEventListener("click", () => update({ lang: button.dataset["lang"] as Language }, 0));
  }

  // Play: the comparison year runs from the base year to the latest, one year per step.
  byId("play").addEventListener("click", () => {
    if (playing !== null) {
      stopPlaying();
      return;
    }
    update({ comparison: state.base });
    playing = window.setInterval(() => {
      if (state.comparison >= last) {
        stopPlaying();
        return;
      }
      update({ comparison: state.comparison + 1 }, PLAY_STEP_MS - 100);
    }, PLAY_STEP_MS);
    syncControls();
  });

  const about = byId<HTMLDialogElement>("about");
  byId("open-about").addEventListener("click", () => about.showModal());
  byId("close-about").addEventListener("click", () => about.close());
  byId("download-csv").addEventListener("click", () => {
    if (view === null) return;
    const content = tableCsv(view.units, state, nameOf, view.nationalIndex);
    downloadCsv(content, `popmap_${state.level}_${state.base}_${state.comparison}.csv`);
  });

  render(0);
}

loadSiteData()
  .then(start)
  .catch((error: unknown) => {
    const lang: Language = navigator.language.toLowerCase().startsWith("it") ? "it" : "en";
    const message = document.createElement("p");
    message.className = "loading";
    message.textContent = `${t(lang, "load_error")} (${String(error)})`;
    byId("map").replaceChildren(message);
    console.error(error);
  });
