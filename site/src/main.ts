// Wiring: load the data, read the state from the URL, and redraw whenever a
// control changes. Every change of setting goes through `render`, so the
// map, legend, notes, card and URL always describe the same state. Zooming
// and panning are handled by the map itself (map.ts), which reports the
// view back through `viewChanged`.
//
// The world is loaded and drawn first; Europe and Italy follow in the
// background and fade in as layers once they arrive.

import { aboutContent, referenceLabel } from "./about";
import { cardContent } from "./card";
import type { Theme } from "./colour";
import { loadCartogram, type CartogramFile } from "./contiguous";
import { downloadCsv, tableCsv } from "./csv";
import { loadScope, type SiteData } from "./data";
import { dateLabel, t, unitName, type StringKey } from "./i18n";
import { LAYERS, PLACES, TIER_FADE, coversPeriod, placeOf, tierOpacity, type LayerSpec } from "./layers";
import { markLegend, renderLegend } from "./legend";
import { MapCanvas, type Content, type LayerContent, type Palette } from "./map";
import { spansBreak, type ColourMetric } from "./metrics";
import { boxesOverlap, fitBox, type Box, panBy, pixelsPerRadian, placeAt, visibleBox, worldScale, type Frame, type GeoView } from "./projection";
import { POPULATION_LEVEL, SCOPES, WIDER_PLACE, type Scope } from "./scope";
import { type AppState, type Language, type MapType, type ScaleType, decodeState, defaultState, encodeState } from "./state";
import { FIT_REGIONS, STORIES, currentStory, insideFit, type FitId, type Story } from "./stories";
import { storeHidden, storedHidden, toggleLabel } from "./notes";
import { THEME_CHOICES, resolveTheme, storeChoice, storedChoice, watchSystemTheme, type ThemeChoice } from "./theme";
import { Timeline, playPace } from "./timeline";
import { colourScaleFor, layerExists, neededFrom, referenceIndex, relativeReference, unitViews, type LayerData, type UnitView } from "./view";

const DRAG_MS = 180; // colour change while a handle is dragged: short, so it follows the hand
const CHANGE_MS = 500; // colour change for other settings
const URL_DELAY_MS = 300; // the URL follows the view once the map stops moving
const VIEW_DELAY_MS = 120; // the place buttons and notes follow the view after a pause

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (node === null) throw new Error(`Missing #${id} in index.html`);
  return node as T;
}

function all<T extends HTMLElement>(selector: string): T[] {
  return [...document.querySelectorAll<T>(selector)];
}

/** Put every fixed interface string in the page in `lang` (elements marked data-i18n). */
function applyStaticStrings(lang: Language): void {
  document.documentElement.lang = lang;
  for (const node of all("[data-i18n]")) node.textContent = t(lang, node.dataset["i18n"] as StringKey);
  for (const node of all("[data-i18n-label]")) {
    const label = t(lang, node.dataset["i18nLabel"] as StringKey);
    node.setAttribute("aria-label", label);
    node.title = label;
  }
}

function browserLanguage(): Language {
  return navigator.language.toLowerCase().startsWith("it") ? "it" : "en";
}

/** The canvas's colours, from the CSS custom properties of the map's element. */
function readPalette(root: HTMLElement): Palette {
  const style = getComputedStyle(root);
  const css = (name: string) => style.getPropertyValue(name).trim();
  return {
    sea: css("--map-sea"),
    graticule: css("--map-graticule"),
    border: css("--map-border"),
    borderFine: css("--map-border-fine"),
    highlight: css("--map-highlight"),
    noData: css("--map-nodata"),
    noDataLine: css("--map-nodata-line"),
    ghost: css("--map-ghost"),
    breakDot: css("--map-break"),
  };
}

/** The view of the whole world: a little more than the frame's width on a tall phone screen. */
function worldView(frame: Frame): GeoView {
  const portrait = frame.height > frame.width * 1.1;
  // On a phone, zoomed just short of where the projection starts to turn (projection.ts).
  return portrait ? { lon: 15, lat: 22, zoom: 1.35 } : { lon: 10, lat: 12, zoom: 1 };
}

