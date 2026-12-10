// The three maps the site offers (ADR 0020) and what differs between them:
// the projection (ADR 0023), the level shown first, and which shapes the
// view is fitted to.

import {
  geoAzimuthalEqualArea,
  geoEqualEarth,
  geoTransverseMercator,
  type GeoProjection,
} from "d3-geo";
import type { MultiPoint } from "geojson";

export type Scope = "world" | "europe" | "italy";

export const SCOPES: readonly Scope[] = ["world", "europe", "italy"];

export interface ScopeConfig {
  defaultLevel: string;
  /** A fresh projection, before it is fitted to the screen. */
  projection: () => GeoProjection;
  /** What the view is fitted to: by default every shape of the level. */
  frame?: MultiPoint;
}

export const SCOPE_CONFIG: Record<Scope, ScopeConfig> = {
  // Equal Earth: equal-area, so the cartogram's areas keep their meaning.
  world: { defaultLevel: "country", projection: () => geoEqualEarth() },
  // ETRS89-LAEA, the EU's own equal-area projection, centred on 10° E, 52° N.
  // The view is fitted to points around the mainland, Iceland, Cyprus and
  // Turkey; the Canaries, Azores, Madeira and the French overseas regions
  // lie outside it.
  europe: {
    defaultLevel: "nuts2",
    projection: () => geoAzimuthalEqualArea().rotate([-10, -52]),
    frame: {
      type: "MultiPoint",
      coordinates: [[-10, 36], [-24, 66], [30, 71], [45, 41], [35, 34], [-9, 43]],
    },
  },
  // Transverse Mercator centred on 12.5° E, close to the UTM zone 32N the
  // pipeline measures areas in, so shapes look like ISTAT's.
  italy: {
    defaultLevel: "province",
    projection: () => geoTransverseMercator().rotate([-12.5, -42]),
  },
};
