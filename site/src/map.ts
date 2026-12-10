// Drawing the map (SPEC sections 8.2 and 8.3).
//
// Each unit's outline is projected once, when the level changes. After
// that, moving a slider changes only two attributes per unit: its fill
// colour and, in the cartogram, its SVG transform (a scale about its
// centroid). The browser redraws those cheaply, which keeps dragging smooth.

import { geoPath, type GeoProjection } from "d3-geo";
import { select, type Selection } from "d3-selection";
import "d3-transition"; // adds .transition() to selections
import { drawingOrder, scaleTransform, type Point } from "./cartogram";
import { NO_DATA } from "./colour";
import type { UnitFeature } from "./data";
import { SCOPE_CONFIG, type Scope } from "./scope";
import type { MapType } from "./state";
import type { MapView } from "./view";

const WIDTH = 600;
const HEIGHTS: Record<Scope, number> = { italy: 720, europe: 600, world: 340 };
const PADDING = 12;

export interface MapCallbacks {
  onEnter: (unitId: string, event: PointerEvent | FocusEvent) => void;
  onLeave: () => void;
}

/** The scope's projection (ADR 0023), fitted to the drawing area. */
function projectionFor(scope: Scope, features: UnitFeature[], height: number): GeoProjection {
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
  private readonly ghosts: Selection<SVGGElement, unknown, null, undefined>;
  private readonly shapes: Selection<SVGGElement, unknown, null, undefined>;
  private centres = new Map<string, Point>();
  private level = "";
  private height = HEIGHTS.italy;

  constructor(
    container: HTMLElement,
    private readonly callbacks: MapCallbacks,
  ) {
    this.svg = select(container)
      .append("svg")
      .attr("viewBox", `0 0 ${WIDTH} ${this.height}`)
      .attr("class", "map")
      .attr("role", "img");
    this.ghosts = this.svg.append("g").attr("class", "ghosts");
    this.shapes = this.svg.append("g").attr("class", "shapes");
  }

  /**
   * Project a level's outlines. Called when the scope or level changes, not
   * on every slider move. The drawing area's shape follows the scope: Italy
   * is tall, the world is wide.
   */
  setLevel(scope: Scope, level: string, features: UnitFeature[], label: string): void {
    const key = `${scope}:${level}`;
    if (key === this.level) return;
    this.level = key;
    this.height = HEIGHTS[scope];
    this.svg.attr("viewBox", `0 0 ${WIDTH} ${this.height}`);
    const projection = projectionFor(scope, features, this.height);
    const path = geoPath(projection);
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
      .attr("d", (f) => path(f) ?? "");
    this.shapes
      .selectAll<SVGPathElement, UnitFeature>("path")
      .data(features, (f) => f.properties.unit_id)
      .join("path")
      .attr("d", (f) => path(f) ?? "")
      .attr("tabindex", 0)
      .attr("transform", (f) => scaleTransform(this.centre(f.properties.unit_id), 1))
      .on("pointerenter pointermove focus", (event: PointerEvent | FocusEvent, f) =>
        this.callbacks.onEnter(f.properties.unit_id, event),
      )
      .on("pointerleave blur", () => this.callbacks.onLeave());
  }

  private centre(unitId: string): Point {
    return this.centres.get(unitId) ?? [0, 0];
  }

  /** Recolour and rescale every unit; `duration` 0 updates at once. `name` labels each shape. */
  update(view: MapView, mapType: MapType, duration: number, name: (unitId: string) => string): void {
    const byId = new Map(view.units.map((u) => [u.unitId, u]));
    const cartogram = mapType === "cartogram";
    this.svg.classed("cartogram", cartogram);
    const paths = this.shapes.selectAll<SVGPathElement, UnitFeature>("path");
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
  }
}
