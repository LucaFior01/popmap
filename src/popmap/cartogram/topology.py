"""Reading and writing the shared-border (TopoJSON) form of a map level (ADR 0028).

A TopoJSON file stores every border once, as an "arc" (a line of points),
and each unit lists the arcs around it. Two neighbours share the arc between
them, so when the cartogram moves the points of an arc, both neighbours move
together and no gap or overlap can open between them. That is why the
cartogram works on arcs and not on polygons.

Arc indices follow the TopoJSON specification: index i means arc i as
stored, and a negative index ~i (that is, -i - 1) means arc i reversed.
https://github.com/topojson/topojson-specification
"""

from typing import Any

import numpy as np
from numpy.typing import NDArray
from shapely.geometry import LineString, MultiPolygon, Polygon

Arc = NDArray[np.float64]  # shape (n, 2)


def decode_arcs(topology: dict[str, Any]) -> list[Arc]:
    """The arcs of a TopoJSON file as real coordinates.

    A quantized file (one with a "transform") stores each point as whole
    numbers, each one the difference from the previous point; undo both.
    """
    transform = topology.get("transform")
    arcs: list[Arc] = []
    for raw in topology["arcs"]:
        points = np.asarray(raw, dtype=np.float64)
        if transform is not None:
            points = np.cumsum(points, axis=0)
            points = points * np.asarray(transform["scale"]) + np.asarray(transform["translate"])
        arcs.append(points)
    return arcs


def encode_arcs(arcs: list[Arc], origin: tuple[float, float], step: float) -> list[list[list[int]]]:
    """Arcs as quantized, delta-encoded whole numbers: the compact TopoJSON form.

    Each coordinate becomes round((value - origin) / step); then each point
    after the first is stored as its difference from the one before, which is
    a small number and so takes few characters in the file.
    """
    encoded: list[list[list[int]]] = []
    for arc in arcs:
        whole = np.rint((arc - np.asarray(origin)) / step).astype(np.int64)
        deltas = np.vstack([whole[:1], np.diff(whole, axis=0)])
        encoded.append(deltas.tolist())
    return encoded


def ring_points(arcs: list[Arc], indices: list[int]) -> Arc:
    """The closed ring made by joining arcs end to start (TopoJSON arc indices)."""
    pieces = []
    for n, index in enumerate(indices):
        arc = arcs[index] if index >= 0 else arcs[~index][::-1]
        # Consecutive arcs share their joining point; keep it once.
        pieces.append(arc if n == 0 else arc[1:])
    return np.vstack(pieces)


def unit_shape(arcs: list[Arc], geometry: dict[str, Any]) -> MultiPolygon:
    """One unit's shape, built from its arcs, as a multipolygon.

    A ring needs at least four points (three corners and the closing one);
    a ring that simplification reduced to fewer encloses no area and is left
    out of the shape used for measuring. The browser still draws it.
    """

    def polygon(rings: list[list[int]]) -> Polygon | None:
        outer, *holes = (ring_points(arcs, ring) for ring in rings)
        if len(outer) < 4:
            return None
        return Polygon(outer, [hole for hole in holes if len(hole) >= 4])

    if geometry["type"] == "Polygon":
        parts = [polygon(geometry["arcs"])]
    elif geometry["type"] == "MultiPolygon":
        parts = [polygon(rings) for rings in geometry["arcs"]]
    else:
        raise ValueError(f"unexpected geometry type {geometry['type']}")
    return MultiPolygon([part for part in parts if part is not None])


def densify(arc: Arc, max_length: float) -> Arc:
    """The arc with points added so that no segment is longer than `max_length`.

    The cartogram moves points, and a straight segment between two moved
    points stays straight. A long border (the 49th parallel between the
    United States and Canada) needs points along it to bend with the map.
    """
    pieces = [arc[:1]]
    for start, end in zip(arc[:-1], arc[1:], strict=True):
        parts = max(1, int(np.ceil(np.hypot(*(end - start)) / max_length)))
        share = np.arange(1, parts + 1)[:, None] / parts
        pieces.append(start + share * (end - start))
    return np.vstack(pieces)


def simplify(arc: Arc, tolerance: float) -> Arc:
    """The arc with detail smaller than `tolerance` removed (Douglas-Peucker).

    The cartogram bends every shape, so coastline detail finer than a grid
    cell only adds points to the file. Each arc is simplified on its own and
    keeps its two ends, so neighbours still share the same border.
    """
    if len(arc) <= 2:
        return arc
    simplified = np.asarray(
        LineString(arc).simplify(tolerance, preserve_topology=False).coords, dtype=np.float64
    )
    # A small island is one closed arc; simplified, it could collapse to a
    # line. Keep such an arc as it was.
    closed = bool(np.array_equal(arc[0], arc[-1]))
    return arc if closed and len(simplified) < 4 else simplified
