"""Pipeline step 7: one contiguous population cartogram per scope, level and year (ADR 0028).

Reads only the files the site already publishes, `site/data/<scope>/`:
`population.json` for the populations and `<level>.topo.json` for the
shapes. So it needs no download and can be re-run on its own with
`uv run popmap cartograms`.

For each year it starts again from the true map, so a year's cartogram does
not depend on which years were computed before it. Every year of a level
moves the same points (the arcs of the level, with points added along long
borders), so the browser can morph from one year to another by moving each
point in a straight line.

Writes `site/data/<scope>/cartogram-<level>.json`: the units (as TopoJSON
geometries that refer to arcs by number), and for every year the arcs'
points after the flow, in screen orientation (y grows downwards).
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from numpy.typing import NDArray
from pyproj import Transformer

from popmap.cartogram.flow import Grid, blur, flow
from popmap.cartogram.topology import (
    Arc,
    decode_arcs,
    densify,
    encode_arcs,
    simplify,
    unit_shape,
)

FORMAT = 1

# A geometry's "arcs" entry: arc numbers nested in lists (rings, polygons).
type ArcRefs = int | list[ArcRefs]
LAYER = "units"  # object name inside the TopoJSON files (export.LAYER)

# The projected system each scope measures areas in (ADR 0023): the true map
# the cartogram starts from has the right areas.
SCOPE_CRS = {"italy": "EPSG:32632", "europe": "EPSG:3035", "world": "EPSG:8857"}

# Units whose centroid falls outside this box (degrees west, south, east,
# north) are left out of the scope's cartogram. Only Europe has one: its map
# frames the mainland (ADR 0023), and the Canaries, Azores, Madeira and the
# French overseas regions would stretch the grid across the Atlantic.
SCOPE_BOX: dict[str, tuple[float, float, float, float]] = {"europe": (-25.0, 33.0, 46.0, 72.0)}

# Cells along the longer side of the grid. Europe's NUTS 3 level has many
# small city regions (Munich, Vienna's districts) that need finer cells to
# grow to their size; elsewhere 512 is enough and four times faster.
GRID_CELLS = 512
FINER_GRID = {("europe", "nuts3"): 1024}
MAP_SHARE = 0.6  # share of the grid's side the map takes; the rest is sea around it
SIMPLIFY_CELLS = 0.25  # detail smaller than a quarter of a cell is dropped
DENSIFY_CELLS = 2.0  # longest segment, in cells, before the flow
BLUR_CELLS = [2.0, 1.0, 0.5, 0.0]  # blur width of each pass; the last one repeats
MAX_PASSES = 6
GOOD_ENOUGH = 0.02  # stop once the median unit's area is within 2% of its target
# Land with no residents (Jan Mayen) shrinks to this share of the mean density,
# not to nothing: the flow divides by the density, so it must stay positive.
EMPTY_DENSITY_SHARE = 0.01
QUANTUM_CELLS = 0.1  # coordinates in the file are rounded to a tenth of a cell


@dataclass
class Level:
    """One map level, ready for the flow: shapes on the grid, and their populations by year."""

    unit_ids: list[str]
    geometries: list[dict[str, Any]]  # TopoJSON geometries, arc numbers renumbered
    arcs: list[Arc]  # grid coordinates, densified
    shape: tuple[int, int]  # (ny, nx)
    populations: dict[int, list[float | None]]  # by year, aligned with unit_ids
    left_out: list[str]


def used_arcs(geometries: list[dict[str, Any]]) -> list[int]:
    """The stored arc numbers the geometries use, in order of first use."""
    seen: dict[int, None] = {}

    def walk(nested: ArcRefs) -> None:
        if isinstance(nested, int):
            seen.setdefault(nested if nested >= 0 else ~nested, None)
        else:
            for item in nested:
                walk(item)

    for geometry in geometries:
        walk(geometry["arcs"])
    return list(seen)


def renumber(nested: ArcRefs, new_number: dict[int, int]) -> ArcRefs:
    """Arc references with the stored numbers replaced, keeping the reversal sign."""
    if isinstance(nested, int):
        return new_number[nested] if nested >= 0 else ~new_number[~nested]
    return [renumber(item, new_number) for item in nested]


def inside_box(properties: dict[str, Any], box: tuple[float, float, float, float] | None) -> bool:
    """Whether a unit's centroid lies inside the scope's box (always, without a box)."""
    if box is None:
        return True
    west, south, east, north = box
    return bool(west <= properties["cx"] <= east and south <= properties["cy"] <= north)


def prepare_level(
    scope: str, level: str, topology: dict[str, Any], population: dict[str, Any]
) -> Level:
    """Project a level's arcs, fit them on the grid and gather populations by year."""
    box = SCOPE_BOX.get(scope)
    all_geometries = topology["objects"][LAYER]["geometries"]
    kept = [g for g in all_geometries if inside_box(g["properties"], box)]
    left_out = [g["properties"]["unit_id"] for g in all_geometries if g not in kept]

    stored = used_arcs(kept)
    new_number = {old: new for new, old in enumerate(stored)}
    geometries = [
        {
            "type": g["type"],
            "arcs": renumber(g["arcs"], new_number),
            "properties": {"unit_id": g["properties"]["unit_id"]},
        }
        for g in kept
    ]

    lonlat = decode_arcs(topology)
    to_metres = Transformer.from_crs("EPSG:4326", SCOPE_CRS[scope], always_xy=True)
    projected = [np.column_stack(to_metres.transform(*lonlat[i].T)) for i in stored]

    # Fit the map in the middle of the grid, north up, y growing downwards.
    every = np.vstack(projected)
    low, high = every.min(axis=0), every.max(axis=0)
    span = high - low
    cells = FINER_GRID.get((scope, level), GRID_CELLS)
    cell = float(span.max()) / (cells * MAP_SHARE)
    nx = int(np.ceil(span[0] / cell / MAP_SHARE))
    ny = int(np.ceil(span[1] / cell / MAP_SHARE))
    margin = (np.array([nx, ny]) * cell - span) / 2

    def to_grid(points: Arc) -> Arc:
        x = (points[:, 0] - low[0] + margin[0]) / cell
        y = (high[1] - points[:, 1] + margin[1]) / cell
        return np.column_stack([x, y])

    arcs = [densify(simplify(to_grid(arc), SIMPLIFY_CELLS), DENSIFY_CELLS) for arc in projected]

    years = [o["year"] for o in population["observations"]]
    by_id = {u["id"]: u["values"] for u in population["units"]}
    unit_ids = [g["properties"]["unit_id"] for g in geometries]
    series = [fill_gaps(years, by_id.get(unit_id, [None] * len(years))) for unit_id in unit_ids]
    populations = {year: [values[i] for values in series] for i, year in enumerate(years)}
    return Level(unit_ids, geometries, arcs, (ny, nx), populations, left_out)


