"""Tests of the contiguous cartogram (ADR 0028): the flow, the arcs, and one small map."""

import numpy as np
import pytest
import shapely

from popmap.cartogram import build
from popmap.cartogram.flow import Diffusion, flow
from popmap.cartogram.topology import decode_arcs, densify, encode_arcs, ring_points, simplify


def test_an_even_density_moves_nothing():
    points = np.array([[10.0, 10.0], [20.5, 33.3], [60.0, 2.0]])
    moved = flow(np.full((64, 64), 5.0), points)
    np.testing.assert_allclose(moved, points, atol=1e-9)


def test_a_dense_half_pushes_the_border_until_densities_are_even():
    # Left half three times as dense as the right: in the end the left half's
    # people fill three quarters of the width, so the border moves from x = 32
    # to x = 48 on a grid 64 cells wide.
    density = np.ones((64, 64))
    density[:, :32] = 3.0
    border = np.column_stack([np.full(9, 32.0), np.linspace(4, 60, 9)])
    moved = flow(density, border)
    np.testing.assert_allclose(moved[:, 0], 48.0, atol=1.0)
    np.testing.assert_allclose(moved[:, 1], border[:, 1], atol=1.0)


def test_diffusion_keeps_the_total_and_flattens_the_density():
    density = np.ones((32, 48))
    density[10:20, 5:15] = 9.0
    diffusion = Diffusion(density)
    late = diffusion.density(diffusion.end_time())
    assert late.sum() == pytest.approx(density.sum())
    assert late.max() - late.min() < 0.01


def test_density_must_be_positive():
    with pytest.raises(ValueError):
        Diffusion(np.zeros((8, 8)))


def test_arcs_survive_quantizing_and_delta_encoding():
    arcs = [np.array([[0.0, 0.0], [1.0, 0.5], [2.3, 0.5]]), np.array([[5.0, 5.0], [4.9, 5.2]])]
    encoded = encode_arcs(arcs, (0.0, 0.0), 0.1)
    assert encoded[0] == [[0, 0], [10, 5], [13, 0]]  # first point absolute, then differences
    topology = {"arcs": encoded, "transform": {"scale": [0.1, 0.1], "translate": [0, 0]}}
    for decoded, original in zip(decode_arcs(topology), arcs, strict=True):
        np.testing.assert_allclose(decoded, original, atol=0.05)


def test_a_negative_index_walks_an_arc_backwards():
    arcs = [
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]),
        np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 1.0]]),
    ]
    ring = ring_points(arcs, [0, ~1])  # along arc 0, then back along arc 1
    np.testing.assert_array_equal(ring, [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]])


def test_densify_splits_long_segments_and_keeps_the_ends():
    arc = np.array([[0.0, 0.0], [10.0, 0.0]])
    dense = densify(arc, 2.0)
    assert len(dense) == 6
    assert np.max(np.diff(dense[:, 0])) <= 2.0
    np.testing.assert_array_equal(dense[[0, -1]], arc)


def test_simplify_keeps_a_tiny_island_whole():
    island = np.array([[0.0, 0.0], [0.1, 0.0], [0.1, 0.1], [0.0, 0.0]])
    np.testing.assert_array_equal(simplify(island, 1.0), island)


def two_squares_topology():
    """Two neighbouring squares near Rome, sharing their middle border (arc 0)."""
    lon0, lat0, step = 12.0, 42.0, 0.5
    corners = {
        "sw": [lon0, lat0],
        "s": [lon0 + step, lat0],
        "se": [lon0 + 2 * step, lat0],
        "nw": [lon0, lat0 + step],
        "n": [lon0 + step, lat0 + step],
        "ne": [lon0 + 2 * step, lat0 + step],
    }
    arcs = [
        [corners["s"], corners["n"]],  # the shared border
        [corners["n"], corners["nw"], corners["sw"], corners["s"]],  # rest of the west square
        [corners["s"], corners["se"], corners["ne"], corners["n"]],  # rest of the east square
    ]

    def unit(code, ring, cx):
        properties = {"unit_id": f"t:1:province:{code}", "cx": cx, "cy": lat0 + step / 2}
        return {"type": "Polygon", "arcs": [ring], "properties": properties}

    geometries = [unit("W", [0, 1], lon0 + step / 2), unit("E", [2, ~0], lon0 + 1.5 * step)]
    return {
        "type": "Topology",
        "arcs": arcs,
        "objects": {"units": {"type": "GeometryCollection", "geometries": geometries}},
    }


def test_a_small_map_reaches_its_target_areas():
    population = {
        "observations": [{"year": 2020}],
        "units": [
            {"id": "t:1:province:W", "values": [3_000_000]},
            {"id": "t:1:province:E", "values": [1_000_000]},
        ],
    }
    level = build.prepare_level("italy", "province", two_squares_topology(), population)
    arcs, errors = build.cartogram_year(level, level.populations[2020])
    west, east = (shape.area for shape in build.shapes_of(level, arcs))
    assert west / east == pytest.approx(3.0, rel=0.1)
    assert float(np.max(errors)) < 0.1


def test_a_unit_smaller_than_a_cell_keeps_its_people_on_the_grid():
    # A square a third of a cell wide, lying between cell centres: under the
    # old centre rule it put nobody on the grid and could not grow (ADR 0041).
    tiny = shapely.box(1.05, 1.05, 1.38, 1.38)
    density, mean = 900.0, 1.0
    grid = build.rasterise([tiny], np.array([density]), mean, (4, 4))
    share = tiny.area
    assert grid.sum() == pytest.approx(density * share + mean * (16 - share))
    assert grid[1, 1] == pytest.approx(density * share + mean * (1 - share))


def test_a_unit_on_whole_cells_fills_them_at_its_density():
    square = shapely.box(1.0, 1.0, 3.0, 2.0)
    grid = build.rasterise([square], np.array([5.0]), 1.0, (3, 4))
    expected = np.ones((3, 4))
    expected[1, 1:3] = 5.0
    np.testing.assert_allclose(grid, expected)


def test_a_gap_in_a_series_takes_the_line_between_its_neighbours():
    years = [2014, 2015, 2016, 2017]
    assert build.fill_gaps(years, [100.0, None, 120.0, None]) == [100.0, 110.0, 120.0, 120.0]
    assert build.fill_gaps(years, [None, 50.0, 50.0, 60.0]) == [50.0, 50.0, 50.0, 60.0]


def test_a_series_with_no_figures_or_no_gaps_is_left_alone():
    years = [2014, 2015]
    assert build.fill_gaps(years, [None, None]) == [None, None]
    assert build.fill_gaps(years, [1.0, 2.0]) == [1.0, 2.0]
