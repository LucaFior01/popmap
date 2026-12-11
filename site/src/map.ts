// Drawing the one continuous map on a canvas (ADR 0029), and the user's
// zooming, panning and pointing at it.
//
// The map is redrawn from scratch on every animation frame that needs it:
// the sea, the graticule, then each layer, faded by the zoom, then the
// borders and the highlighted unit. A canvas is used instead of SVG because
// zooming reprojects every visible outline on every frame; SVG cannot do
// that 60 times a second for thousands of shapes.
//
// While only colours change (dragging a year), the projected outlines are
// kept as Path2D objects and refilled. Colours and cartogram sizes tween
// from their old to their new value, so a change of year is smooth.
//
// The population cartogram (ADR 0028) is a flat picture instead: its shapes
// are drawn in the file's own coordinates and zoomed with the canvas
// transform, and a change of comparison year morphs them point by point.

import { geoBounds, geoGraticule10, geoPath, type GeoPermissibleObjects, type GeoProjection } from "d3-geo";
import { interpolateRgb, interpolateZoom } from "d3-interpolate";
import { drawingOrder } from "./cartogram";
import type { ColourScale } from "./colour";
import { blendShapes, type CartogramFile, type CartogramShape, yearShapes } from "./contiguous";
import { tierOpacity, type LayerSpec } from "./layers";
import {
  adaptiveProjection,
  boxesOverlap,
  panBy,
  pixelsPerRadian,
  zoomAround,
  visibleBox,
  type Box,
  type Frame,
  type GeoView,
  type Point,
} from "./projection";
import type { UnitView } from "./view";

/** The map's colours that are not data colours, read from the CSS (ADR 0031). */
export interface Palette {
  sea: string;
  graticule: string;
  border: string; // between countries
  borderFine: string; // between regions and provinces
  highlight: string;
  noData: string;
  noDataLine: string;
  ghost: string;
}

/** One layer to draw: its units for the current years, all sharing one colour scale. */
export interface LayerContent {
  spec: LayerSpec;
  units: UnitView[];
}

/** What the population cartogram shows (ADR 0028). */
export interface PopulationContent {
  file: CartogramFile;
  base: number;
  comparison: number;
  units: UnitView[]; // for the colours and the hover card
}

export interface Content {
  layers: LayerContent[]; // the layers that exist for the period, in drawing order
  scale: ColourScale;
  cartogram: boolean; // the change cartogram (ADR 0012)
  population: PopulationContent | null; // set: the population cartogram replaces the layers
}

export interface MapCallbacks {
  /** The view changed (zoom, pan or flight). */
  onView: (view: GeoView) => void;
  /** The unit under the pointer (or the crosshair) changed; null over nothing. */
  onHover: (unit: UnitView | null) => void;
}

interface Hit {
  unit: UnitView;
  path: Path2D;
  transform: DOMMatrix | null; // the change cartogram's scaling, if any
}

const WHEEL_SPEED = 0.0022;
/** From this many pixels per radian, the full shapes are drawn instead of the simplified ones. */
const DETAIL_PIXELS = 3000;
const KEY_PAN = 80;
const KEY_ZOOM = 1.6;

function reducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const easeInOut = (t: number): number => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

/** A flat view of the population cartogram: the middle, in file coordinates, and a zoom. */
interface FlatView {
  x: number;
  y: number;
  zoom: number;
}

export class MapCanvas {
  readonly canvas: HTMLCanvasElement;
  private readonly context: CanvasRenderingContext2D;
  private frame: Frame = { width: 1, height: 1 };
  private ratio = 1;
  private current: GeoView = { lon: 10, lat: 15, zoom: 1 };
  private flat: FlatView = { x: 0, y: 0, zoom: 1 };
  private content: Content | null = null;
  private palette: Palette | null = null;
  private hatch: CanvasPattern | null = null;

  // Projected outlines, rebuilt when the view or the content changes.
  private paths = new Map<string, Path2D | null>();
  private pathsKey = "";
  private readonly bounds = new WeakMap<object, [[number, number], [number, number]]>();
  private visible: Box | null = null; // what the frame shows, to skip shapes off screen
  private detailed = false; // full shapes rather than simplified ones
  private hits: Hit[] = [];

