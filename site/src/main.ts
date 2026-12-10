// Wiring: load the data, read the state from the URL, and redraw whenever a
// control changes. Every redraw goes through `render`, so the map, legend,
// notes, tooltip and URL always describe the same state.

import { aboutContent, referenceLabel } from "./about";
import { loadCartogram, type CartogramFile } from "./contiguous";
import { downloadCsv, tableCsv } from "./csv";
import { loadScope, type SiteData } from "./data";
import { METRIC_LABEL } from "./format";
import { dateLabel, t, unitName, type StringKey } from "./i18n";
import { renderLegend } from "./legend";
import { MapCanvas, frameFor, projectionFor } from "./map";
import { spansBreak, type MetricName } from "./metrics";
import type { Scope } from "./scope";
import {
  type AppState,
  type Language,
  type MapType,
  type ScaleType,
  type ScopeOptions,
  decodeScope,
  decodeState,
  defaultState,
  encodeState,
  switchScope,
} from "./state";
import { placeTooltip, tooltipContent } from "./tooltip";
import { deviationForBase, mapView, type MapView, type UnitView } from "./view";
import { FULL_VIEW, centreOf, handover, matchView, middle, type View } from "./zoom";

const DRAG_MS = 150; // transition while a slider is dragged: short, so it follows the hand
const CHANGE_MS = 500; // transition for other changes
const PLAY_STEP_MS = 700; // one year per step when playing
const ZOOM_TO_MS = 700; // the zoom towards another map, when it is picked with the control
const FADE_MS = 250; // the fade that covers the change of map at a hand-over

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

function optionsOf(data: SiteData): ScopeOptions {
  return { years: data.table.years, levels: data.population.levels };
}

/** The interface string of a key that depends on the scope, such as "title_world". */
function scoped(prefix: string, scope: Scope): StringKey {
  return `${prefix}_${scope}` as StringKey;
}

function browserLanguage(): Language {
  return navigator.language.toLowerCase().startsWith("it") ? "it" : "en";
}