/**
 * The view the World / Europe / Italy buttons fly to. On a wide screen the
 * place is fitted to the right-hand part, clear of the headline.
 */
function placeView(place: Scope, frame: Frame): GeoView {
  return place === "world" ? worldView(frame) : boxView(PLACES[place], frame);
}

/** The view of a box of longitudes and latitudes, clear of the headline on a wide screen. */
function boxView(box: Box, frame: Frame): GeoView {
  if (frame.width < 900) return fitBox(box, frame, 0.2);
  const part: Frame = { width: frame.width * 0.68, height: frame.height };
  const fitted = fitBox(box, part, 0.16);
  // Zooms are multiples of the frame's world scale: convert from the part's to the whole frame's.
  const zoom = (fitted.zoom * worldScale(part)) / worldScale(frame);
  return panBy({ ...fitted, zoom }, frame, frame.width * 0.12, 0);
}

function start(world: SiteData): void {
  const root = byId("popmap");
  const query = new URLSearchParams(window.location.search);
  const embedded = query.get("embed") === "1";
  if (embedded) root.dataset["embed"] = "";

  const years = world.table.years; // every year any layer has (1950–2026)
  let state: AppState = decodeState(window.location.search, years, defaultState(years, browserLanguage()));
  const scopes = new Map<Scope, SiteData>([["world", world]]);
  const layers = new Map<string, LayerData>();
  const cartograms = new Map<Scope, CartogramFile>();
  let cartogramError = false;
  let hovered: UnitView | null = null;
  let pinned: string | null = null; // "layer id|unit id" of the place whose card stays on screen
  let playing: number | null = null;
  let storyFlight = false; // true while the map flies to a story's region
  let content: Content | null = null;
  let themeChoice: ThemeChoice = storedChoice();
  let notesHidden = storedHidden();
  let systemDark = watchSystemTheme((dark) => {
    systemDark = dark;
    applyTheme();
  });
  let theme: Theme = resolveTheme(themeChoice, systemDark);

  function addScope(data: SiteData): void {
    scopes.set(data.scope, data);
    for (const spec of LAYERS.filter((l) => l.scope === data.scope)) {
      const features = data.units[spec.level];
      const coarse = new Map((data.coarse[spec.level] ?? []).map((f) => [f.properties.unit_id, f]));
      const areas = data.areas.levels[spec.level] ?? {};
      if (features !== undefined) layers.set(spec.id, { spec, table: data.table, features, coarse, areas });
    }
  }
  addScope(world);

  const exists = (spec: LayerSpec): boolean => layerExists(layers.get(spec.id), neededFrom(state), state.comparison);

  const mapContainer = byId("map");
  mapContainer.replaceChildren();
  const canvas = new MapCanvas(
    mapContainer,
    {
      onView: (view) => viewChanged(view),
      onHover: (unit) => {
        hovered = unit;
        showCard();
      },
      // A click pins the card of what was clicked, so it stays while Play
      // runs; a click on the same place or on the sea unpins it.
      onSelect: (unit) => {
        const key = unit === null ? null : `${unit.layer.spec.id}|${unit.unitId}`;
        pin(key === pinned ? null : key);
      },
    },
    embedded,
  );

  // ---- Theme ----

  function applyTheme(): void {
    theme = resolveTheme(themeChoice, systemDark);
    root.dataset["theme"] = theme;
    for (const button of all("[data-theme-choice]")) {
      button.setAttribute("aria-pressed", String(button.dataset["themeChoice"] === themeChoice));
    }
    canvas.setPalette(readPalette(root));
    render(0);
  }

  // ---- The years ----

  const timeline = new Timeline(byId("timeline"), years, (base, comparison, ending) => {
    if (playing !== null) stopPlaying();
    update({ base, comparison }, ending ? CHANGE_MS : DRAG_MS);
  });

  // ---- Rendering ----

  const nameOf = (unit: UnitView): string => unitName(state.lang, unit.layer.spec.level, unit.feature.properties);
  /** What "relative to" compares with: Italy or the EU when in focus, else the world. */
  const reference = () => relativeReference([...layers.values()], state);
  let drawnReference: string | undefined; // the reference the colours on screen were computed with

  /**
   * The place the population cartogram shows: the one in focus if its
   * figures cover both years, else the nearest wider one that does. Europe
   * starts in 2014, so a period from 1950 zoomed on Europe shows the world's
   * cartogram rather than nothing, and a note says so.
   */
  function cartogramPlace(): Scope {
    let place: Scope | null = state.focus;
    while (place !== null) {
      if (hasCartogram(place)) return place;
      place = WIDER_PLACE[place];
    }
    return "world";
  }

  /** Whether a place's cartogram has figures for both chosen years (and its data has loaded). */
  function hasCartogram(place: Scope): boolean {
    const layer = layers.get(`${place}:${POPULATION_LEVEL[place]}`);
    return layer !== undefined && exists(layer.spec);
  }

  /** The population cartogram of `cartogramPlace`, or null while it downloads. */
  function populationFile(): CartogramFile | null {
    const scope = cartogramPlace();
    const found = cartograms.get(scope);
    if (found !== undefined) return found;
    loadCartogram(scope, POPULATION_LEVEL[scope])
      .then((file) => {
        cartograms.set(scope, file);
        if (state.map === "population" && cartogramPlace() === scope) render(0);
      })
      .catch((error: unknown) => {
        cartogramError = true;
        console.error(error);
        render(0);
      });
    return null;
  }

  function buildContent(): Content {
    const data = [...layers.values()];
    const scale = colourScaleFor(data, state, theme);
    const ref = reference();
    if (state.map === "population") {
      const file = populationFile();
      const place = cartogramPlace();
      const layer = layers.get(`${place}:${POPULATION_LEVEL[place]}`);
      if (file !== null && layer !== undefined && exists(layer.spec)) {
        const units = unitViews(layer, state, () => false, ref);
        return { layers: [], scale, population: { file, base: state.base, comparison: state.comparison, units } };
      }
    }
    const shown: LayerContent[] = LAYERS.filter(exists).map((spec) => {
      const layer = layers.get(spec.id) as LayerData;
      return { spec, units: unitViews(layer, state, exists, ref) };
    });
    return { layers: shown, scale, population: null };
  }

  /** Units on screen now: of the layers more than half faded in, or of the population cartogram. */
  function unitsOnScreen(): UnitView[] {
    if (content === null) return [];
    if (content.population !== null) return content.population.units;
    const scale = pixelsPerRadian(canvas.view, canvas.size);
    return content.layers.filter((l) => tierOpacity(l.spec.tier, scale) > 0.5).flatMap((l) => l.units);
  }

  function notes(): string[] {
    const { lang, base, comparison } = state;
    const lines: string[] = [];
    if (state.metric === "rate" && base === comparison) lines.push(t(lang, "rate_same_year"));
    const view = canvas.view;
    const scale = pixelsPerRadian(view, canvas.size);
    const centre = placeAt(view, canvas.size, [canvas.size.width / 2, canvas.size.height / 2]);
    const population = state.map === "population";
    const visible = visibleBox(view, canvas.size);
    for (const scope of SCOPES) {
      const data = scopes.get(scope);
      if (data === undefined) continue;
      const scopeLayers = LAYERS.filter((l) => l.scope === scope);
      const inView = scope === "world" || visible === null || boxesOverlap(PLACES[scope], visible);
      const onScreen = population
        ? cartogramPlace() === scope
        : scope === "world" || (inView && scopeLayers.some((l) => exists(l) && tierOpacity(l.tier, scale) > 0.5));
      // Density looks at the comparison year alone: breaks in the series between two years do not touch it.
      const density = state.metric === "density";
      if (onScreen) {
        for (const note of density ? [] : data.population.breaks) {
          if (spansBreak(base, comparison, [note])) lines.push(t(lang, "break_warning", { note: note[lang] }));
        }
        for (const year of new Set(density ? [comparison] : [base, comparison])) {
          if (data.table.yearsFlagged("estimate").includes(year)) lines.push(t(lang, "estimate_warning", { year }));
          if (data.table.yearsFlagged("projection").includes(year)) lines.push(t(lang, "projection_warning", { year }));
        }
      }
      // Detail this period does not have, where the view would show it.
      if (!population && scope !== "world" && !scopeLayers.some(exists) && centre !== null) {
        const [[w, s], [e, n]] = PLACES[scope];
        const over = centre[0] >= w && centre[0] <= e && centre[1] >= s && centre[1] <= n;
        if (over && scale >= TIER_FADE[1][0]) lines.push(t(lang, `detail_missing_${scope}` as StringKey));
      }
    }
    // Regions without figures are left out and show their country; only countries are hatched.
    if (unitsOnScreen().some((u) => !u.hasData && u.layer.spec.tier === 0)) lines.push(t(lang, "no_data_note"));
    // Dots on the map only; the cartogram's shapes are too small for them, so the card says it.
    if (unitsOnScreen().some((u) => u.broken)) {
      lines.push(t(lang, content?.population ? "break_card_note" : "break_dots_note"));
    }
    // Only Italy reports its corrections; say so wherever the option is on and Italy is in the period.
    const italy = scopes.get("italy");
    if (state.corrections && state.metric !== "density" && italy !== undefined && coversPeriod(italy.table.years, base, comparison)) {
      lines.push(t(lang, "corrections_note"));
    }
    if (population) {
      const shown = cartogramPlace();
      if (shown !== state.focus) {
        const name = (place: Scope) => t(lang, `scope_${place}` as StringKey);
        lines.push(t(lang, "population_wider", { place: name(state.focus), shown: name(shown) }));
      }
      const file = cartograms.get(shown);
      const label = (year: number) => dateLabel(lang, year);
      if (file !== undefined) {
        lines.push(t(lang, "population_note", { base: label(base), comparison: label(comparison) }));
        if (file.left_out.length > 0) lines.push(t(lang, "population_left_out", { count: file.left_out.length }));
      }
    }
    return [...new Set(lines)];
  }

  /** What the page is waiting for. Unlike the notes, it cannot be hidden. */
  function status(): string {
    if (state.map !== "population" || cartograms.has(cartogramPlace())) return "";
    return t(state.lang, cartogramError ? "load_error" : "population_loading");
  }

  function showNotes(): void {
    const waiting = byId("status");
    waiting.textContent = status();
    waiting.hidden = waiting.textContent === "";
    const lines = notes();
    const toggle = byId("notes-toggle");
    toggle.hidden = lines.length === 0;
    toggle.textContent = toggleLabel(state.lang, notesHidden, lines.length);
    toggle.setAttribute("aria-expanded", String(!notesHidden));
    byId("notes").replaceChildren(
      ...(notesHidden ? [] : lines).map((line) => {
        const p = document.createElement("p");
        p.textContent = line;
        return p;
      }),
    );
  }

  function toggleNotes(): void {
    notesHidden = !notesHidden;
    storeHidden(notesHidden);
    showNotes();
    showCard();
  }

  function pin(key: string | null): void {
    pinned = key;
    canvas.setPinned(key);
    showCard();
  }

  /** The pinned place, with its figures for the current years, or null. */
  function pinnedUnit(): UnitView | null {
    if (pinned === null || content === null) return null;
    const [layerId, unitId] = pinned.split("|");
    if (content.population !== null) {
      return content.population.units.find((u) => u.layer.spec.id === layerId && u.unitId === unitId) ?? null;
    }
    // From the layer's data, not from what is drawn: a pinned province keeps
    // its card (saying "no data") when the period has no provincial figures.
    const layer = layers.get(layerId ?? "");
    if (layer === undefined) return null;
    return unitViews(layer, state, exists, reference()).find((u) => u.unitId === unitId) ?? null;
  }

  function showCard(): void {
    const card = byId("card");
    const legend = byId("legend");
    const shown = pinnedUnit() ?? hovered;
    card.classList.toggle("pinned", pinned !== null);
    if (shown === null || content === null) {
      card.classList.add("empty");
      card.replaceChildren(t(state.lang, "card_hint"));
      markLegend(legend, content?.scale.domain ?? [0, 0, 1], null);
      return;
    }
    const unit = shown;
    const colour = Number.isFinite(unit.value) ? content.scale.colour(unit.value) : "transparent";
    card.classList.remove("empty");
    const parts = cardContent(unit, {
      state,
      name: nameOf(unit),
      breaks: scopes.get(unit.layer.spec.scope)?.population.breaks ?? [],
      reference: reference()?.name ?? "world",
      referenceIndex: referenceIndex(reference(), state),
      colour,
      notesHidden,
      onToggleNotes: () => {
        toggleNotes();
        card.querySelector<HTMLElement>(".notes-toggle")?.focus({ preventScroll: true });
      },
    });
    if (pinned !== null) {
      const unpin = document.createElement("button");
      unpin.type = "button";
      unpin.className = "card-unpin";
      unpin.textContent = "×";
      unpin.setAttribute("aria-label", t(state.lang, "card_unpin"));
      unpin.title = t(state.lang, "card_unpin");
      unpin.addEventListener("click", () => pin(null));
      parts.unshift(unpin);
    } else {
      const hint = document.createElement("p");
      hint.className = "card-pin-hint";
      hint.textContent = t(state.lang, "card_pin_hint");
      parts.push(hint);
    }
    card.replaceChildren(...parts);
    markLegend(legend, content.scale.domain, unit.value, content.scale.log);
  }

  function syncControls(): void {
    timeline.set(state.base, state.comparison, {
      start: `${t(state.lang, "base_year")} ${state.base}`,
      end: `${t(state.lang, "comparison_year")} ${state.comparison}`,
    });
    for (const button of all("[data-map]")) button.setAttribute("aria-pressed", String(button.dataset["map"] === state.map));
    for (const button of all("[data-lang]")) button.setAttribute("aria-pressed", String(button.dataset["lang"] === state.lang));
    byId<HTMLSelectElement>("metric").value = state.metric;
    // Density is not a change, so "relative to the world" means nothing for it.
    const relative = byId<HTMLInputElement>("relative");
    relative.checked = state.relative && state.metric !== "density";
    relative.disabled = state.metric === "density";
    relative.title = state.metric === "density" ? t(state.lang, "density_relative_off") : "";
    byId("relative-label").textContent = t(state.lang, `relative_${reference()?.name ?? "world"}`);
    byId<HTMLInputElement>("corrections").checked = state.corrections;
    for (const input of all<HTMLInputElement>("input[name=scale]")) input.checked = input.value === state.scale;
    const play = byId("play");
    play.setAttribute("aria-pressed", String(playing !== null));
    play.setAttribute("aria-label", t(state.lang, playing === null ? "play" : "pause"));
    showStories();
    showPlace();
  }

  function showPlace(): void {
    const view = canvas.view;
    const centre = placeAt(view, canvas.size, [canvas.size.width / 2, canvas.size.height / 2]);
    const place =
      state.map === "population" ? cartogramPlace() : centre === null ? "world" : placeOf(centre, pixelsPerRadian(view, canvas.size));
    const where = t(state.lang, `scope_${place}` as StringKey);
    if (state.metric === "density") {
      // Density looks at the comparison year alone.
      byId("period").textContent = `${t(state.lang, "metric_density")} · ${where} · ${state.comparison}`;
    } else {
      const relativeKey = `legend_title_relative_${reference()?.name ?? "world"}` as const;
      const measure = t(state.lang, state.relative ? relativeKey : `legend_title_${state.metric}`, { year: state.base });
      byId("period").textContent = `${measure} · ${where} · ${state.base}–${state.comparison}`;
    }
    for (const button of all<HTMLButtonElement>("[data-place]")) {
      const name = button.dataset["place"] as Scope;
      button.setAttribute("aria-current", String(name === place));
      // In the cartogram, a place without figures for both years is greyed
      // out rather than offered and then replaced by the world.
      const unavailable = state.map === "population" && !hasCartogram(name);
      button.disabled = unavailable;
      button.title = unavailable ? t(state.lang, "place_no_figures") : "";
    }
  }

  let urlTimer = 0;
  function writeUrl(): void {
    window.clearTimeout(urlTimer);
    urlTimer = window.setTimeout(() => {
      const extra = embedded ? "&embed=1" : "";
      window.history.replaceState(null, "", `?${encodeState(state)}${extra}`);
    }, URL_DELAY_MS);
  }

  function render(duration: number): void {
    const { lang } = state;
    applyStaticStrings(lang);
    syncControls();
    content = buildContent();
    drawnReference = reference()?.name;
    canvas.setContent(content, duration);
    const [low, , high] = content.scale.domain;
    const values = content.population ? content.population.units : content.layers.flatMap((l) => l.units);
    renderLegend(byId("legend"), {
      scale: content.scale,
      metric: state.metric,
      relative: state.relative,
      reference: reference()?.name ?? "world",
      lang,
      base: state.base,
      comparison: state.comparison,
      beyond: { low: values.some((u) => u.value < low), high: values.some((u) => u.value > high) },
      breaks: !content.population && unitsOnScreen().some((u) => u.broken),
    });
    showNotes();
    showCard();
    canvas.canvas.setAttribute(
      "aria-label",
      t(lang, "map_label", { base: dateLabel(lang, state.base), comparison: dateLabel(lang, state.comparison) }),
    );
    writeUrl();
  }

  let viewTimer = 0;
  /** The map moved: remember the view, and update what depends on it (but not the colours). */
  function viewChanged(view: GeoView): void {
    if (state.map !== "population") {
      const centre = placeAt(view, canvas.size, [canvas.size.width / 2, canvas.size.height / 2]);
      const focus = centre === null ? "world" : placeOf(centre, pixelsPerRadian(view, canvas.size));
      state = { ...state, view, focus };
    }

    if (content === null) return;
    // The rest can wait until the map stops moving for a moment.
    window.clearTimeout(viewTimer);
    viewTimer = window.setTimeout(() => {
      // A story's fitted colours hold while the map stays on its region;
      // not checked during the flight there.
      const fit = state.fit;
      if (fit !== null && !storyFlight) {
        const centre = placeAt(canvas.view, canvas.size, [canvas.size.width / 2, canvas.size.height / 2]);
        if (centre === null || !insideFit(fit, centre)) {
          update({ fit: null });
          return;
        }
      }
      // Zooming into Italy or Europe changes what "relative to" compares with: recolour.
      if (state.relative && state.metric !== "density" && reference()?.name !== drawnReference) {
        render(CHANGE_MS);
        return;
      }
      showPlace();
      showNotes();
      writeUrl();
    }, VIEW_DELAY_MS);
  }

  function update(change: Partial<AppState>, duration = CHANGE_MS): void {
    state = { ...state, ...change };
    render(duration);
  }

  // ---- Controls ----

  function stopPlaying(): void {
    if (playing !== null) window.clearInterval(playing);
    playing = null;
    syncControls();
  }

  // Play: the end handle runs from the start year to the latest, at a pace
  // set by the number of steps (playPace): few steps play slowly.
  // When the place in focus has its own years and the start is one of them
  // (Italy before 1982 has only census years), Play steps through those, so
  // the place's own detail stays on screen at every step instead of
  // flickering back to the country between censuses.
  byId("play").addEventListener("click", () => {
    if (playing !== null) {
      stopPlaying();
      return;
    }
    const own = scopes.get(state.focus)?.table.years ?? years;
    const run = (own.includes(state.base) ? own : years).filter((year) => year > state.base);
    if (run.length === 0) return;
    const { stepMs, tweenMs } = playPace(run.length);
    let step = 0;
    update({ comparison: run[0] ?? state.base }, tweenMs);
    playing = window.setInterval(() => {
      step += 1;
      const next = run[step];
      if (next === undefined) {
        stopPlaying();
        return;
      }
      update({ comparison: next }, tweenMs);
    }, stepMs);
    syncControls();
  });

  for (const button of all("[data-map]")) {
    button.addEventListener("click", () => {
      const map = button.dataset["map"] as MapType;
      if (map === state.map) return;
      hovered = null;
      // The cartogram opens on the whole world, whatever the zoom: zooming
      // between places is the colour map's. The place buttons still
      // pick Europe's or Italy's cartogram.
      if (map === "population") {
        update({ map, focus: "world" });
        canvas.resetFlat();
      } else update({ map });
    });
  }
  for (const button of all("[data-place]")) {
    button.addEventListener("click", () => {
      const place = button.dataset["place"] as Scope;
      if (state.fit !== null) update({ fit: null });
      if (state.map === "population") {
        hovered = null;
        update({ focus: place }, 0);
        canvas.resetFlat();
        return;
      }
      void canvas.flyTo(placeView(place, canvas.size));
    });
  }
  for (const button of all("[data-lang]")) {
    button.addEventListener("click", () => update({ lang: button.dataset["lang"] as Language }, 0));
  }
  for (const button of all("[data-theme-choice]")) {
    button.addEventListener("click", () => {
      themeChoice = (button.dataset["themeChoice"] as ThemeChoice | undefined) ?? "system";
      if (!THEME_CHOICES.includes(themeChoice)) themeChoice = "system";
      storeChoice(themeChoice);
      applyTheme();
    });
  }
  byId<HTMLSelectElement>("metric").addEventListener("change", (event) =>
    update({ metric: (event.target as HTMLSelectElement).value as ColourMetric }),
  );
  byId<HTMLInputElement>("relative").addEventListener("change", (event) =>
    update({ relative: (event.target as HTMLInputElement).checked }),
  );
  byId<HTMLInputElement>("corrections").addEventListener("change", (event) =>
    update({ corrections: (event.target as HTMLInputElement).checked }),
  );
  for (const input of all<HTMLInputElement>("input[name=scale]")) {
    input.addEventListener("change", () => update({ scale: input.value as ScaleType }));
  }

  const settingsButton = byId("open-settings");
  const settingsPanel = byId("settings-panel");
  const toggleSettings = (open: boolean) => {
    settingsPanel.hidden = !open;
    settingsButton.setAttribute("aria-expanded", String(open));
  };
  settingsButton.addEventListener("click", () => toggleSettings(settingsPanel.hidden === true));
  document.addEventListener("pointerdown", (event) => {
    if (!settingsPanel.hidden && !(event.target as Element).closest(".settings")) toggleSettings(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !settingsPanel.hidden) {
      toggleSettings(false);
      settingsButton.focus();
    }
  });

  byId("notes-toggle").addEventListener("click", toggleNotes);
  byId("zoom-in").addEventListener("click", () => canvas.zoomBy(2));
  byId("zoom-out").addEventListener("click", () => canvas.zoomBy(0.5));
  byId("zoom-reset").addEventListener("click", () => {
    if (state.fit !== null) update({ fit: null });
    if (state.map === "population") canvas.resetFlat();
    else void canvas.flyTo(worldView(canvas.size));
  });

  // ---- Stories ----

  const storiesButton = byId("open-stories");
  const storiesMenu = byId("stories-menu");
  const toggleStories = (open: boolean) => {
    storiesMenu.hidden = !open;
    storiesButton.setAttribute("aria-expanded", String(open));
  };
  storiesButton.addEventListener("click", () => toggleStories(storiesMenu.hidden === true));
  document.addEventListener("pointerdown", (event) => {
    if (!storiesMenu.hidden && !(event.target as Element).closest(".stories")) toggleStories(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pinned !== null && storiesMenu.hidden) pin(null);
    if (event.key === "Escape" && !storiesMenu.hidden) {
      toggleStories(false);
      storiesButton.focus();
    }
  });
  byId("fit-reset").addEventListener("click", () => update({ fit: null }));

  /** Show a story: its years and map, its colours, and a flight to its region. */
  function playStory(story: Story): void {
    stopPlaying();
    toggleStories(false);
    hovered = null;
    const focus: Scope = story.fit === "europe" ? "europe" : story.fit === "italy" || story.fit === "south" ? "italy" : "world";
    update({ base: story.base, comparison: story.comparison, map: story.map, fit: story.fit, focus });
    if (story.map === "population") {
      canvas.resetFlat();
      return;
    }
    const target = story.fit === null ? worldView(canvas.size) : boxView(FIT_REGIONS[story.fit].box, canvas.size);
    storyFlight = true;
    void canvas.flyTo(target).then(() => {
      storyFlight = false;
    });
  }

  /** The stories menu in the current language, with the story on screen marked. */
  function showStories(): void {
    const shown = currentStory(state);
    const items = STORIES.map((story) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "story";
      button.setAttribute("aria-pressed", String(story === shown));
      const title = document.createElement("strong");
      title.textContent = t(state.lang, `story_${story.id}` as StringKey);
      const period = document.createElement("span");
      period.className = "story-period";
      period.textContent = `${story.base}–${story.comparison}`;
      const dek = document.createElement("span");
      dek.className = "story-dek";
      dek.textContent = t(state.lang, `story_${story.id}_dek` as StringKey);
      button.append(title, period, dek);
      button.addEventListener("click", () => playStory(story));
      item.append(button);
      return item;
    });
    byId("stories-list").replaceChildren(...items);
    storiesButton.classList.toggle("active", shown !== null);
    const note = byId("fit-note");
    note.hidden = state.fit === null;
    if (state.fit !== null) {
      byId("fit-text").textContent = t(state.lang, "fit_note", { place: t(state.lang, `fit_${state.fit}` as StringKey) });
    }
  }

  const about = byId<HTMLDialogElement>("about");
  byId("open-about").addEventListener("click", () => {
    const lang = state.lang;
    const body: HTMLElement[] = [];
    const how = document.createElement("p");
    how.textContent = t(lang, "about_how_value");
    const howTitle = document.createElement("h3");
    howTitle.textContent = t(lang, "about_how");
    body.push(howTitle, how);
    for (const scope of SCOPES) {
      const data = scopes.get(scope);
      if (data === undefined) continue;
      const heading = document.createElement("h2");
      heading.className = "about-scope";
      heading.textContent = `${t(lang, `scope_${scope}` as StringKey)} · ${referenceLabel(data, lang)}`;
      body.push(heading, ...aboutContent(data, lang));
    }
    byId("about-body").replaceChildren(...body);
    about.showModal();
  });
  byId("close-about").addEventListener("click", () => about.close());
  byId("download-csv").addEventListener("click", () => {
    const ref = reference();
    const table = tableCsv(unitsOnScreen(), state, nameOf, ref?.name ?? "world", referenceIndex(ref, state));
    downloadCsv(table, `popmap_${state.base}_${state.comparison}.csv`);
  });

  // ---- Start ----

  theme = resolveTheme(themeChoice, systemDark);
  root.dataset["theme"] = theme;
  canvas.setPalette(readPalette(root));
  for (const button of all("[data-theme-choice]")) {
    button.setAttribute("aria-pressed", String(button.dataset["themeChoice"] === themeChoice));
  }
  canvas.setView(state.view ?? placeView(state.focus, canvas.size));
  render(0);

  // The other sources load in the background; their layers fade in on arrival.
  for (const scope of ["europe", "italy"] as const) {
    loadScope(scope)
      .then((data) => {
        addScope(data);
        render(CHANGE_MS);
      })
      .catch((error: unknown) => console.error(error));
  }
}

function showLoadError(error: unknown): void {
  const message = document.createElement("p");
  message.className = "loading";
  message.textContent = `${t(browserLanguage(), "load_error")} (${String(error)})`;
  byId("map").replaceChildren(message);
  console.error(error);
}

loadScope("world").then(start).catch(showLoadError);
