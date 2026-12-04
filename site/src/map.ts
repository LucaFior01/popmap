// Drawing the map (SPEC sections 8.2 and 8.3).
//
// Each unit's outline is projected once, when the level changes. After
// that, moving a slider changes only two attributes per unit: its fill
// colour and, in the cartogram, its SVG transform (a scale about its
// centroid). The browser redraws those cheaply, which keeps dragging smooth.

import { geoPath, geoTransverseMercator, type GeoProjection } from "d3-geo";
import { select, type Selection } from "d3-selection";
import "d3-transition"; // adds .transition() to selections
import { drawingOrder, scaleTransform, type Point } from "./cartogram";
import { NO_DATA } from "./colour";
import type { UnitFeature } from "./data";
import type { MapType } from "./state";
import type { MapView } from "./view";

const WIDTH = 600;
const HEIGHT = 720;
const PADDING = 12;

export interface MapCallbacks {
  onEnter: (unitId: string, event: PointerEvent | FocusEvent) => void;
  onLeave: () => void;
}

/**
 * Transverse Mercator centred on 12.5° E, close to the UTM zone 32N the
 * pipeline measures areas in, so shapes on screen look like ISTAT's.
 */
function projectionFor(features: UnitFeature[]): GeoProjection {
  return geoTransverseMercator()
    .rotate([-12.5, -42])
    .fitExtent(
      [
        [PADDING, PADDING],
        [WIDTH - PADDING, HEIGHT - PADDING],
      ],
      { type: "FeatureCollection", features },
    );
}

export class MapCanvas {
  private readonly svg: Selection<SVGSVGElement, unknown, null, undefined>;
  private readonly ghosts: Selection<SVGGElement, unknown, null, undefined>;
  private readonly shapes: Selection<SVGGElement, unknown, null, undefined>;
  private centres = new Map<string, Point>();
  private level = "";

  constructor(
    container: HTMLElement,
    private readonly callbacks: MapCallbacks,
  ) {
    this.svg = select(container)
      .append("svg")
      .attr("viewBox", `0 0 ${WIDTH} ${HEIGHT}`)
      .attr("class", "map")
      .attr("role", "img");
    this.ghosts = this.svg.append("g").attr("class", "ghosts");
    this.shapes = this.svg.append("g").attr("class", "shapes");
  }

  /** Project a level's outlines. Called when the level changes, not on every slider move. */
  setLevel(level: string, features: UnitFeature[], label: string): void {
    if (level === this.level) return;
    this.level = level;
    const projection = projectionFor(features);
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