function start(first: SiteData): void {
  let data = first;
  const defaults = defaultState(data.scope, optionsOf(data), browserLanguage());
  let state: AppState = decodeState(window.location.search, optionsOf(data), defaults);

  const mapContainer = byId<HTMLDivElement>("map");
  mapContainer.replaceChildren();
  const tooltip = byId<HTMLDivElement>("tooltip");
  let hovered: { unitId: string; event: PointerEvent | FocusEvent } | null = null;
  let view: MapView | null = null;
  let deviationKey = "";
  let deviation = 1;
  let playing: number | null = null;
  // Set when a change of map moved the chosen years; cleared when the user picks years.
  let yearsMoved = false;
  // True while the page changes map, so zoom events in between are ignored.
  let switching = false;
  // Every scope loaded so far, so zooming can check a neighbour without waiting.
  const loaded = new Map<Scope, SiteData>([[data.scope, data]]);
  // Population cartograms loaded so far (ADR 0028), by "scope:level".
  const cartograms = new Map<string, CartogramFile>();
  let cartogramError = false;

  /**
   * The population cartogram of the current scope and level, or null while
   * it downloads; the download starts on the first call and redraws the map
   * when it arrives.
   */
  function currentCartogram(): CartogramFile | null {
    const key = `${state.scope}:${state.level}`;
    const found = cartograms.get(key);
    if (found !== undefined) return found;
    loadCartogram(state.scope, state.level)
      .then((file) => {
        const first = !cartograms.has(key);
        cartograms.set(key, file);
        if (first && `${state.scope}:${state.level}` === key && state.map === "population") render(0);
      })
      .catch((error: unknown) => {
        cartogramError = true;
        console.error(error);
      });
    return null;
  }

  const canvas = new MapCanvas(mapContainer, {
    onEnter: (unitId, event) => {
      hovered = { unitId, event };
      showTooltip();
    },
    onLeave: () => {
      hovered = null;
      tooltip.hidden = true;
    },
    onZoom: (zoomed) => considerHandover(zoomed),
  });

  // The sliders move through the scope's list of years by position, so a
  // list with gaps (census years) has no empty stops; the boxes show years.
  const baseRange = byId<HTMLInputElement>("base-range");
  const baseNumber = byId<HTMLInputElement>("base-number");
  const comparisonRange = byId<HTMLInputElement>("comparison-range");
  const comparisonNumber = byId<HTMLInputElement>("comparison-number");
  const years = () => data.table.years;

  /** Set the sliders, boxes and level buttons up for the current scope's data. */
  function configureForScope(): void {
    const list = years();
    for (const range of [baseRange, comparisonRange]) {
      range.min = "0";
      range.max = String(list.length - 1);
      range.step = "1";
    }
    for (const box of [baseNumber, comparisonNumber]) {
      box.min = String(list[0] ?? 0);
      box.max = String(list[list.length - 1] ?? 0);
      box.step = "1";
    }
    const fieldset = byId<HTMLFieldSetElement>("levels");
    fieldset.querySelectorAll("label").forEach((label) => label.remove());
    for (const level of data.population.levels) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "level";
      input.value = level;
      input.addEventListener("change", () => update({ level }));
      const text = document.createElement("span");
      text.dataset["i18n"] = `level_${level}`;
      label.append(input, " ", text);
      fieldset.append(label);
    }
    deviationKey = "";
  }

  const nameOf = (unit: UnitView): string => unitName(state.lang, state.level, unit.feature.properties);
  const toTotal = (): string => t(state.lang, scoped("to_total", state.scope));

  function showTooltip(): void {
    if (hovered === null || view === null) return;
    const unit = view.units.find((u) => u.unitId === hovered?.unitId);
    if (unit === undefined) return;
    tooltip.replaceChildren(
      ...tooltipContent(unit, {
        state,
        name: nameOf(unit),
        table: data.table,
        breaks: data.population.breaks,
        totalIndex: view.totalIndex,
        toTotal: toTotal(),
      }),
    );
    placeTooltip(tooltip, hovered.event);
  }

  function notes(current: MapView): string[] {
    const { lang, base, comparison } = state;
    const lines: string[] = [];
    if (comparison < base) lines.push(t(lang, "backwards"));
    for (const note of data.population.breaks) {
      if (spansBreak(base, comparison, [note])) lines.push(t(lang, "break_warning", { note: note[lang] }));
    }
    for (const year of new Set([base, comparison])) {
      if (data.table.yearsFlagged("estimate").includes(year)) lines.push(t(lang, "estimate_warning", { year }));
      if (data.table.yearsFlagged("projection").includes(year)) {
        lines.push(t(lang, "projection_warning", { year }));
      }
    }
    if (state.metric === "rate" && base === comparison) lines.push(t(lang, "rate_same_year"));
    if (current.units.some((u) => !u.hasData)) lines.push(t(lang, "no_data_note"));
    if (state.map === "population") {
      const file = cartograms.get(`${state.scope}:${state.level}`);
      if (file === undefined) lines.push(t(lang, cartogramError ? "load_error" : "population_loading"));
      else if (file.left_out.length > 0) lines.push(t(lang, "population_left_out", { count: file.left_out.length }));
    }
    if (yearsMoved) {
      const list = years();
      lines.push(t(lang, "years_moved", { first: list[0] ?? "", last: list[list.length - 1] ?? "" }));
    }
    return lines;
  }

  function syncControls(): void {
    const list = years();
    baseRange.value = String(list.indexOf(state.base));
    comparisonRange.value = String(list.indexOf(state.comparison));
    baseNumber.value = String(state.base);
    comparisonNumber.value = String(state.comparison);
    for (const input of radios("scope")) input.checked = input.value === state.scope;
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
    const { lang, scope } = state;
    window.history.replaceState(null, "", `?${encodeState(state)}`);
    applyStaticStrings(lang);
    syncControls();

    const features = data.units[state.level] ?? [];
    const levelLabel = t(lang, `level_${state.level}` as StringKey);
    canvas.setLevel(scope, state.level, features, levelLabel);
    if (state.map === "population") canvas.setCartogram(currentCartogram());
    // The scale is fixed while the comparison year moves on one side of the base (ADR 0027).
    const side = state.comparison >= state.base ? "after" : "before";
    const key = [scope, state.base, side, state.level, state.metric, state.relative].join("|");
    if (key !== deviationKey) {
      deviation = deviationForBase(data.table, features, state, years());
      deviationKey = key;
    }
    const current = mapView(data.table, features, state, deviation);
    view = current;
    const names = new Map(current.units.map((u) => [u.unitId, nameOf(u)]));
    const { base, comparison } = state;
    canvas.update(current, state.map, { base, comparison }, duration, (id) => names.get(id) ?? id);
    const [low, , high] = current.scale.domain;
    const beyond = {
      low: current.units.some((u) => u.value < low),
      high: current.units.some((u) => u.value > high),
    };
    const total = t(lang, scoped("total", scope));
    renderLegend(byId("legend"), current.scale, state.metric, state.relative, lang, total, beyond);

    const reference = referenceLabel(data, lang);
    byId("title").textContent = t(lang, scoped("title", scope));
    document.title = t(lang, scoped("title", scope));
    byId("subtitle").textContent = t(lang, scoped("subtitle", scope), { reference });
    byId("relative-label").textContent = t(lang, "relative", { to_total: toTotal() });
    const label = (year: number) =>
      dateLabel(lang, year, data.table.observation(year)?.flags ?? [], data.table.observation(year)?.ref_date);
    byId("view-label").textContent = `${t(lang, METRIC_LABEL[state.metric])}: ${t(
      lang,
      state.relative ? "view_relative" : "view",
      { base: label(state.base), comparison: label(state.comparison), to_total: toTotal() },
    )}`;
    byId("notes").replaceChildren(
      ...notes(current).map((line) => {
        const p = document.createElement("p");
        p.textContent = line;
        return p;
      }),
    );
    const cartogramNote = byId("cartogram-note");
    cartogramNote.hidden = state.map === "choropleth";
    if (state.map === "population") {
      cartogramNote.textContent = t(lang, "population_note", {
        base: label(state.base),
        comparison: label(state.comparison),
      });
    }
    byId("about-body").replaceChildren(...aboutContent(data, lang));
    showTooltip();
  }

  function update(change: Partial<AppState>, duration = CHANGE_MS): void {
    if ("base" in change || "comparison" in change) yearsMoved = false;
    state = { ...state, ...change };
    render(duration);
  }

  function stopPlaying(): void {
    if (playing !== null) window.clearInterval(playing);
    playing = null;
    syncControls();
  }

  /** The year at a slider's position. */
  function yearAt(input: HTMLInputElement, fallback: number): number {
    return years()[Math.round(Number(input.value))] ?? fallback;
  }

  /** The available year nearest to what was typed in a box. */
  function nearestYear(input: HTMLInputElement, fallback: number): number {
    const typed = Number(input.value);
    if (!Number.isFinite(typed)) return fallback;
    return years().reduce((best, year) => (Math.abs(year - typed) < Math.abs(best - typed) ? year : best));
  }

  /** Load a scope once, and remember it for the zoom checks. */
  async function scopeData(scope: Scope): Promise<SiteData> {
    const found = loaded.get(scope) ?? (await loadScope(scope));
    loaded.set(scope, found);
    return found;
  }

  /** The state and projection a scope would open with, if it is loaded. */
  function opening(scope: Scope, target: SiteData): { next: AppState; projection: ReturnType<typeof projectionFor> } {
    const next = switchScope(state, scope, optionsOf(target));
    return { next, projection: projectionFor(scope, target.units[next.level] ?? []) };
  }

  /**
   * Show another scope's map (ADR 0026). Picked with the control, the
   * current map first zooms towards the new one, which then opens at full
   * size, so the change looks like one movement. Reached by zooming
   * (`zoomed` is the current map's view), the new map opens showing the
   * same place at the same scale.
   */
  async function changeScope(scope: Scope, zoomed?: View): Promise<void> {
    if (scope === state.scope || switching) return;
    switching = true;
    try {
      stopPlaying();
      const target = await scopeData(scope);
      const { next, projection } = opening(scope, target);
      const from = canvas.drawnWith;
      let view: View | undefined;
      if (zoomed !== undefined && from !== null) {
        view = matchView(from, zoomed, projection, middle(canvas.frame)) ?? FULL_VIEW;
      } else if (from !== null && state.map !== "population") {
        // The population cartogram moves places away from their longitude and
        // latitude, so a zoom towards the next map would aim at the wrong
        // place; the fade alone covers the change (ADR 0028).
        const towards = matchView(projection, FULL_VIEW, from, middle(frameFor(scope)));
        if (towards !== null) await canvas.setView(towards, ZOOM_TO_MS);
      }
      yearsMoved = next.base !== state.base || next.comparison !== state.comparison;
      data = target;
      state = next;
      hovered = null;
      tooltip.hidden = true;
      configureForScope();
      render(0);
      if (view !== undefined) await canvas.setView(view);
      canvas.fadeIn(FADE_MS);
    } finally {
      switching = false;
    }
  }

  /** After the user zooms: hand over to a wider or more detailed map if it is time. */
  function considerHandover(zoomed: View): void {
    const from = canvas.drawnWith;
    // No hand-over in the population cartogram: see changeScope (ADR 0028).
    if (switching || from === null || state.map === "population") return;
    const views = new Map<Scope, View | null>();
    const viewIn = (scope: Scope): View | null => {
      if (!views.has(scope)) {
        const target = loaded.get(scope);
        if (target === undefined) {
          // Not loaded yet: start loading, and check again on the next zoom step.
          scopeData(scope).catch(() => undefined);
          views.set(scope, null);
        } else {
          const { projection } = opening(scope, target);
          views.set(scope, matchView(from, zoomed, projection, middle(canvas.frame)));
        }
      }
      return views.get(scope) ?? null;
    };
    const centre = centreOf(from, zoomed, canvas.frame);
    const target = handover(state.scope, zoomed, centre, (child) => viewIn(child)?.k ?? null);
    if (target === null) return;
    changeScope(target, zoomed).catch(showLoadError);
  }

  baseRange.addEventListener("input", () => update({ base: yearAt(baseRange, state.base) }, DRAG_MS));
  // Read the control before stopPlaying, which writes the state back into the controls.
  comparisonRange.addEventListener("input", () => {
    const comparison = yearAt(comparisonRange, state.comparison);
    stopPlaying();
    update({ comparison }, DRAG_MS);
  });
  baseNumber.addEventListener("change", () => update({ base: nearestYear(baseNumber, state.base) }));
  comparisonNumber.addEventListener("change", () => {
    const comparison = nearestYear(comparisonNumber, state.comparison);
    stopPlaying();
    update({ comparison });
  });
  for (const input of radios("scope")) {
    input.addEventListener("change", () => {
      changeScope(input.value as Scope).catch(showLoadError);
    });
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

  // Play: the comparison year runs from the base year to the latest, one observation per step.
  byId("play").addEventListener("click", () => {
    if (playing !== null) {
      stopPlaying();
      return;
    }
    update({ comparison: state.base });
    playing = window.setInterval(() => {
      const list = years();
      const next = list[list.indexOf(state.comparison) + 1];
      if (next === undefined) {
        stopPlaying();
        return;
      }
      update({ comparison: next }, PLAY_STEP_MS - 100);
    }, PLAY_STEP_MS);
    syncControls();
  });

  byId("zoom-in").addEventListener("click", () => canvas.zoomBy(2));
  byId("zoom-out").addEventListener("click", () => canvas.zoomBy(0.5));
  byId("zoom-reset").addEventListener("click", () => {
    canvas.setView(FULL_VIEW, CHANGE_MS).catch(() => undefined);
  });

  const about = byId<HTMLDialogElement>("about");
  byId("open-about").addEventListener("click", () => about.showModal());
  byId("close-about").addEventListener("click", () => about.close());
  byId("download-csv").addEventListener("click", () => {
    if (view === null) return;
    const content = tableCsv(view.units, state, nameOf, view.totalIndex, (y) => data.table.time(y));
    downloadCsv(content, `popmap_${state.scope}_${state.level}_${state.base}_${state.comparison}.csv`);
  });

  configureForScope();
  render(0);
}

function showLoadError(error: unknown): void {
  const message = document.createElement("p");
  message.className = "loading";
  message.textContent = `${t(browserLanguage(), "load_error")} (${String(error)})`;
  byId("map").replaceChildren(message);
  console.error(error);
}

loadScope(decodeScope(window.location.search)).then(start).catch(showLoadError);