  // Tweens of colours and cartogram factors, by "layer|unit".
  private colourFrom = new Map<string, string>();
  private colourTo = new Map<string, string>();
  private factorFrom = new Map<string, number>();
  private factorTo = new Map<string, number>();
  private tweenStart = 0;
  private tweenDuration = 0;

  // The population cartogram's shapes: the morph runs from `shapesFrom` to `shapesTo`.
  private shapesFrom = new Map<string, CartogramShape>();
  private shapesTo = new Map<string, CartogramShape>();
  private ghostShapes = new Map<string, CartogramShape>();
  private shapesKey = "";

  private hovered: UnitView | null = null;
  private pointer: Point | null = null;
  private crosshair = false;
  private frameRequest = 0;
  private flight: { stop: () => void } | null = null;
  private readonly pointers = new Map<number, Point>();
  private dragged = false;

  constructor(
    container: HTMLElement,
    private readonly callbacks: MapCallbacks,
    private readonly touchScrollsPage: boolean,
  ) {
    this.canvas = document.createElement("canvas");
    this.canvas.className = "map-canvas";
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute("role", "application");
    this.canvas.style.touchAction = touchScrollsPage ? "pan-x pan-y" : "none";
    container.append(this.canvas);
    const context = this.canvas.getContext("2d");
    if (context === null) throw new Error("This browser cannot draw on a canvas.");
    this.context = context;
    new ResizeObserver(() => this.resize()).observe(container);
    this.listen();
    this.resize();
  }

  get view(): GeoView {
    return this.current;
  }

  get size(): Frame {
    return this.frame;
  }

  /** Jump to a view. */
  setView(view: GeoView): void {
    this.stopFlight();
    this.current = view;
    this.changed();
  }