def fill_gaps(years: list[int], values: list[float | None]) -> list[float | None]:
    """A unit's populations with missing years filled in, for its size on the cartogram only.

    A year with no figure would give the unit the mean density, so it would
    jump to its true size for that year and back again (Norway in 2021,
    Albania in 2024). Instead the gap takes the straight line between the
    nearest years with figures, and a gap at either end the nearest figure.
    Only the shape uses this; the colour and the card still say "no data"
    (ADR 0041). A unit with no figure in any year is left as it is.
    """
    known = [(year, value) for year, value in zip(years, values, strict=True) if value is not None]
    if not known or len(known) == len(years):
        return list(values)
    filled: list[float | None] = list(
        np.interp(years, [year for year, _ in known], [value for _, value in known])
    )
    return filled


def shapes_of(level: Level, arcs: list[Arc]) -> list[shapely.Geometry]:
    """Every unit's polygon from the given arcs, repaired if moving it made it invalid."""
    shapes = [unit_shape(arcs, g) for g in level.geometries]
    return [shape if shape.is_valid else shapely.make_valid(shape) for shape in shapes]


def target_densities(
    shapes: list[shapely.Geometry], populations: list[float | None]
) -> tuple[NDArray[np.float64], float]:
    """Each unit's population per cell of its current area, and the mean density.

    A unit with no figure that year gets the mean density, so it keeps its
    size; so does the sea around the map. Land with no residents gets a
    small positive density (EMPTY_DENSITY_SHARE).
    """
    areas = shapely.area(np.asarray(shapes, dtype=object))
    known = np.array([p is not None for p in populations])
    people = np.array([p if p is not None else 0.0 for p in populations], dtype=np.float64)
    mean = float(people[known].sum() / areas[known].sum())
    densities = np.where(known & (areas > 0), people / np.where(areas > 0, areas, 1.0), mean)
    return np.maximum(densities, EMPTY_DENSITY_SHARE * mean), mean


def rasterise(
    shapes: list[shapely.Geometry],
    densities: NDArray[np.float64],
    mean: float,
    shape: tuple[int, int],
) -> Grid:
    """The density grid: each cell takes the people that fall in it, by area share.

    A unit puts its density times the share of the cell it covers into each
    cell it touches, and the sea fills the rest of the cell at the mean
    density. So every unit puts all its people on the grid, however small it
    is. Taking the density of the unit under each cell's centre instead
    loses units smaller than a cell: such a unit grows only in the years
    when it happens to cover a centre, and pulses when the years are played
    (ADR 0041).
    """
    ny, nx = shape
    people = np.zeros((ny, nx))
    covered = np.zeros((ny, nx))
    for unit, density in zip(shapes, densities, strict=True):
        if shapely.is_empty(unit):
            continue
        columns, rows, shares = cell_shares(unit, nx, ny)
        np.add.at(people, (rows, columns), density * shares)
        np.add.at(covered, (rows, columns), shares)
    # Rounding, or two units that overlap after a repair, can cover a cell
    # slightly more than once; the sea never goes negative.
    grid: Grid = people + mean * np.clip(1.0 - covered, 0.0, None)
    return grid


