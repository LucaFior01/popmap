// Drawing the map (SPEC sections 8.2 and 8.3, ADR 0028).
//
// Each unit's outline is projected once, when the level changes. After
// that, moving a slider changes only two attributes per unit: its fill
// colour and, in the cartogram, its SVG transform (a scale about its
// centroid). The browser redraws those cheaply, which keeps dragging smooth.
//
// The population cartogram is different: its shapes are precomputed for
// every year, so a change of comparison year swaps each unit's outline for
// that year's, morphing from one to the other (see contiguous.ts).
//
// Zooming and panning (ADR 0026) move one group that holds every shape, so
// they cost one attribute too. Deciding when to hand over to another map
// is left to main.ts and zoom.ts; this module only reports the zoom.

import { geoPath, type GeoPath, type GeoProjection } from "d3-geo";
import { select, type Selection } from "d3-selection";
import "d3-transition"; // adds .transition() to selections
import { zoom, zoomIdentity, type D3ZoomEvent, type ZoomBehavior } from "d3-zoom";
import { drawingOrder, scaleTransform, type Point } from "./cartogram";
import { NO_DATA } from "./colour";
import { cartogramPath, yearPaths, type CartogramFile } from "./contiguous";
import type { UnitFeature } from "./data";
import { SCOPE_CONFIG, type Scope } from "./scope";
import type { MapType } from "./state";
import type { MapView } from "./view";
import { FULL_VIEW, type Frame, type View } from "./zoom";

const WIDTH = 600;
const HEIGHTS: Record<Scope, number> = { italy: 720, europe: 600, world: 340 };
const PADDING = 12;

// How far the user may zoom: out to a fifth (past the point where the page
// hands over to the wider map), in to forty times.
const SCALE_EXTENT: [number, number] = [0.2, 40];
const ZOOM_STEP = 2;

/** The two years on the sliders. */
export interface Years {
  base: number;
  comparison: number;
}

export interface MapCallbacks {
  onEnter: (unitId: string, event: PointerEvent | FocusEvent) => void;
  onLeave: () => void;
  /** The user zoomed or panned (not called when the page sets the zoom itself). */
  onZoom: (view: View) => void;
}

/** The drawing area of a scope's map: Italy is tall, the world is wide. */
export function frameFor(scope: Scope): Frame {
  return { width: WIDTH, height: HEIGHTS[scope] };
}

/** The scope's projection (ADR 0023), fitted to its drawing area. */
export function projectionFor(scope: Scope, features: UnitFeature[]): GeoProjection {
  const height = HEIGHTS[scope];
  const config = SCOPE_CONFIG[scope];
  return config
    .projection()
    .fitExtent(
      [
        [PADDING, PADDING],
        [WIDTH - PADDING, height - PADDING],
      ],
      config.frame ?? { type: "FeatureCollection", features },
    );
}

export class MapCanvas {
  private readonly svg: Selection<SVGSVGElement, unknown, null, undefined>;
  private readonly viewport: Selection<SVGGElement, unknown, null, undefined>;
  private readonly zoomer: ZoomBehavior<SVGSVGElement, unknown>;
  private projection: GeoProjection | null = null;
  private current: View = FULL_VIEW;
  private readonly ghosts: Selection<SVGGElement, unknown, null, undefined>;
  private readonly shapes: Selection<SVGGElement, unknown, null, undefined>;
  private centres = new Map<string, Point>();
  private level = "";
  private height = HEIGHTS.italy;
  // Each unit's true outline, kept to restore it after the population cartogram.
  private geographyPaths = new Map<string, string>();
  // The current level's population cartogram, once main.ts has loaded it.
  private cartogram: { file: CartogramFile; path: GeoPath } | null = null;
  // Which outlines the shapes have now: true ones, or a year of the population cartogram.
  private drawn: "geography" | "population" = "geography";

