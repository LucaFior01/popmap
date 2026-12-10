# 0023. Projections: an equal-area projection per scope

Status: Proposed (10 December 2026).

## Context

The cartogram's meaning depends on areas: a unit's drawn area is its true area times P_t / P_b (SPEC section 8.3). For Italy, UTM zone 32N (pipeline) and a transverse Mercator (screen) keep areas close to true. Across the world or Europe, a conformal projection such as Mercator or UTM inflates areas towards the poles: Norway would look several times larger than a country of the same area near the equator, and the "true shape" the cartogram starts from would already be distorted.

## Options considered

1. **Mercator / Web Mercator.** Familiar from online maps; areas badly wrong at high latitudes.
2. **An equal-area projection per scope**: Equal Earth for the world (Šavrič, Patterson and Jenny 2018), Lambert azimuthal equal-area for Europe (ETRS89-LAEA, EPSG:3035, the EU's standard for statistics, which SPEC section 10.2 names).
3. **One equal-area projection for every scope.** Equal Earth would make Italy look skewed.

## Choice

Option 2, in both the pipeline and the browser:

| Scope | Pipeline (areas, centroids) | Browser (d3-geo) |
|---|---|---|
| World | Equal Earth, EPSG:8857 | `geoEqualEarth` |
| Europe | ETRS89-LAEA, EPSG:3035 | `geoAzimuthalEqualArea`, centred on 10° E, 52° N |
| Italy | UTM 32N, EPSG:32632 (unchanged) | transverse Mercator (unchanged) |

The Europe map is fitted to the mainland and nearby islands; the outermost regions (Canary Islands, Azores, Madeira, the French overseas regions) are drawn where they are and may fall outside the frame. Insets are left for later.

## Consequences

- Each adapter returns its shapes in its scope's projected CRS, and the export step computes centroids in it, as it already does for UTM 32N.
- The front end chooses the projection from the scope.
