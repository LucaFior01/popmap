// Wiring: load the data, read the state from the URL, and redraw whenever a
// control changes. Every change of setting goes through `render`, so the
// map, legend, notes, card and URL always describe the same state. Zooming
// and panning are handled by the map itself (map.ts), which reports the
// view back through `viewChanged`.
//
// The world is loaded and drawn first; Europe and Italy follow in the
// background and fade in as layers once they arrive (ADR 0029).

import { aboutContent, referenceLabel } from "./about";
import { cardContent } from "./card";
import type { Theme } from "./colour";
import { loadCartogram, type CartogramFile } from "./contiguous";
import { downloadCsv, tableCsv } from "./csv";
import { loadScope, type SiteData } from "./data";
import { dateLabel, t, unitName, type StringKey } from "./i18n";
import { LAYERS, PLACES, TIER_FADE, placeOf, tierOpacity, type LayerSpec } from "./layers";
import { markLegend, renderLegend } from "./legend";
import { MapCanvas, type Content, type LayerContent, type Palette } from "./map";
import { spansBreak, type ColourMetric } from "./metrics";
import { boxesOverlap, fitBox, panBy, pixelsPerRadian, placeAt, visibleBox, worldScale, type Frame, type GeoView } from "./projection";
import { POPULATION_LEVEL, SCOPES, WIDER_PLACE, type Scope } from "./scope";
import { type AppState, type Language, type MapType, type ScaleType, decodeState, defaultState, encodeState } from "./state";
import { THEME_CHOICES, resolveTheme, storeChoice, storedChoice, watchSystemTheme, type ThemeChoice } from "./theme";
import { colourScaleFor, layerExists, totalIndex, unitViews, type LayerData, type UnitView } from "./view";

const DRAG_MS = 180; // colour change while a slider is dragged: short, so it follows the hand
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