  constructor(
    container: HTMLElement,
    private readonly callbacks: MapCallbacks,
  ) {
    this.svg = select(container)
      .append("svg")
      .attr("viewBox", `0 0 ${WIDTH} ${this.height}`)
      .attr("class", "map")
      .attr("role", "img");
    this.viewport = this.svg.append("g").attr("class", "viewport");
    this.ghosts = this.viewport.append("g").attr("class", "ghosts");
    this.shapes = this.viewport.append("g").attr("class", "shapes");
    this.zoomer = zoom<SVGSVGElement, unknown>()
      .scaleExtent(SCALE_EXTENT)
      // On a touch screen one finger scrolls the page; two fingers zoom and pan.
      .filter((event: Event) => {
        if (event.type === "touchstart") return (event as TouchEvent).touches.length > 1;
        // As d3-zoom does by default: a trackpad pinch arrives as a wheel with Ctrl held.
        return (!(event as MouseEvent).ctrlKey || event.type === "wheel") && !(event as MouseEvent).button;
      })
      .on("zoom", (event: D3ZoomEvent<SVGSVGElement, unknown>) => {
        const { k, x, y } = event.transform;
        this.current = { k, x, y };
        this.viewport.attr("transform", event.transform.toString());
        if (event.sourceEvent !== null) this.callbacks.onZoom(this.current);
      });
    this.svg.call(this.zoomer);
  }

  /** The projection the outlines are drawn with, once a level is set. */
  get drawnWith(): GeoProjection | null {
    return this.projection;
  }

  get view(): View {
    return this.current;
  }

  get frame(): Frame {
    return { width: WIDTH, height: this.height };
  }

  /** Move to a view, animated over `duration` ms; resolves when it is there. */
  setView(view: View, duration = 0): Promise<void> {
    const transform = zoomIdentity.translate(view.x, view.y).scale(view.k);
    if (duration === 0) {
      this.svg.interrupt("zoom").call(this.zoomer.transform, transform);
      return Promise.resolve();
    }
    const move = this.svg.transition("zoom").duration(duration);
    move.call(this.zoomer.transform, transform);
    return move.end().catch(() => undefined);
  }

  /** Zoom in (factor above 1) or out about the centre, as the buttons do. */
  zoomBy(factor: number): void {
    const step = this.svg.transition("zoom").duration(250);
    step.call(this.zoomer.scaleBy, factor);
    // Buttons count as the user zooming, so they can hand over too.
    step.on("end", () => this.callbacks.onZoom(this.current));
  }

  /** Fade the shapes in, to cover the change of map at a hand-over. */
  fadeIn(duration: number): void {
    this.viewport.interrupt("fade").style("opacity", 0).transition("fade").duration(duration).style("opacity", 1);
  }

  /**
   * Project a level's outlines. Called when the scope or level changes, not
   * on every slider move. The drawing area's shape follows the scope: Italy
   * is tall, the world is wide.
   */
  setLevel(scope: Scope, level: string, features: UnitFeature[], label: string): void {
    const key = `${scope}:${level}`;
    if (key === this.level) return;
    const sameScope = this.level.startsWith(`${scope}:`);
    this.level = key;
    this.height = HEIGHTS[scope];
    this.svg.attr("viewBox", `0 0 ${WIDTH} ${this.height}`);
    // d3-zoom measures the drawing area in the SVG's own units.
    this.zoomer.extent([
      [0, 0],
      [WIDTH, this.height],
    ]);
    const projection = projectionFor(scope, features);
    this.projection = projection;
    this.cartogram = null; // it belongs to the previous level
    this.drawn = "geography";
    this.ghosts.lower();
    // A new scope opens at full size unless the caller sets a view after;
    // a new level of the same scope keeps the zoom.
    if (!sameScope) void this.setView(FULL_VIEW);
    const path = geoPath(projection);
    this.geographyPaths = new Map(features.map((f) => [f.properties.unit_id, path(f) ?? ""]));
    const outline = (f: UnitFeature): string => this.geographyPaths.get(f.properties.unit_id) ?? "";
    this.centres = new Map(
      features.map((f) => {
        const centre = projection([f.properties.cx, f.properties.cy]) ?? [0, 0];
        return [f.properties.unit_id, [centre[0], centre[1]] as Point];
      }),
    );
    this.svg.attr("aria-label", label);
    this.ghosts
      .selectAll<SVGPathElement, UnitFeature>("path")
      .data(features, (f) => f.properties.unit_id)
      .join("path")
      .attr("d", outline);
    this.shapes
      .selectAll<SVGPathElement, UnitFeature>("path")
      .data(features, (f) => f.properties.unit_id)
      .join("path")
      .attr("d", outline)
      .attr("tabindex", 0)
      .attr("transform", (f) => scaleTransform(this.centre(f.properties.unit_id), 1))
      .on("pointerenter pointermove focus", (event: PointerEvent | FocusEvent, f) =>
        this.callbacks.onEnter(f.properties.unit_id, event),
      )
      .on("pointerleave blur", () => this.callbacks.onLeave());
  }