def cell_shares(
    unit: shapely.Geometry, nx: int, ny: int
) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.float64]]:
    """The cells a unit touches (column, row) and the share of each it covers.

    Cells wholly inside the unit cover 1 without computing an intersection;
    only the cells along its border are cut exactly, which keeps this fast.
    """
    x0, y0, x1, y1 = shapely.bounds(unit)
    first_column, first_row = max(int(np.floor(x0)), 0), max(int(np.floor(y0)), 0)
    end_column, end_row = min(int(np.ceil(x1)), nx), min(int(np.ceil(y1)), ny)
    column_grid, row_grid = np.meshgrid(
        np.arange(first_column, end_column), np.arange(first_row, end_row)
    )
    columns, rows = column_grid.ravel(), row_grid.ravel()
    cells = shapely.box(columns, rows, columns + 1, rows + 1)
    shapely.prepare(unit)
    inside = shapely.contains_properly(unit, cells)
    shares = inside.astype(np.float64)
    border = ~inside & shapely.intersects(unit, cells)
    if border.any():
        shares[border] = shapely.area(shapely.intersection(unit, cells[border]))
    touched = shares > 0
    return columns[touched], rows[touched], shares[touched]


def area_errors(
    shapes: list[shapely.Geometry], populations: list[float | None]
) -> NDArray[np.float64]:
    """For each unit with residents, |area / target - 1|; the target is its population share."""
    areas = shapely.area(np.asarray(shapes, dtype=object))
    known = np.array([p is not None and p > 0 for p in populations])
    people = np.array([p if p is not None else 0.0 for p in populations], dtype=np.float64)
    target = people[known] / people[known].sum() * areas[known].sum()
    errors: NDArray[np.float64] = np.abs(areas[known] / target - 1)
    return errors


def cartogram_year(
    level: Level, populations: list[float | None]
) -> tuple[list[Arc], NDArray[np.float64]]:
    """One year's cartogram: the moved arcs, and each unit's remaining area error.

    One flow seldom lands every unit exactly on its target, because the grid
    and the blur smooth the density. So the flow is repeated on its own
    result, with sharper blur each time, until the median unit is within
    GOOD_ENOUGH of its target or MAX_PASSES is reached.
    """
    arcs = level.arcs
    sizes = [len(arc) for arc in arcs]
    errors = area_errors(shapes_of(level, arcs), populations)
    for n in range(MAX_PASSES):
        shapes = shapes_of(level, arcs)
        densities, mean = target_densities(shapes, populations)
        density = blur(
            rasterise(shapes, densities, mean, level.shape), BLUR_CELLS[min(n, len(BLUR_CELLS) - 1)]
        )
        moved = flow(density, np.vstack(arcs))
        arcs = np.split(moved, np.cumsum(sizes)[:-1])
        errors = area_errors(shapes_of(level, arcs), populations)
        if float(np.median(errors)) < GOOD_ENOUGH:
            break
    return arcs, errors


def build_level(scope: str, level: str, site_dir: Path) -> dict[str, Any]:
    """The content of `cartogram-<level>.json` for one scope and level."""
    topology = json.loads((site_dir / f"{level}.topo.json").read_text())
    population = json.loads((site_dir / "population.json").read_text())
    prepared = prepare_level(scope, level, topology, population)
    ny, nx = prepared.shape
    arcs_by_year: dict[str, Any] = {}
    quality: dict[str, Any] = {}
    low = np.array([np.inf, np.inf])
    high = -low
    for year, populations in prepared.populations.items():
        started = time.monotonic()
        arcs, errors = cartogram_year(prepared, populations)
        every = np.vstack(arcs)
        low, high = np.minimum(low, every.min(axis=0)), np.maximum(high, every.max(axis=0))
        arcs_by_year[str(year)] = encode_arcs(arcs, (0.0, 0.0), QUANTUM_CELLS)
        quality[str(year)] = {
            "median_area_error": round(float(np.median(errors)), 4),
            "units_within_10_percent": round(float(np.mean(errors < 0.1)), 4),
        }
        print(
            f"  {scope} {level} {year}: {quality[str(year)]} in {time.monotonic() - started:.1f} s"
        )
    return {
        "format": FORMAT,
        "scope": scope,
        "level": level,
        "method": "Gastner, Seguy and More (2018), flow-based; ADR 0028",
        "grid": [nx, ny],
        # Shared by every year: quantized TopoJSON, so topojson-client reads it.
        "transform": {"scale": [QUANTUM_CELLS, QUANTUM_CELLS], "translate": [0, 0]},
        # The box that holds every year's map, so the screen frame stays still.
        "bbox": [round(float(v), 2) for v in (*low, *high)],
        "objects": {LAYER: {"type": "GeometryCollection", "geometries": prepared.geometries}},
        "arcs": arcs_by_year,
        "quality": quality,
        "left_out": prepared.left_out,
    }


def build_cartograms(scope: str, site_dir: Path, levels: list[str] | None = None) -> list[Path]:
    """Write every level's cartogram file for one scope; return the paths written."""
    population = json.loads((site_dir / "population.json").read_text())
    written = []
    for level in levels or population["levels"]:
        content = build_level(scope, level, site_dir)
        path = site_dir / f"cartogram-{level}.json"
        path.write_text(json.dumps(content, separators=(",", ":")))
        written.append(path)
    return written