/** The canvas's colours, from the CSS custom properties of the map's element (ADR 0031). */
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
  if (place === "world") return worldView(frame);
  if (frame.width < 900) return fitBox(PLACES[place], frame, 0.2);
  const part: Frame = { width: frame.width * 0.68, height: frame.height };
  const fitted = fitBox(PLACES[place], part, 0.16);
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
  let playing: number | null = null;
  let content: Content | null = null;
  let themeChoice: ThemeChoice = storedChoice();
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
      if (features !== undefined) layers.set(spec.id, { spec, table: data.table, features, coarse });
    }
  }
  addScope(world);

  const exists = (spec: LayerSpec): boolean => layerExists(layers.get(spec.id), state.base, state.comparison);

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

  const baseRange = byId<HTMLInputElement>("base-range");
  const comparisonRange = byId<HTMLInputElement>("comparison-range");
  for (const range of [baseRange, comparisonRange]) {
    range.min = "0";
    range.max = String(years.length - 1);
    range.step = "1";
  }
  byId("first-year").textContent = String(years[0] ?? "");
  byId("last-year").textContent = String(years[years.length - 1] ?? "");
  const yearAt = (input: HTMLInputElement, fallback: number) => years[Math.round(Number(input.value))] ?? fallback;

  // ---- Rendering ----

  const nameOf = (unit: UnitView): string => unitName(state.lang, unit.layer.spec.level, unit.feature.properties);
  const worldIndex = (): number => {
    const layer = layers.get("world:country");
    return layer === undefined ? Number.NaN : totalIndex(layer.table, layer.features, state.base, state.comparison);
  };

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

  /** The population cartogram of `cartogramPlace`, or null while it downloads (ADR 0028). */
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
    const worldLayer = layers.get("world:country");
    if (state.map === "population") {
      const file = populationFile();
      const place = cartogramPlace();
      const layer = layers.get(`${place}:${POPULATION_LEVEL[place]}`);
      if (file !== null && layer !== undefined && exists(layer.spec)) {
        const units = unitViews(layer, state, () => false, worldLayer);
        return { layers: [], scale, population: { file, base: state.base, comparison: state.comparison, units } };
      }
    }
    const shown: LayerContent[] = LAYERS.filter(exists).map((spec) => {
      const layer = layers.get(spec.id) as LayerData;
      return { spec, units: unitViews(layer, state, exists, worldLayer) };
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
    if (comparison < base) lines.push(t(lang, "backwards"));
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
      if (onScreen) {
        for (const note of data.population.breaks) {
          if (spansBreak(base, comparison, [note])) lines.push(t(lang, "break_warning", { note: note[lang] }));
        }
        for (const year of new Set([base, comparison])) {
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
    if (population) {
      const shown = cartogramPlace();
      if (shown !== state.focus) {
        const name = (place: Scope) => t(lang, `scope_${place}` as StringKey);
        lines.push(t(lang, "population_wider", { place: name(state.focus), shown: name(shown) }));
      }
      const file = cartograms.get(shown);
      const label = (year: number) => dateLabel(lang, year);
      if (file === undefined) lines.push(t(lang, cartogramError ? "load_error" : "population_loading"));
      else {
        lines.push(t(lang, "population_note", { base: label(base), comparison: label(comparison) }));
        if (file.left_out.length > 0) lines.push(t(lang, "population_left_out", { count: file.left_out.length }));
      }
    }
    return [...new Set(lines)];
  }

  function showNotes(): void {
    byId("notes").replaceChildren(
      ...notes().map((line) => {
        const p = document.createElement("p");
        p.textContent = line;
        return p;
      }),
    );
  }

  function showCard(): void {
    const card = byId("card");
    const legend = byId("legend");
    if (hovered === null || content === null) {
      card.classList.add("empty");
      card.replaceChildren(t(state.lang, "card_hint"));
      markLegend(legend, content?.scale.domain ?? [0, 0, 1], null);
      return;
    }
    const unit = hovered;
    const colour = Number.isFinite(unit.value) ? content.scale.colour(unit.value) : "transparent";
    card.classList.remove("empty");
    card.replaceChildren(
      ...cardContent(unit, {
        state,
        name: nameOf(unit),
        breaks: scopes.get(unit.layer.spec.scope)?.population.breaks ?? [],
        worldIndex: worldIndex(),
        colour,
      }),
    );
    markLegend(legend, content.scale.domain, unit.value);
  }

  function syncControls(): void {
    baseRange.value = String(years.indexOf(state.base));
    comparisonRange.value = String(years.indexOf(state.comparison));
    const [low, high] = [Number(baseRange.value), Number(comparisonRange.value)].sort((a, b) => a - b);
    const span = Math.max(1, years.length - 1);
    const fill = byId("range-fill");
    fill.style.left = `${((low ?? 0) / span) * 100}%`;
    fill.style.width = `${(((high ?? 0) - (low ?? 0)) / span) * 100}%`;
    byId("base-label").textContent = String(state.base);
    byId("comparison-label").textContent = String(state.comparison);
    byId("period").textContent = `${state.base} → ${state.comparison}`;
    for (const button of all("[data-map]")) button.setAttribute("aria-pressed", String(button.dataset["map"] === state.map));
    for (const button of all("[data-lang]")) button.setAttribute("aria-pressed", String(button.dataset["lang"] === state.lang));
    byId<HTMLSelectElement>("metric").value = state.metric;
    byId<HTMLInputElement>("relative").checked = state.relative;
    for (const input of all<HTMLInputElement>("input[name=scale]")) input.checked = input.value === state.scale;
    const play = byId("play");
    play.setAttribute("aria-pressed", String(playing !== null));
    play.setAttribute("aria-label", t(state.lang, playing === null ? "play" : "pause"));
    showPlace();
  }

  function showPlace(): void {
    const view = canvas.view;
    const centre = placeAt(view, canvas.size, [canvas.size.width / 2, canvas.size.height / 2]);
    const place =
      state.map === "population" ? cartogramPlace() : centre === null ? "world" : placeOf(centre, pixelsPerRadian(view, canvas.size));
    for (const button of all<HTMLButtonElement>("[data-place]")) {
      const name = button.dataset["place"] as Scope;
      button.setAttribute("aria-current", String(name === place));
      // In the cartogram, a place without figures for both years is greyed
      // out rather than offered and then replaced by the world (ADR 0033).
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
    canvas.setContent(content, duration);
    const [low, , high] = content.scale.domain;
    const values = content.population ? content.population.units : content.layers.flatMap((l) => l.units);
    renderLegend(byId("legend"), {
      scale: content.scale,
      metric: state.metric,
      relative: state.relative,
      lang,
      beyond: { low: values.some((u) => u.value < low), high: values.some((u) => u.value > high) },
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

  baseRange.addEventListener("input", () => update({ base: yearAt(baseRange, state.base) }, DRAG_MS));
  comparisonRange.addEventListener("input", () => {
    const comparison = yearAt(comparisonRange, state.comparison);
    stopPlaying();
    update({ comparison }, DRAG_MS);
  });
  // The thumb nearer the pointer comes to the front, so either can be dragged where they meet.
  byId("dual-range").addEventListener("pointerdown", (event) => {
    const box = baseRange.getBoundingClientRect();
    const position = ((event.clientX - box.left) / box.width) * (years.length - 1);
    const nearBase = Math.abs(position - Number(baseRange.value)) < Math.abs(position - Number(comparisonRange.value));
    baseRange.style.zIndex = nearBase ? "2" : "1";
    comparisonRange.style.zIndex = nearBase ? "1" : "2";
  });

  function stopPlaying(): void {
    if (playing !== null) window.clearInterval(playing);
    playing = null;
    syncControls();
  }

  // Play: the comparison year runs from the base year to the latest. A long
  // period steps faster, so a whole run takes about 15 seconds at most.
  byId("play").addEventListener("click", () => {
    if (playing !== null) {
      stopPlaying();
      return;
    }
    const steps = years.length - 1 - years.indexOf(state.base);
    const stepMs = Math.max(220, Math.min(700, 15_000 / Math.max(1, steps)));
    update({ comparison: years[Math.min(years.length - 1, years.indexOf(state.base) + 1)] ?? state.base });
    playing = window.setInterval(() => {
      const next = years[years.indexOf(state.comparison) + 1];
      if (next === undefined) {
        stopPlaying();
        return;
      }
      update({ comparison: next }, stepMs - 40);
    }, stepMs);
    syncControls();
  });

  for (const button of all("[data-map]")) {
    button.addEventListener("click", () => {
      const map = button.dataset["map"] as MapType;
      if (map === state.map) return;
      hovered = null;
      // The cartogram opens on the whole world, whatever the zoom: zooming
      // between places is the colour map's (ADR 0029). The place buttons still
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

  byId("zoom-in").addEventListener("click", () => canvas.zoomBy(2));
  byId("zoom-out").addEventListener("click", () => canvas.zoomBy(0.5));
  byId("zoom-reset").addEventListener("click", () => {
    if (state.map === "population") canvas.resetFlat();
    else void canvas.flyTo(worldView(canvas.size));
  });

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
    const table = tableCsv(unitsOnScreen(), state, nameOf, worldIndex());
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