  /**
   * Hand over the current level's population cartogram (ADR 0028), or null
   * while it is still loading. Call after `setLevel`; giving the same file
   * again costs nothing.
   */
  setCartogram(file: CartogramFile | null): void {
    if (file === null || file === this.cartogram?.file) return;
    this.cartogram = { file, path: cartogramPath(file, WIDTH, this.height, PADDING) };
  }

  private centre(unitId: string): Point {
    return this.centres.get(unitId) ?? [0, 0];
  }

  /**
   * Recolour and reshape every unit; `duration` 0 updates at once. `name`
   * labels each shape. The population cartogram needs `setCartogram` first;
   * until then the true outlines are shown.
   */
  update(
    view: MapView,
    mapType: MapType,
    years: Years,
    duration: number,
    name: (unitId: string) => string,
  ): void {
    const byId = new Map(view.units.map((u) => [u.unitId, u]));
    const cartogram = mapType === "cartogram";
    const population = mapType === "population" && this.cartogram !== null;
    this.svg.classed("cartogram", cartogram).classed("population", population);
    const paths = this.shapes.selectAll<SVGPathElement, UnitFeature>("path");
    const ghosts = this.ghosts.selectAll<SVGPathElement, UnitFeature>("path");
    // Morph only from one cartogram year to another: a true outline and a
    // cartogram outline have different points, and cannot be blended.
    const morph = population && this.drawn === "population" ? duration : 0;
    let outlines: Map<string, string> | null = null;
    if (population && this.cartogram !== null) {
      const { file, path } = this.cartogram;
      outlines = yearPaths(file, years.comparison, path);
      const baseOutlines = yearPaths(file, years.base, path);
      // The base year's outlines are drawn on top, dashed, so growth shows as
      // a shape spilling over its outline (style.css).
      this.ghosts.raise();
      ghosts.attr("d", (f) => baseOutlines.get(f.properties.unit_id) ?? "");
      this.drawn = "population";
    } else if (this.drawn === "population") {
      this.ghosts.lower();
      const restore = (f: UnitFeature): string => this.geographyPaths.get(f.properties.unit_id) ?? "";
      ghosts.attr("d", restore);
      paths.interrupt("morph").attr("d", restore);
      this.drawn = "geography";
    }
    paths.each(function (f) {
      const unit = byId.get(f.properties.unit_id);
      this.setAttribute("aria-label", name(f.properties.unit_id));
      if (unit === undefined) this.setAttribute("fill", NO_DATA);
    });
    if (cartogram) {
      const order = drawingOrder(view.units, (u) => u.factor).map((u) => u.unitId);
      const rank = new Map(order.map((id, i) => [id, i]));
      paths.sort((a, b) => (rank.get(a.properties.unit_id) ?? 0) - (rank.get(b.properties.unit_id) ?? 0));
    }
    paths
      .interrupt()
      .transition()
      .duration(duration)
      .attr("fill", (f) => {
        const unit = byId.get(f.properties.unit_id);
        return unit === undefined || !Number.isFinite(unit.value) ? NO_DATA : view.scale.colour(unit.value);
      })
      .attr("transform", (f) => {
        const unit = byId.get(f.properties.unit_id);
        const factor = cartogram && unit !== undefined ? unit.factor : 1;
        return scaleTransform(this.centre(f.properties.unit_id), factor);
      });
    if (outlines !== null) {
      const next = outlines;
      // A unit the cartogram leaves out (ADR 0028) gets an empty outline.
      const outline = (f: UnitFeature): string => next.get(f.properties.unit_id) ?? "";
      if (morph === 0) paths.interrupt("morph").attr("d", outline);
      // A second, named transition, so it runs alongside the colour change.
      else paths.transition("morph").duration(morph).attr("d", outline);
    }
  }
}
