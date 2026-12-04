// Non-contiguous cartogram geometry (SPEC section 8.3, ADR 0012).
//
// Each unit is scaled about its area centroid by the linear factor
// sqrt(P_t / P_b). Scaling lengths by k scales areas by k², so the drawn
// area is exactly (true area) × P_t / P_b. On screen this is an SVG
// transform on the unit's path, which the browser applies every frame
// without recomputing any geometry: that is what keeps dragging smooth.

export type Point = readonly [number, number];

/** The linear scale factor that makes a unit's area proportional to its population change. */
export function scaleFactor(pBase: number, pComparison: number): number {
  return Math.sqrt(pComparison / pBase);
}

/** The SVG transform that scales a shape by `factor` about the point `centre`. */
export function scaleTransform(centre: Point, factor: number): string {
  const [x, y] = centre;
  // translate(c) · scale(k) · translate(−c): a point p goes to c + k (p − c).
  return `translate(${x} ${y}) scale(${factor}) translate(${-x} ${-y})`;
}

/** The same transformation applied to the points of a ring; the tests measure areas with it. */
export function scaleRing(ring: readonly Point[], centre: Point, factor: number): Point[] {
  const [cx, cy] = centre;
  return ring.map(([x, y]) => [cx + factor * (x - cx), cy + factor * (y - cy)] as const);
}

/** Unsigned area of a closed ring (shoelace formula). */
export function ringArea(ring: readonly Point[]): number {
  let twice = 0;
  for (let i = 0; i < ring.length; i += 1) {
    const [x1, y1] = ring[i] as Point;
    const [x2, y2] = ring[(i + 1) % ring.length] as Point;
    twice += x1 * y2 - x2 * y1;
  }
  return Math.abs(twice) / 2;
}

/**
 * Drawing order: largest scale factor first, so shrinking units are drawn
 * last and sit on top of growing neighbours that overlap them.
 */
export function drawingOrder<T>(units: readonly T[], factor: (unit: T) => number): T[] {
  return [...units].sort((a, b) => factor(b) - factor(a));
}