  /**
   * Fly to a view along d3's smooth zoom path (van Wijk and Nuij 2003):
   * out, across and back in, at a speed that feels constant.
   */
  flyTo(target: GeoView, duration?: number): Promise<void> {
    this.stopFlight();
    const from = this.current;
    // Take the short way round the globe.
    const lon = target.lon - from.lon > 180 ? target.lon - 360 : target.lon - from.lon < -180 ? target.lon + 360 : target.lon;
    const path = interpolateZoom([from.lon, from.lat, 300 / from.zoom], [lon, target.lat, 300 / target.zoom]);
    const total = reducedMotion() ? 0 : (duration ?? Math.min(2600, Math.max(900, path.duration * 0.9)));
    if (total === 0) {
      this.setView(target);
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      let stopped = false;
      const start = performance.now();
      const step = (now: number): void => {
        if (stopped) return;
        const t = Math.min(1, (now - start) / total);
        const [x, y, w] = path(easeInOut(t));
        this.current = { lon: ((x + 540) % 360) - 180, lat: y, zoom: 300 / w };
        this.changed();
        if (t < 1) requestAnimationFrame(step);
        else {
          this.flight = null;
          resolve();
        }
      };
      this.flight = {
        stop: () => {
          stopped = true;
          resolve();
        },
      };
      requestAnimationFrame(step);
    });
  }

  /** Zoom in (factor above 1) or out about the middle, as the buttons do. */
  zoomBy(factor: number): void {
    const middle: Point = [this.frame.width / 2, this.frame.height / 2];
    if (this.content?.population) {
      this.flat = { ...this.flat, zoom: Math.max(0.5, Math.min(40, this.flat.zoom * factor)) };
      this.invalidate();
      return;
    }
    void this.flyTo(zoomAround(this.current, this.frame, middle, factor), 350);
  }

  /** Show the population cartogram whole again. */
  resetFlat(): void {
    this.flat = { x: 0, y: 0, zoom: 1 };
    this.invalidate();
  }

  setPalette(palette: Palette): void {
    this.palette = palette;
    this.hatch = this.makeHatch(palette);
    this.invalidate();
  }

  /**
   * New content: colours (and cartogram sizes) tween from what is on screen
   * to the new values over `duration` ms; 0 changes them at once.
   */
  setContent(content: Content, duration: number): void {
    const now = performance.now();
    const shown = (key: string): string | undefined => this.colourAt(key, now);
    const factorShown = (key: string): number => this.factorAt(key, now);
    const nextColours = new Map<string, string>();
    const nextFactors = new Map<string, number>();
    const units = content.population ? content.population.units.map((u) => ["pop", u] as const) : content.layers.flatMap((layer) => layer.units.map((u) => [layer.spec.id, u] as const));
    for (const [layer, unit] of units) {
      const key = `${layer}|${unit.unitId}`;
      nextColours.set(key, Number.isFinite(unit.value) ? content.scale.colour(unit.value) : "");
      nextFactors.set(key, content.cartogram ? unit.factor : 1);
    }
    const animate = duration > 0 && !reducedMotion();
    this.colourFrom = new Map([...nextColours.keys()].map((key) => [key, (animate ? shown(key) : undefined) ?? nextColours.get(key) ?? ""]));
    this.factorFrom = new Map([...nextFactors.keys()].map((key) => [key, animate && this.factorTo.has(key) ? factorShown(key) : (nextFactors.get(key) ?? 1)]));
    this.colourTo = nextColours;
    this.factorTo = nextFactors;
    this.tweenStart = now;
    this.tweenDuration = animate ? duration : 0;

    const population = content.population;
    if (population !== null) {
      const key = `${population.file.scope}:${population.file.level}`;
      const next = yearShapes(population.file, population.comparison);
      const sameFile = key === this.shapesKey;
      // Morph from the shapes on screen, unless this is a different file.
      this.shapesFrom = sameFile && animate ? this.currentShapes(now) : next;
      this.shapesTo = next;
      this.ghostShapes = yearShapes(population.file, population.base);
      if (!sameFile) this.flat = { x: 0, y: 0, zoom: 1 };
      this.shapesKey = key;
    } else {
      this.shapesKey = "";
    }
    this.content = content;
    this.pathsKey = "";
    this.hits = []; // they belong to the old content; the hover test redraws
    this.invalidate();
    this.refreshHover();
  }

  /** Show the crosshair (keyboard use) and report the unit under it. */
  private setCrosshair(on: boolean): void {
    this.crosshair = on;
    if (on) this.pointer = [this.frame.width / 2, this.frame.height / 2];
    this.refreshHover();
    this.invalidate();
  }

  // ---- Interaction ----

  private listen(): void {
    const canvas = this.canvas;
    canvas.addEventListener(
      "wheel",
      (event) => {
        event.preventDefault();
        // A trackpad pinch arrives as a wheel event with Ctrl held, in smaller steps.
        const speed = event.ctrlKey ? WHEEL_SPEED * 4 : WHEEL_SPEED;
        const unit = event.deltaMode === 1 ? 30 : 1;
        this.zoomAt([event.offsetX, event.offsetY], Math.exp(-event.deltaY * unit * speed));
      },
      { passive: false },
    );
    canvas.addEventListener("pointerdown", (event) => {
      if (event.pointerType === "touch" && this.touchScrollsPage && this.pointers.size === 0) {
        // Embedded: one finger scrolls the host page; the map waits for a second finger.
        this.pointers.set(event.pointerId, [event.offsetX, event.offsetY]);
        return;
      }
      this.pointers.set(event.pointerId, [event.offsetX, event.offsetY]);
      canvas.setPointerCapture(event.pointerId);
      this.dragged = false;
      this.stopFlight();
    });
    const release = (event: PointerEvent): void => {
      this.pointers.delete(event.pointerId);
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("pointerleave", (event) => {
      if (event.pointerType !== "mouse") return;
      this.pointer = null;
      this.refreshHover();
    });
    canvas.addEventListener("pointermove", (event) => {
      const point: Point = [event.offsetX, event.offsetY];
      const previous = this.pointers.get(event.pointerId);
      if (previous !== undefined && (event.buttons !== 0 || event.pointerType === "touch")) {
        const others = [...this.pointers.entries()].filter(([id]) => id !== event.pointerId);
        const other = others[0]?.[1];
        if (other !== undefined) {
          // Two fingers: zoom by the change in their distance, about their middle, and pan with it.
          const before = Math.hypot(previous[0] - other[0], previous[1] - other[1]);
          const after = Math.hypot(point[0] - other[0], point[1] - other[1]);
          const middle: Point = [(point[0] + other[0]) / 2, (point[1] + other[1]) / 2];
          if (before > 0) this.zoomAt(middle, after / before);
          this.panPixels((point[0] - previous[0]) / 2, (point[1] - previous[1]) / 2);
        } else if (!(event.pointerType === "touch" && this.touchScrollsPage)) {
          this.panPixels(point[0] - previous[0], point[1] - previous[1]);
        }
        this.pointers.set(event.pointerId, point);
        this.dragged = true;
        return;
      }
      if (this.crosshair) this.setCrosshair(false);
      this.pointer = point;
      this.refreshHover();
    });
    canvas.addEventListener("dblclick", (event) => this.zoomAt([event.offsetX, event.offsetY], 2, 300));
    canvas.addEventListener("click", () => {
      // A tap on a touch screen shows the card of what was tapped.
      if (!this.dragged) this.refreshHover();
    });
    canvas.addEventListener("keydown", (event) => {
      const moves: Record<string, Point> = {
        ArrowLeft: [KEY_PAN, 0],
        ArrowRight: [-KEY_PAN, 0],
        ArrowUp: [0, KEY_PAN],
        ArrowDown: [0, -KEY_PAN],
      };
      const move = moves[event.key];
      if (move !== undefined) this.panPixels(...move);
      else if (event.key === "+" || event.key === "=") this.zoomBy(KEY_ZOOM);
      else if (event.key === "-" || event.key === "_") this.zoomBy(1 / KEY_ZOOM);
      else return;
      event.preventDefault();
      this.setCrosshair(true);
    });
    canvas.addEventListener("focus", () => {
      if (canvas.matches(":focus-visible")) this.setCrosshair(true);
    });
    canvas.addEventListener("blur", () => this.setCrosshair(false));
  }

  private stopFlight(): void {
    this.flight?.stop();
    this.flight = null;
  }

  private zoomAt(point: Point, factor: number, duration = 0): void {
    if (this.content?.population) {
      const zoom = Math.max(0.5, Math.min(40, this.flat.zoom * factor));
      const scale = this.flatScale();
      // Keep the point under the pointer still.
      const [mx, my] = this.flatOrigin();
      const before = [(point[0] - mx) / (scale * this.flat.zoom), (point[1] - my) / (scale * this.flat.zoom)];
      const after = [(point[0] - mx) / (scale * zoom), (point[1] - my) / (scale * zoom)];
      this.flat = { x: this.flat.x + (before[0] ?? 0) - (after[0] ?? 0), y: this.flat.y + (before[1] ?? 0) - (after[1] ?? 0), zoom };
      this.invalidate();
      return;
    }
    const next = zoomAround(this.current, this.frame, point, factor);
    if (duration > 0) void this.flyTo(next, duration);
    else this.setView(next);
  }

  private panPixels(dx: number, dy: number): void {
    if (this.content?.population) {
      const scale = this.flatScale() * this.flat.zoom;
      this.flat = { ...this.flat, x: this.flat.x - dx / scale, y: this.flat.y - dy / scale };
      this.invalidate();
      return;
    }
    this.setView(panBy(this.current, this.frame, dx, dy));
  }

  private changed(): void {
    this.pathsKey = "";
    this.invalidate();
    this.callbacks.onView(this.current);
  }

  private resize(): void {
    const box = this.canvas.parentElement?.getBoundingClientRect();
    const width = Math.max(1, Math.round(box?.width ?? 1));
    const height = Math.max(1, Math.round(box?.height ?? 1));
    this.ratio = window.devicePixelRatio || 1;
    this.frame = { width, height };
    this.canvas.width = Math.round(width * this.ratio);
    this.canvas.height = Math.round(height * this.ratio);
    this.canvas.style.width = `${width}px`;
    this.canvas.style.height = `${height}px`;
    this.pathsKey = "";
    this.draw();
    // Not while the constructor runs: the page is not ready to hear yet.
    if (this.content !== null) this.callbacks.onView(this.current);
  }

  // ---- Hover ----

  private refreshHover(): void {
    const unit = this.pointer === null ? null : this.hitTest(this.pointer);
    if (unit?.unitId === this.hovered?.unitId && unit?.layer === this.hovered?.layer) return;
    this.hovered = unit;
    this.invalidate();
    this.callbacks.onHover(unit);
  }

  /** The unit drawn at a point: the last one drawn there wins, as it is on top. */
  private hitTest(point: Point): UnitView | null {
    if (this.hits.length === 0) this.draw();
    const [x, y] = [point[0] * this.ratio, point[1] * this.ratio];
    const context = this.context;
    for (let i = this.hits.length - 1; i >= 0; i -= 1) {
      const hit = this.hits[i];
      if (hit === undefined) continue;
      context.save();
      context.setTransform(this.baseTransform(hit.transform));
      const inside = context.isPointInPath(hit.path, x, y);
      context.restore();
      if (inside) return hit.unit;
    }
    return null;
  }

  private baseTransform(extra: DOMMatrix | null): DOMMatrix {
    const base = new DOMMatrix([this.ratio, 0, 0, this.ratio, 0, 0]);
    return extra === null ? base : base.multiply(extra);
  }

  // ---- Drawing ----

  private invalidate(): void {
    if (this.frameRequest !== 0) return;
    this.frameRequest = requestAnimationFrame(() => {
      this.frameRequest = 0;
      this.draw();
    });
  }

  private tweenProgress(now: number): number {
    if (this.tweenDuration === 0) return 1;
    return easeInOut(Math.min(1, (now - this.tweenStart) / this.tweenDuration));
  }

  private colourAt(key: string, now: number): string | undefined {
    const to = this.colourTo.get(key);
    const from = this.colourFrom.get(key);
    if (to === undefined) return undefined;
    const t = this.tweenProgress(now);
    if (t >= 1 || from === undefined || from === to || from === "" || to === "") return t >= 0.5 ? to : (from ?? to);
    return interpolateRgb(from, to)(t);
  }

  private factorAt(key: string, now: number): number {
    const to = this.factorTo.get(key) ?? 1;
    const from = this.factorFrom.get(key) ?? to;
    return from + (to - from) * this.tweenProgress(now);
  }

  private currentShapes(now: number): Map<string, CartogramShape> {
    const t = this.tweenProgress(now);
    const shapes = new Map<string, CartogramShape>();
    for (const [id, to] of this.shapesTo) {
      const from = this.shapesFrom.get(id);
      shapes.set(id, from === undefined ? to : blendShapes(from, to, t));
    }
    return shapes;
  }

  private makeHatch(palette: Palette): CanvasPattern | null {
    const tile = document.createElement("canvas");
    const size = Math.round(6 * (window.devicePixelRatio || 1));
    tile.width = size;
    tile.height = size;
    const context = tile.getContext("2d");
    if (context === null) return null;
    context.fillStyle = palette.noData;
    context.fillRect(0, 0, size, size);
    context.strokeStyle = palette.noDataLine;
    context.lineWidth = size / 6;
    context.beginPath();
    context.moveTo(-1, size + 1);
    context.lineTo(size + 1, -1);
    context.stroke();
    const pattern = this.context.createPattern(tile, "repeat");
    pattern?.setTransform(new DOMMatrix([1 / this.ratio, 0, 0, 1 / this.ratio, 0, 0]));
    return pattern;
  }

  private fillFor(key: string, now: number): string | CanvasPattern {
    const colour = this.colourAt(key, now);
    if (colour === undefined || colour === "") return this.hatch ?? this.palette?.noData ?? "#ccc";
    return colour;
  }

  private draw(): void {
    const context = this.context;
    const { width, height } = this.frame;
    context.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    this.hits = [];
    if (this.palette === null || this.content === null) return;
    const now = performance.now();
    if (this.content.population !== null) this.drawPopulation(now);
    else this.drawLayers(now);
    if (this.crosshair) this.drawCrosshair();
    // Keep drawing until the tweens have finished.
    if (this.tweenProgress(now) < 1) this.invalidate();
  }

  private drawCrosshair(): void {
    const context = this.context;
    const [x, y] = [this.frame.width / 2, this.frame.height / 2];
    context.strokeStyle = this.palette?.highlight ?? "#000";
    context.lineWidth = 1.5;
    context.beginPath();
    context.moveTo(x - 10, y);
    context.lineTo(x + 10, y);
    context.moveTo(x, y - 10);
    context.lineTo(x, y + 10);
    context.stroke();
  }

  /**
   * The outline of a unit in the current view, or null when it is off
   * screen. Zoomed out, the simplified shape is drawn (data.ts).
   */
  private outline(projection: GeoProjection, layer: LayerContent, unit: UnitView): Path2D | null {
    const key = `${layer.spec.id}|${unit.unitId}`;
    if (this.paths.has(key)) return this.paths.get(key) ?? null;
    let path: Path2D | null = null;
    if (this.onScreen(unit.feature)) {
      const coarse = this.detailed ? undefined : unit.layer.coarse?.get(unit.unitId);
      // d3 writes straight into the Path2D (it only calls moveTo, lineTo and
      // closePath), which is much faster than building an SVG string.
      path = new Path2D();
      geoPath(projection, path as unknown as CanvasRenderingContext2D)(coarse ?? unit.feature);
    }
    this.paths.set(key, path);
    return path;
  }

  /** True if a unit may be on screen: its box overlaps what the frame shows. */
  private onScreen(feature: GeoPermissibleObjects): boolean {
    if (this.visible === null) return true;
    let box = this.bounds.get(feature as object);
    if (box === undefined) {
      box = geoBounds(feature);
      this.bounds.set(feature as object, box);
    }
    return boxesOverlap(box, this.visible, 1);
  }

  private drawLayers(now: number): void {
    const content = this.content;
    const palette = this.palette;
    if (content === null || palette === null) return;
    const context = this.context;
    const projection = adaptiveProjection(this.current, this.frame);
    const scale = pixelsPerRadian(this.current, this.frame);
    const key = `${this.current.lon}|${this.current.lat}|${this.current.zoom}|${this.frame.width}|${this.frame.height}`;
    if (key !== this.pathsKey) {
      this.paths = new Map();
      this.pathsKey = key;
      this.visible = visibleBox(this.current, this.frame);
      this.detailed = scale >= DETAIL_PIXELS;
    }
    // The sea and the graticule have long edges that must curve: they are
    // drawn with d3's adaptive resampling, which the outlines skip (projection.ts).
    const path = geoPath(adaptiveProjection(this.current, this.frame).precision(0.5), context);

    context.beginPath();
    path({ type: "Sphere" });
    context.fillStyle = palette.sea;
    context.fill();
    context.beginPath();
    path(geoGraticule10());
    context.strokeStyle = palette.graticule;
    context.lineWidth = 0.6;
    context.stroke();

    const visible = content.layers
      .map((layer) => ({ layer, opacity: tierOpacity(layer.spec.tier, scale) }))
      .filter((entry) => entry.opacity > 0.001);

    for (const { layer, opacity } of visible) {
      context.globalAlpha = opacity;
      const units = content.cartogram
        ? drawingOrder(layer.units, (u) => this.factorAt(`${layer.spec.id}|${u.unitId}`, now))
        : layer.units;
      if (content.cartogram) {
        // The true outlines stay behind as thin ghost lines (ADR 0012).
        context.strokeStyle = palette.ghost;
        context.lineWidth = 0.6;
        for (const unit of units) {
          const outline = this.outline(projection, layer, unit);
          if (outline !== null) context.stroke(outline);
        }
      }
      for (const unit of units) {
        // A region or province without figures is left out, so the country
        // below shows through; only a country without figures is hatched.
        if (layer.spec.tier > 0 && !unit.hasData) continue;
        const outline = this.outline(projection, layer, unit);
        if (outline === null) continue;
        const unitKey = `${layer.spec.id}|${unit.unitId}`;
        context.fillStyle = this.fillFor(unitKey, now);
        let transform: DOMMatrix | null = null;
        if (content.cartogram) {
          const factor = this.factorAt(unitKey, now);
          const centre = projection([unit.feature.properties.cx, unit.feature.properties.cy]);
          if (centre !== null && factor !== 1) {
            transform = new DOMMatrix()
              .translate(centre[0], centre[1])
              .scale(factor)
              .translate(-centre[0], -centre[1]);
          }
        }
        if (transform !== null) {
          context.save();
          context.transform(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f);
          context.fill(outline);
          context.strokeStyle = palette.borderFine;
          context.lineWidth = 0.5 / transform.a;
          context.stroke(outline);
          context.restore();
        } else {
          context.fill(outline);
        }
        if (opacity > 0.5) this.hits.push({ unit, path: outline, transform });
      }
      if (!content.cartogram && layer.spec.tier > 0) {
        context.strokeStyle = palette.borderFine;
        context.lineWidth = layer.spec.tier === 1 ? 0.6 : 0.45;
        for (const unit of units) {
          if (!unit.hasData) continue;
          const outline = this.outline(projection, layer, unit);
          if (outline !== null) context.stroke(outline);
        }
      }
      context.globalAlpha = 1;
    }

    // Country borders on top of everything, a little heavier as the map zooms in.
    const world = content.layers.find((layer) => layer.spec.tier === 0);
    if (world !== undefined && !content.cartogram) {
      context.strokeStyle = palette.border;
      context.lineWidth = Math.min(2, 0.7 + scale / 2000);
      for (const unit of world.units) {
        const outline = this.outline(projection, world, unit);
        if (outline !== null) context.stroke(outline);
      }
    }

    const hovered = this.hits.find((hit) => hit.unit === this.hovered);
    if (hovered !== undefined) {
      context.save();
      if (hovered.transform !== null) {
        const t = hovered.transform;
        context.transform(t.a, t.b, t.c, t.d, t.e, t.f);
      }
      context.strokeStyle = palette.highlight;
      context.lineWidth = 2 / (hovered.transform?.a ?? 1);
      context.stroke(hovered.path);
      context.restore();
    }
  }

  /**
   * Pixels per file unit at zoom 1: the whole cartogram fits the frame, or
   * on a wide screen its right-hand part, clear of the headline.
   */
  private flatScale(): number {
    const file = this.content?.population?.file;
    if (file === undefined) return 1;
    const [x0, y0, x1, y1] = file.bbox;
    const share = this.frame.width >= 900 ? 0.66 : 0.92;
    return Math.min((this.frame.width * share) / (x1 - x0), (this.frame.height * 0.76) / (y1 - y0));
  }

  /** Where the middle of the population cartogram sits on screen. */
  private flatOrigin(): Point {
    const shift = this.frame.width >= 900 ? this.frame.width * 0.12 : 0;
    return [this.frame.width / 2 + shift, this.frame.height / 2];
  }

  private drawPopulation(now: number): void {
    const content = this.content;
    const palette = this.palette;
    const population = content?.population;
    if (content === null || palette === null || population === null || population === undefined) return;
    const context = this.context;
    const [x0, y0, x1, y1] = population.file.bbox;
    const k = this.flatScale() * this.flat.zoom;
    const middle = [(x0 + x1) / 2 + this.flat.x, (y0 + y1) / 2 + this.flat.y];
    // File coordinates to screen: centre on `middle`, scale by k.
    const [ox, oy] = this.flatOrigin();
    const transform = new DOMMatrix()
      .translate(ox, oy)
      .scale(k)
      .translate(-(middle[0] ?? 0), -(middle[1] ?? 0));
    const path = geoPath(null, context);
    const shapes = this.currentShapes(now);
    const byId = new Map(population.units.map((u) => [u.unitId, u]));

    context.save();
    context.transform(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f);
    context.lineJoin = "round";
    for (const [id, shape] of shapes) {
      const unit = byId.get(id);
      if (unit === undefined) continue;
      const outline = new Path2D();
      geoPath(null, outline as unknown as CanvasRenderingContext2D)(shape);
      context.fillStyle = this.fillFor(`pop|${id}`, now);
      context.fill(outline);
      context.strokeStyle = palette.borderFine;
      context.lineWidth = 0.6 / k;
      context.stroke(outline);
      this.hits.push({ unit, path: outline, transform });
      if (unit === this.hovered) {
        context.strokeStyle = palette.highlight;
        context.lineWidth = 2 / k;
        context.stroke(outline);
      }
    }
    // The base year's cartogram, dashed on top: growth shows as a shape spilling over its outline.
    context.strokeStyle = palette.ghost;
    context.lineWidth = 0.8 / k;
    context.setLineDash([3 / k, 3 / k]);
    context.beginPath();
    for (const shape of this.ghostShapes.values()) path(shape);
    context.stroke();
    context.restore();
  }
}
